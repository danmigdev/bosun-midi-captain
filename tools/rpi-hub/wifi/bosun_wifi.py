#!/usr/bin/python3 -I
"""Switch the Pi's Wi-Fi between hotspot, home Wi-Fi and off; --root supports fixture tests.

Runs as root from bosun-wifi.service when the hub (user bosun) writes
/var/lib/bosun-hub/wifi/request.json. The request is untrusted input: it is
read without following links, removed at once because it may hold a password,
and validated again here. Every command is a fixed argument list (no shell).
Only wlan0, the radio, the hotspot bridge bosun-ap and the connection
bosun-wifi change; Ethernet is never touched.

- hotspot: hostapd on wlan0 (/etc/hostapd/bosun.conf) bridged into the
  NetworkManager connection bosun-ap at 10.42.0.1, run by
  bosun-hotspot.service, as tools/rpi-hub/hotspot/README.md sets it up by hand;
- client: the NetworkManager connection bosun-wifi;
- off: hotspot stopped, Wi-Fi disconnected, radio off.

A failed hotspot or client change restores the previous mode. The first run
detects the current setup. The result, without secrets, is in the
world-readable /var/lib/bosun-wifi/status.json; the mode before off and the
networks in use are in /etc/bosun/wifi.json (root, 0600). Passwords live only
in /etc/hostapd/bosun.conf (0600) and the NetworkManager connection.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import traceback
from types import SimpleNamespace
import unicodedata

REQUEST_DIR, REQUEST = "var/lib/bosun-hub/wifi", "request.json"
STATE = "var/lib/bosun-wifi"
STATUS = "status.json"
CONFIG = "etc/bosun/wifi.json"
HOSTAPD_CONF = "etc/hostapd/bosun.conf"
NM_CONF = "etc/NetworkManager/conf.d/80-bosun-hotspot.conf"
HOTSPOT_UNIT = "etc/systemd/system/bosun-hotspot.service"
# install.sh copies the hotspot pieces here; they are installed when needed.
LIBRARY = "usr/local/share/bosun-wifi"
TEMPLATE = "hostapd.conf.example"
PROGRAMS = (("usr/sbin/hostapd", "hostapd"), ("usr/sbin/dnsmasq", "dnsmasq-base"))
UNIT = "bosun-hotspot.service"
BRIDGE, BRIDGE_DEVICE = "bosun-ap", "bosunap"
CLIENT = "bosun-wifi"
WLAN = "wlan0"
WIFI = "802-11-wireless"
SSID_FIELD = "802-11-wireless.ssid"
PSK_FIELD = "802-11-wireless-security.psk"
# hotspot/README.md's bridge, unchanged.
BRIDGE_SETTINGS = ("bridge.stp", "no", "ipv4.method", "shared", "ipv4.addresses", "10.42.0.1/24",
                   "ipv4.never-default", "yes", "ipv6.method", "disabled",
                   "connection.autoconnect", "yes", "connection.autoconnect-retries", "0")
MODES = ("hotspot", "client", "off")
LABEL = {"hotspot": "hotspot", "client": "home Wi-Fi", "off": "Wi-Fi off"}
JOB = re.compile(r"[a-f0-9]{32}")
COUNTRY = re.compile(r"[A-Z]{2}")
HEX_PSK = re.compile(r"[0-9a-fA-F]{64}")
MAX_REQUEST = 4096
# The hub gives up on a request root has not picked up within 30 seconds.
REQUEST_TIMEOUT = 120
ATTEMPTS = 3
CLIENT_WAIT = 30
PRIORITY = "10"


class Failure(ValueError):
    """A step that could not be done; the message reaches the app."""


# -- validation (the hub checks the same in bosun_hub/wifi.py) -------------

def check_ssid(value):
    try:
        size = len(value.encode("utf-8")) if isinstance(value, str) else 0
    except UnicodeEncodeError:
        size = 0
    if not 1 <= size <= 32 or any(unicodedata.category(char) == "Cc" for char in value):
        raise Failure("The Wi-Fi name must be 1 to 32 bytes without control characters")
    return value


def check_password(value):
    if (not isinstance(value, str) or not 8 <= len(value) <= 63
            or any(not " " <= char <= "~" for char in value)):
        raise Failure("The Wi-Fi password must be 8 to 63 printable ASCII characters")
    return value


def check_country(value):
    if not isinstance(value, str) or not COUNTRY.fullmatch(value):
        raise Failure("The country must be two capital letters, for example DE")
    return value


def parse_apply(request):
    """(mode, settings) from an apply request; an empty password keeps the stored one."""
    mode = request.get("mode")
    if mode not in MODES:
        raise Failure("Choose the Wi-Fi mode: hotspot, client or off")
    if mode == "off":
        return mode, None
    ssid = check_ssid(request.get("ssid"))
    password = request.get("password")
    password = None if password in (None, "") else check_password(password)
    if mode == "hotspot":
        return mode, (ssid, check_country(request.get("country")), password)
    return mode, (ssid, password)


# -- commands --------------------------------------------------------------

def redact(ctx, text):
    for secret in ctx.secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def command(ctx, *argv, timeout=60, check=True, log=True):
    """One fixed command without a shell. Its stdout is returned, never printed."""
    shown = " ".join("***" if part in ctx.secrets else redact(ctx, part) for part in argv)
    if log:
        print(f"+ {shown}", flush=True)
    try:
        result = subprocess.run(list(argv), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                errors="replace", timeout=timeout, env=ctx.env)
    except FileNotFoundError:
        raise Failure(f"{argv[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise Failure(f"{shown} did not finish within {timeout} seconds") from None
    errors = redact(ctx, result.stderr.strip())
    if check and result.returncode:
        detail = errors.splitlines()[-1] if errors else f"exit status {result.returncode}"
        raise Failure(f"{shown} failed: {detail}")
    return SimpleNamespace(code=result.returncode, out=result.stdout, err=errors)


def split_terse(line):
    """The fields of one ``nmcli -t`` line: ':' separates, '\\' escapes."""
    fields, current, escaped = [], [], False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    fields.append("".join(current))
    return fields


def nm_list(ctx):
    out = command(ctx, "nmcli", "-t", "-f", "NAME,UUID,TYPE,ACTIVE,DEVICE", "connection", "show",
                  timeout=30, log=False).out
    found = []
    for line in out.splitlines():
        fields = split_terse(line)
        if len(fields) == 5:
            name, uuid, kind, active, device = fields
            found.append(SimpleNamespace(name=name, uuid=uuid, type=kind, active=active == "yes", device=device))
    return found


def nm_find(connections, name, kind=None):
    return next((c for c in connections if c.name == name and kind in (None, c.type)), None)


def nm_value(ctx, uuid, field, secret=False):
    argv = ["nmcli", *(["-s"] if secret else []), "-e", "no", "-g", field, "connection", "show", "uuid", uuid]
    value = command(ctx, *argv, timeout=30, log=False).out
    value = value[:-1] if value.endswith("\n") else value
    if secret and value:
        ctx.secrets.add(value)
    return value


def wlan_connected(ctx):
    out = command(ctx, "nmcli", "-t", "-f", "DEVICE,STATE", "device", "status", timeout=30, log=False).out
    for line in out.splitlines():
        fields = split_terse(line)
        if len(fields) == 2 and fields[0] == WLAN:
            return fields[1].startswith("connected")
    return False


def unit_state(ctx):
    return command(ctx, "systemctl", "is-active", UNIT, check=False, log=False, timeout=30).out.strip()


def connected(ctx, mode):
    try:
        if mode == "hotspot":
            return unit_state(ctx) == "active"
        if mode == "client":
            return wlan_connected(ctx)
    except Failure:
        pass
    return False


# -- files -----------------------------------------------------------------

def make_dirs(directory):
    missing = []
    while not directory.exists():
        missing.append(directory)
        directory = directory.parent
    for path in reversed(missing):
        path.mkdir(mode=0o755)
        os.chmod(path, 0o755)  # the service runs with UMask=0077


def write_file(path, data, mode):
    make_dirs(path.parent)
    temporary = path.with_name(f".{path.name}.bosun-tmp")
    temporary.unlink(missing_ok=True)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def snapshot(path):
    """A file's bytes and mode, or None when it is absent."""
    try:
        return path.read_bytes(), stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return None


def install_missing(ctx, name, target):
    """Install a library file where it is missing; an existing one is kept."""
    path = ctx.root / target
    if path.exists():
        return False
    try:
        data = (ctx.root / LIBRARY / name).read_bytes()
    except FileNotFoundError:
        raise Failure(f"/{LIBRARY}/{name} is missing; rerun the Bosun installer") from None
    write_file(path, data.replace(b"\r\n", b"\n"), 0o644)
    return True


# -- hostapd configuration -------------------------------------------------

def _ssid2(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    try:
        return bytes.fromhex(value).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None


def hostapd_values(text):
    """The hotspot name and country, and whether a password is stored."""
    values = {}
    for line in text.splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "ssid2":
            key, value = "ssid", _ssid2(value)
        values[key] = value  # hostapd applies lines in order: the last one wins
    ssid, country = values.get("ssid"), values.get("country_code")
    passphrase, psk = values.get("wpa_passphrase") or "", values.get("wpa_psk") or ""
    try:
        check_ssid(ssid)
    except Failure:
        ssid = None
    secret = (8 <= len(passphrase) <= 63 and all(" " <= char <= "~" for char in passphrase)) \
        or bool(HEX_PSK.fullmatch(psk))
    return {"ssid": ssid, "country": country if country and COUNTRY.fullmatch(country) else None,
            "secret": secret}


def rewrite_hostapd(text, ssid, country, password):
    """Set name, country and (unless None) password; every other line stays."""
    wanted = {"ssid": ssid, "country_code": country}
    drop = {"ssid2"}
    if password is not None:
        wanted["wpa_passphrase"] = password
        drop.add("wpa_psk")  # it would take precedence over the new password
    lines, written = [], set()
    for line in text.splitlines():
        key = line.split("=", 1)[0] if "=" in line and not line.startswith("#") else None
        if key in drop:
            continue
        if key in wanted:
            if key not in written:
                lines.append(f"{key}={wanted[key]}")
                written.add(key)
            continue
        lines.append(line)
    lines += [f"{key}={value}" for key, value in wanted.items() if key not in written]
    return "\n".join(lines) + "\n"


def hostapd_conf(ctx):
    try:
        return hostapd_values((ctx.root / HOSTAPD_CONF).read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        return None


def complete(values):
    return bool(values and values["ssid"] and values["country"] and values["secret"])


# -- state -----------------------------------------------------------------

def blank():
    return {"mode": "off", "previous": None, "hotspot": {"ssid": None, "country": None},
            "client": {"ssid": None, "connection": None}}


def load_state(ctx):
    try:
        data = json.loads((ctx.root / CONFIG).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        print(f"/{CONFIG} is unreadable; detecting the Wi-Fi setup again", flush=True)
        return None
    if not isinstance(data, dict) or data.get("mode") not in MODES:
        return None
    state = blank()
    state["mode"] = data["mode"]
    if data.get("previous") in ("hotspot", "client"):
        state["previous"] = data["previous"]
    client = data.get("client")
    if isinstance(client, dict) and isinstance(client.get("connection"), str):
        state["client"]["connection"] = client["connection"]
    return state


def save_state(ctx, state):
    write_file(ctx.root / CONFIG, (json.dumps(state, indent=2) + "\n").encode("utf-8"), 0o600)


def detect(ctx):
    """The first run: the hotspot when its service is enabled, else an active
    Wi-Fi connection, else off."""
    state = blank()
    enabled = command(ctx, "systemctl", "is-enabled", UNIT, check=False, log=False, timeout=30).out.strip()
    wifi = [c for c in nm_list(ctx) if c.type == WIFI]
    active = sorted((c for c in wifi if c.active), key=lambda c: c.name != CLIENT)
    own = nm_find(wifi, CLIENT)
    if enabled == "enabled":
        state["mode"] = "hotspot"
    elif active:
        state["mode"] = "client"
    if active:
        state["client"]["connection"] = active[0].uuid
    elif own is not None:
        state["client"]["connection"] = own.uuid
    if state["mode"] == "off":
        state["previous"] = ("hotspot" if complete(hostapd_conf(ctx))
                             else "client" if state["client"]["connection"] else None)
    print(f"Detected the current Wi-Fi setup: {LABEL[state['mode']]}", flush=True)
    return state


def refresh(ctx, state):
    """Names as configured now: bosun.conf may be edited by hand."""
    values = hostapd_conf(ctx)
    state["hotspot"] = {"ssid": values["ssid"] if values and values["secret"] else None,
                        "country": values["country"] if values else None}
    wifi = [c for c in nm_list(ctx) if c.type == WIFI]
    uuid = state["client"]["connection"]
    if uuid not in {c.uuid for c in wifi}:
        own = nm_find(wifi, CLIENT)
        uuid = own.uuid if own is not None else None
    state["client"] = {"ssid": nm_value(ctx, uuid, SSID_FIELD) or None if uuid else None, "connection": uuid}


# -- modes -----------------------------------------------------------------

def plan(ctx, state, mode, settings):
    """Everything a change needs, checked before anything changes."""
    if mode == "hotspot":
        for path, package in PROGRAMS:
            if not (ctx.root / path).exists():
                raise Failure(f"The hotspot needs {package}; connect the Pi to the Internet "
                              "and rerun the Bosun installer")
        try:
            text = (ctx.root / HOSTAPD_CONF).read_text(encoding="utf-8")
        except FileNotFoundError:
            if settings is None:
                raise Failure("No hotspot is set up yet; choose Hotspot in the app") from None
            try:
                text = (ctx.root / LIBRARY / TEMPLATE).read_text(encoding="utf-8")
            except FileNotFoundError:
                raise Failure(f"/{LIBRARY}/{TEMPLATE} is missing; rerun the Bosun installer") from None
        except UnicodeDecodeError:
            raise Failure(f"/{HOSTAPD_CONF} is not UTF-8 text") from None
        text = text.replace("\r\n", "\n")
        if settings is not None:
            text = rewrite_hostapd(text, *settings)
        values = hostapd_values(text)
        if not values["secret"]:
            raise Failure("Enter a password for the hotspot")
        if not values["ssid"] or not values["country"]:
            raise Failure(f"The hotspot in /{HOSTAPD_CONF} has no name or country; set it up in the app")
        return {"conf": text if settings is not None else None}
    if mode == "client":
        wifi = [c for c in nm_list(ctx) if c.type == WIFI]
        if settings is None:
            uuid = state["client"]["connection"]
            if uuid is None or uuid not in {c.uuid for c in wifi}:
                raise Failure("No home Wi-Fi is set up yet; choose Home Wi-Fi in the app")
            return {"uuid": uuid, "ssid": state["client"]["ssid"]}
        ssid, password = settings
        own, keep = nm_find(wifi, CLIENT), False
        if password is None:
            # The stored password: bosun-wifi's own, or that of another saved
            # connection to the same network (one Raspberry Pi Imager made).
            for candidate in sorted(wifi, key=lambda c: c.name != CLIENT):
                if nm_value(ctx, candidate.uuid, SSID_FIELD) != ssid:
                    continue
                password = nm_value(ctx, candidate.uuid, PSK_FIELD, secret=True) or None
                if password is not None:
                    keep = own is not None and candidate.uuid == own.uuid
                    break
            if password is None:
                raise Failure(f"Enter the password for {ssid}")
        return {"ssid": ssid, "psk": None if keep else password, "own": own}
    return {}


def leave_hotspot(ctx):
    if (ctx.root / HOTSPOT_UNIT).exists():
        command(ctx, "systemctl", "stop", UNIT, timeout=120)
        command(ctx, "systemctl", "disable", UNIT)
    bridge = nm_find(nm_list(ctx), BRIDGE)
    if bridge is not None:
        # An idle bridge at 10.42.0.1 must not come back at the next start.
        command(ctx, "nmcli", "connection", "modify", "uuid", bridge.uuid, "connection.autoconnect", "no")
        if bridge.active:
            command(ctx, "nmcli", "connection", "down", "uuid", bridge.uuid, check=False)


def hostapd_enabled(ctx):
    """True/False from hostapd's control socket, None when it cannot be asked."""
    try:
        result = command(ctx, "hostapd_cli", "-p", "/run/hostapd", "-i", WLAN, "status",
                         check=False, log=False, timeout=10)
    except Failure:
        return None
    if result.code:
        return None
    for line in result.out.splitlines():
        if line.startswith("state="):
            return line[len("state="):].strip() == "ENABLED"
    return None


def wait_hotspot(ctx):
    deadline = time.monotonic() + ctx.hotspot_timeout
    steady = 0
    while True:
        state = unit_state(ctx)
        if state == "active":
            enabled = hostapd_enabled(ctx)
            if enabled:
                return
            # Without a control socket: active on three checks in a row.
            steady = steady + 1 if enabled is None else 0
            if steady >= 3:
                return
        else:
            steady = 0
        if time.monotonic() >= deadline:
            raise Failure(f"The hotspot did not start ({UNIT} is {state or 'unknown'}); "
                          f"see journalctl -u {UNIT}")
        time.sleep(ctx.poll)


def enter_hotspot(ctx, step):
    if step["conf"] is not None:
        write_file(ctx.root / HOSTAPD_CONF, step["conf"].encode("utf-8"), 0o600)
    install_missing(ctx, "80-bosun-hotspot.conf", NM_CONF)
    command(ctx, "nmcli", "general", "reload", "conf")
    command(ctx, "nmcli", "device", "set", WLAN, "managed", "no", check=False)
    bridge = nm_find(nm_list(ctx), BRIDGE)
    if bridge is None:
        command(ctx, "nmcli", "connection", "add", "type", "bridge", "ifname", BRIDGE_DEVICE,
                "con-name", BRIDGE, *BRIDGE_SETTINGS)
    else:
        command(ctx, "nmcli", "connection", "modify", "uuid", bridge.uuid, "connection.autoconnect", "yes")
    if install_missing(ctx, UNIT, HOTSPOT_UNIT):
        command(ctx, "systemctl", "daemon-reload")
    command(ctx, "nmcli", "radio", "wifi", "on")
    command(ctx, "systemctl", "enable", UNIT)
    command(ctx, "systemctl", "restart", UNIT, timeout=120)
    wait_hotspot(ctx)


def configure_client(ctx, step):
    settings = [SSID_FIELD, step["ssid"], "802-11-wireless-security.key-mgmt", "wpa-psk"]
    if step["psk"] is not None:
        settings += [PSK_FIELD, step["psk"]]
    settings += ["connection.autoconnect", "yes", "connection.autoconnect-priority", PRIORITY]
    if step["own"] is not None:
        command(ctx, "nmcli", "connection", "modify", "uuid", step["own"].uuid, *settings,
                "connection.interface-name", WLAN)
        return step["own"].uuid
    command(ctx, "nmcli", "connection", "add", "type", "wifi", "con-name", CLIENT, "ifname", WLAN, *settings)
    created = nm_find(nm_list(ctx), CLIENT, WIFI)
    if created is None:
        raise Failure(f"NetworkManager did not create {CLIENT}")
    return created.uuid


def connection_up(ctx, uuid, ssid):
    result = command(ctx, "nmcli", "--wait", str(CLIENT_WAIT), "connection", "up", "uuid", uuid,
                     check=False, timeout=CLIENT_WAIT + 30)
    if result.code == 0:
        return
    detail = result.err.splitlines()[-1] if result.err else f"exit status {result.code}"
    lower, name = detail.lower(), ssid or "the network"
    if "secrets were required" in lower or "password" in lower:
        raise Failure(f"Wrong password for {name}")
    if "no network with ssid" in lower or "not found" in lower:
        raise Failure(f"{name} was not found")
    if "timeout" in lower or "timed out" in lower:
        raise Failure(f"Joining {name} timed out")
    raise Failure(f"Joining {name} failed: {detail}")


def enter_client(ctx, state, step):
    leave_hotspot(ctx)
    (ctx.root / NM_CONF).unlink(missing_ok=True)
    command(ctx, "nmcli", "general", "reload", "conf")
    command(ctx, "nmcli", "device", "set", WLAN, "managed", "yes")
    command(ctx, "nmcli", "radio", "wifi", "on")
    uuid = configure_client(ctx, step) if "own" in step else step["uuid"]
    connection_up(ctx, uuid, step["ssid"])
    state["client"]["connection"] = uuid


def enter_off(ctx):
    leave_hotspot(ctx)
    for connection in nm_list(ctx):
        if connection.type == WIFI and connection.active:
            command(ctx, "nmcli", "connection", "down", "uuid", connection.uuid, check=False)
    command(ctx, "nmcli", "radio", "wifi", "off")


def enter(ctx, state, mode, step):
    if mode == "hotspot":
        enter_hotspot(ctx, step)
    elif mode == "client":
        enter_client(ctx, state, step)
    else:
        enter_off(ctx)


def restore(ctx, state, previous, files, bridge, client):
    """Put back the files and connections a failed change touched, then the previous mode."""
    if (ctx.root / HOTSPOT_UNIT).exists():
        # Never leave an enabled or restarting unit behind a file put back
        # or removed below; the previous mode enables it again if it had it.
        command(ctx, "systemctl", "stop", UNIT, check=False, timeout=120)
        command(ctx, "systemctl", "disable", UNIT, check=False)
    unit_changed = False
    for name, saved in files.items():
        path = ctx.root / name
        if snapshot(path) == saved:
            continue
        if saved is None:
            path.unlink(missing_ok=True)
        else:
            write_file(path, *saved)
        unit_changed |= name == HOTSPOT_UNIT
    if unit_changed:
        command(ctx, "systemctl", "daemon-reload")
    command(ctx, "nmcli", "general", "reload", "conf")
    connections = nm_list(ctx)
    if client is not None:
        own = nm_find(connections, CLIENT, WIFI)
        if client["uuid"] is None and own is not None:
            command(ctx, "nmcli", "connection", "delete", "uuid", own.uuid)
        elif client["uuid"] is not None:
            settings = [SSID_FIELD, client["ssid"]]
            if client["psk"]:
                settings += [PSK_FIELD, client["psk"]]
            command(ctx, "nmcli", "connection", "modify", "uuid", client["uuid"], *settings)
    if not bridge and (created := nm_find(connections, BRIDGE)) is not None:
        command(ctx, "nmcli", "connection", "delete", "uuid", created.uuid)
    enter(ctx, state, previous, plan(ctx, state, previous, None))


def change(ctx, state, mode, settings=None):
    """Switch to mode; when that fails, restore the previous mode and report why."""
    previous = state["mode"]
    step = plan(ctx, state, mode, settings)  # nothing has changed when this fails
    files = {name: snapshot(ctx.root / name) for name in (HOSTAPD_CONF, NM_CONF, HOTSPOT_UNIT)}
    bridge = nm_find(nm_list(ctx), BRIDGE) is not None
    client = None
    if mode == "client" and settings is not None:
        own = step["own"]
        client = ({"uuid": None} if own is None else
                  {"uuid": own.uuid, "ssid": nm_value(ctx, own.uuid, SSID_FIELD),
                   "psk": nm_value(ctx, own.uuid, PSK_FIELD, secret=True)})
    print(f"Changing the Wi-Fi from {LABEL[previous]} to {LABEL[mode]}", flush=True)
    try:
        enter(ctx, state, mode, step)
    except (Failure, OSError) as error:
        failure = str(error) or type(error).__name__
        print(f"{failure}; restoring {LABEL[previous]}", flush=True)
        try:
            restore(ctx, state, previous, files, bridge, client)
        except (Failure, OSError) as second:
            raise Failure(f"{failure}. Restoring the previous setting ({LABEL[previous]}) "
                          f"failed too: {second or type(second).__name__}") from None
        raise Failure(f"{failure}. The previous setting ({LABEL[previous]}) was restored") from None
    if mode == "off" and previous != "off":
        state["previous"] = previous
    state["mode"] = mode


def toggle(ctx, state):
    """On -> off; off -> the mode it had before."""
    if state["mode"] != "off":
        change(ctx, state, "off")
        return
    mode = state["previous"]
    if mode is None:
        mode = ("hotspot" if complete(hostapd_conf(ctx))
                else "client" if state["client"]["connection"] else None)
    if mode is None:
        raise Failure("Wi-Fi is not set up yet; choose Hotspot or Home Wi-Fi in the app")
    change(ctx, state, mode)


# -- requests and results --------------------------------------------------

def read_status(ctx):
    try:
        status = json.loads((ctx.state / STATUS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return status if isinstance(status, dict) else None


def publish(ctx, job, phase, state=None, error=None, last=None):
    """Root's world-readable result; it never holds a password."""
    error = redact(ctx, error) if error else error
    if state is not None:
        status = {"mode": state["mode"], "hotspot": dict(state["hotspot"]),
                  "client": {"ssid": state["client"]["ssid"]},
                  "connected": phase != "applying" and connected(ctx, state["mode"])}
    else:
        last = last if isinstance(last, dict) and last.get("mode") in MODES else {}
        status = {"mode": last.get("mode", "off"),
                  "hotspot": last.get("hotspot") or {"ssid": None, "country": None},
                  "client": last.get("client") or {"ssid": None},
                  "connected": bool(last.get("connected"))}
    status = {"job": job, "phase": phase, **status, "error": error, "time": int(time.time())}
    text = redact(ctx, json.dumps(status))
    temporary = ctx.state / f".{STATUS}.tmp"
    temporary.unlink(missing_ok=True)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, ctx.state / STATUS)
    print(f"Bosun Wi-Fi {job}: {phase}, {LABEL[status['mode']]}" + (f" ({error})" if error else ""),
          flush=True)
    return json.loads(text)


def open_directory(path, directory=None):
    return os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)


def take_request(ctx):
    """The hub's request and its age, removed from the hub's directory: it may hold a password."""
    try:
        directory = open_directory(ctx.root / REQUEST_DIR)
    except FileNotFoundError:
        return None
    try:
        try:
            fd = os.open(REQUEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                         dir_fd=directory)
        except FileNotFoundError:
            return None
        except OSError:
            fd = None  # a link
        data = None
        if fd is not None:
            try:
                info = os.fstat(fd)
                if stat.S_ISREG(info.st_mode) and info.st_size <= MAX_REQUEST:
                    data = os.read(fd, MAX_REQUEST + 1)
                    age = time.time() - info.st_mtime
            finally:
                os.close(fd)
        try:
            os.unlink(REQUEST, dir_fd=directory)
        except FileNotFoundError:
            pass
        except OSError as error:
            print(f"Cannot remove the Wi-Fi request: {error.strerror}", flush=True)
    finally:
        os.close(directory)
    if data is None or len(data) > MAX_REQUEST:
        print("Ignoring an unsafe Wi-Fi request", flush=True)
        return b"", 0.0
    return data, age


def handle(ctx, data, age):
    try:
        request = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        request = None
    job = request.get("job") if isinstance(request, dict) else None
    if not isinstance(job, str) or not JOB.fullmatch(job):
        if data:
            print("Ignoring an invalid Wi-Fi request", flush=True)
        return None
    last = read_status(ctx)
    if last is not None and last.get("job") == job:
        print(f"Wi-Fi request {job} was handled already", flush=True)
        return None
    ctx.secrets = set()
    try:
        # An invalid one never reaches a command; redacting it could garble messages.
        ctx.secrets.add(check_password(request.get("password")))
    except Failure:
        pass
    try:
        publish(ctx, job, "applying", last=last)
        state, error = None, None
        try:
            state = load_state(ctx)
            if state is None:
                state = detect(ctx)
                save_state(ctx, state)
            refresh(ctx, state)
            if age > REQUEST_TIMEOUT:
                raise Failure("The Wi-Fi request expired; try again")
            action = request.get("action")
            if action == "apply":
                change(ctx, state, *parse_apply(request))
            elif action == "toggle":
                toggle(ctx, state)
            elif action != "status":
                raise Failure("Unknown Wi-Fi action")
        except (Failure, OSError) as failure:
            error = str(failure) or type(failure).__name__
        except Exception as failure:  # noqa: BLE001 - the hub still needs a result
            print(redact(ctx, traceback.format_exc()), flush=True)
            error = f"Unexpected {type(failure).__name__} in the Wi-Fi helper"
        if state is not None:
            try:
                refresh(ctx, state)
                save_state(ctx, state)
            except (Failure, OSError) as failure:
                error = error or str(failure)
        return publish(ctx, job, "error" if error else "done", state=state, error=error, last=last)
    finally:
        ctx.secrets = set()


def check_owned(path):
    info = os.lstat(path)
    # geteuid() is root in the service; fixture tests run as their own user.
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(f"Refusing to use {path}: it must be a root-owned directory "
                         "not writable by group or others")


def run(ctx):
    """Every request written before this run ends; None while another run is active."""
    ctx.state.mkdir(parents=True, exist_ok=True, mode=0o755)
    check_owned(ctx.state)
    lock = os.open(ctx.state / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another Bosun Wi-Fi run is active", flush=True)
            return None
        results = []
        # Path events that arrive during a run are lost: catch up here.
        for _ in range(ATTEMPTS):
            request = take_request(ctx)
            if request is None:
                break
            result = handle(ctx, *request)
            if result is not None:
                results.append(result)
        return results
    finally:
        os.close(lock)


def context(root, hotspot_timeout=20.0, poll=1.0):
    root = Path(root)
    return SimpleNamespace(root=root, state=root / STATE, hotspot_timeout=hotspot_timeout, poll=poll,
                           secrets=set(), env={**os.environ, "LC_ALL": "C"})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/"))
    parser.add_argument("--hotspot-timeout", type=float, default=20.0,
                        help="seconds the hotspot may take to start")
    args = parser.parse_args(argv)
    try:
        run(context(args.root, args.hotspot_timeout))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Bosun Wi-Fi: {error}\n")


if __name__ == "__main__":
    main()
