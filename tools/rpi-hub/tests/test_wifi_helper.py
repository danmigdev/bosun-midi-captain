"""The root Wi-Fi helper: detection, the three modes, toggle, rollback, no secrets.

nmcli, systemctl and hostapd_cli are fakes on PATH sharing one JSON "world"
(NetworkManager's connections, the hotspot unit, the radio, the networks in
range); every call is recorded. Files live below a fixture root. Nothing here
runs a real system tool or touches the real /etc.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

TOOLS = Path(__file__).resolve().parents[1]
SOURCE = TOOLS / "wifi/bosun_wifi.py"
if os.name != "nt":  # fcntl is POSIX
    spec = importlib.util.spec_from_file_location("bosun_wifi_helper", SOURCE)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="the root helper needs POSIX directory descriptors; run these tests on Linux or WSL")

ETH_UUID = "11111111-eth0"
HOME_PASSWORD = "home-password-1"
HOTSPOT_PASSWORD = "hotspot-secret-9"

FAKE_TOOL = r'''
import json, os, sys
from pathlib import Path

name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ["EVENT_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join([name, *args]) + "\n")
world_path = Path(os.environ["FAKE_WORLD"])
world = json.loads(world_path.read_text())
root = Path(os.environ["FAKE_ROOT"])
WIFI = "802-11-wireless"
UNIT_FILE = root / "etc/systemd/system/bosun-hotspot.service"


def done(code=0):
    world_path.write_text(json.dumps(world))
    sys.exit(code)


def fail(message, code):
    sys.stderr.write(message + "\n")
    done(code)


def escape(value):
    return value.replace("\\", "\\\\").replace(":", "\\:")


def find(ref):
    for c in world["connections"]:
        if (ref[0] == "uuid" and c["uuid"] == ref[1]) or (ref[0] != "uuid" and c["name"] == ref[0]):
            return c
    fail("Error: unknown connection '%s'." % ref[-1], 10)


def drop_wifi():
    for c in world["connections"]:
        if c["type"] == WIFI and c["active"]:
            c["active"], c["device"] = False, ""


def hostapd_ok():
    try:
        text = (root / "etc/hostapd/bosun.conf").read_text()
    except FileNotFoundError:
        return False
    values = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value
    return (1 <= len(values.get("ssid", "").encode()) <= 32
            and 8 <= len(values.get("wpa_passphrase", "")) <= 63
            and len(values.get("country_code", "")) == 2)


unit = world["unit"]
if name == "nmcli":
    if world.get("nm_down"):
        fail("Error: NetworkManager is not running.", 8)
    show_secrets = "-s" in args
    opts, rest, i = {}, [], 0
    while i < len(args):
        if args[i] in ("-s", "-t"):
            i += 1
        elif args[i] in ("-f", "-e", "-g", "--wait"):
            opts[args[i]] = args[i + 1]
            i += 2
        else:
            rest.append(args[i])
            i += 1
    if rest == ["connection", "show"] and opts.get("-f") == "NAME,UUID,TYPE,ACTIVE,DEVICE":
        for c in world["connections"]:
            print(":".join(escape(v) for v in (c["name"], c["uuid"], c["type"],
                                                "yes" if c["active"] else "no", c["device"])))
    elif rest[:2] == ["connection", "show"] and "-g" in opts:
        assert opts.get("-e") == "no", args
        c = find(rest[2:])
        if opts["-g"] == "802-11-wireless.ssid":
            print(c.get("ssid") or "")
        elif opts["-g"] == "802-11-wireless-security.psk":
            print((c.get("psk") or "") if show_secrets else "")
        else:
            fail("unhandled field", 99)
    elif rest == ["device", "status"] and opts.get("-f") == "DEVICE,STATE":
        print("eth0:connected")
        state = ("unavailable" if not world["radio"] else "unmanaged" if not world["managed"]
                 else "connected" if any(c["type"] == WIFI and c["active"] for c in world["connections"])
                 else "disconnected")
        print("wlan0:" + state)
    elif rest == ["general", "reload", "conf"]:
        if (root / "etc/NetworkManager/conf.d/80-bosun-hotspot.conf").exists():
            world["managed"] = False
            drop_wifi()
    elif rest[:4] == ["device", "set", "wlan0", "managed"] and len(rest) == 5:
        world["managed"] = rest[4] == "yes"
        if not world["managed"]:
            drop_wifi()
    elif rest[:2] == ["radio", "wifi"] and rest[2] in ("on", "off"):
        world["radio"] = rest[2] == "on"
        if not world["radio"]:
            drop_wifi()
    elif rest[:2] == ["connection", "add"]:
        kv = dict(zip(rest[2::2], rest[3::2]))
        kind = {"wifi": WIFI, "bridge": "bridge"}[kv.pop("type")]
        world["serial"] = world.get("serial", 0) + 1
        c = {"name": kv.pop("con-name"), "uuid": "uuid-%d" % world["serial"], "type": kind,
             "active": False, "device": "", "ssid": kv.pop("802-11-wireless.ssid", None),
             "psk": kv.pop("802-11-wireless-security.psk", None), "props": kv}
        if kind == WIFI and not c["ssid"]:
            fail("Error: 802-11-wireless.ssid: property is missing.", 2)
        world["connections"].append(c)
        print("Connection '%s' (%s) successfully added." % (c["name"], c["uuid"]))
    elif rest[:3] == ["connection", "modify", "uuid"]:
        c = find(rest[2:4])
        pairs = rest[4:]
        for key, value in zip(pairs[::2], pairs[1::2]):
            if key == "802-11-wireless.ssid":
                c["ssid"] = value
            elif key == "802-11-wireless-security.psk":
                c["psk"] = value
            else:
                c.setdefault("props", {})[key] = value
    elif rest[:3] == ["connection", "delete", "uuid"]:
        c = find(rest[2:4])
        world["connections"].remove(c)
    elif rest[:3] == ["connection", "up", "uuid"]:
        c = find(rest[2:4])
        if c["type"] == WIFI:
            if not world["radio"] or not world["managed"]:
                fail("Error: Connection activation failed: No suitable device found for this connection.", 4)
            if c["ssid"] not in world["networks"]:
                fail("Error: Connection activation failed: No network with SSID '%s' found." % c["ssid"], 10)
            if world["networks"][c["ssid"]] != c.get("psk"):
                fail("Error: Connection activation failed: Secrets were required, but not provided.", 4)
            drop_wifi()
            c["device"] = "wlan0"
        c["active"] = True
        print("Connection successfully activated")
    elif rest[:3] == ["connection", "down", "uuid"]:
        c = find(rest[2:4])
        if not c["active"]:
            fail("Error: '%s' is not an active connection." % c["name"], 10)
        c["active"], c["device"] = False, ""
    else:
        fail("unhandled nmcli call", 99)
elif name == "systemctl":
    command, rest = args[0], args[1:]
    if command == "daemon-reload":
        world["reloads"] = world.get("reloads", 0) + 1
    elif rest != ["bosun-hotspot.service"]:
        fail("unhandled systemctl call", 99)
    elif command == "is-enabled":
        if not UNIT_FILE.exists():
            fail("Failed to get unit file state for bosun-hotspot.service: No such file or directory", 1)
        print("enabled" if unit["enabled"] else "disabled")
        done(0 if unit["enabled"] else 1)
    elif command == "is-active":
        print(unit["active"])
        done(0 if unit["active"] == "active" else 3)
    elif command in ("enable", "disable"):
        if not UNIT_FILE.exists():
            fail("Failed to %s unit: Unit file bosun-hotspot.service does not exist." % command, 1)
        unit["enabled"] = command == "enable"
    elif command == "stop":
        unit["active"] = "inactive"
    elif command == "restart":
        if not UNIT_FILE.exists():
            fail("Failed to restart bosun-hotspot.service: Unit bosun-hotspot.service not found.", 5)
        bridge = next((c for c in world["connections"] if c["name"] == "bosun-ap"), None)
        if bridge is None:  # ExecStartPre=nmcli --wait 30 connection up bosun-ap
            unit["active"] = "failed"
            fail("Job for bosun-hotspot.service failed because the control process exited with error code.", 1)
        bridge["active"], bridge["device"] = True, "bosunap"
        # Type=simple: the restart succeeds even when hostapd then exits.
        ok = hostapd_ok() and world["radio"] and not world["managed"] and not world.get("hostapd_fails")
        unit["active"] = "active" if ok else "failed"
    else:
        fail("unhandled systemctl call", 99)
elif name == "hostapd_cli":
    assert args == ["-p", "/run/hostapd", "-i", "wlan0", "status"], args
    if unit["active"] == "active" and world.get("control_socket", True):
        print("state=ENABLED")
    else:
        print("Failed to connect to hostapd - wpa_ctrl_open: No such file or directory")
        done(255)
done(0)
'''

READ_ONLY = re.compile(r"^(nmcli .*(connection show|device status)|systemctl is-(enabled|active) |hostapd_cli )")


class World:
    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self) -> dict:
        return json.loads(self.path.read_text())

    def set(self, data: dict) -> None:
        self.path.write_text(json.dumps(data))

    def update(self, **changes) -> None:
        data = self.get()
        data.update(changes)
        self.set(data)

    def connection(self, name: str):
        return next((c for c in self.get()["connections"] if c["name"] == name), None)


def eth0():
    return {"name": "netplan-eth0", "uuid": ETH_UUID, "type": "802-3-ethernet", "active": True,
            "device": "eth0"}


@pytest.fixture
def pi(tmp_path, monkeypatch):
    return make_pi(tmp_path, monkeypatch)


def make_pi(tmp_path, monkeypatch):
    """A fixture root, the fake tools on PATH and the helper's context."""
    root = tmp_path / "pi"
    for directory in ("var/lib/bosun-hub/wifi", "etc/bosun", "etc/hostapd", "etc/NetworkManager/conf.d",
                      "etc/systemd/system", "usr/sbin", "usr/local/share/bosun-wifi"):
        (root / directory).mkdir(parents=True)
    library = root / "usr/local/share/bosun-wifi"
    shutil.copy(TOOLS / "hotspot/80-bosun-hotspot.conf", library)
    shutil.copy(TOOLS / "hotspot/hostapd.conf.example", library)
    shutil.copy(TOOLS / "systemd/bosun-hotspot.service", library)
    for program in ("hostapd", "dnsmasq"):
        (root / "usr/sbin" / program).write_text("")
    binary = tmp_path / "fake-bin"
    binary.mkdir()
    for name in ("nmcli", "systemctl", "hostapd_cli"):
        (binary / name).write_text(f"#!{sys.executable}\n" + FAKE_TOOL)
        (binary / name).chmod(0o755)
    events = tmp_path / "events.log"
    events.touch()
    world = World(tmp_path / "world.json")
    world.set({"connections": [eth0()], "unit": {"enabled": False, "active": "inactive"},
               "radio": True, "managed": True, "networks": {"HomeNet": HOME_PASSWORD}})
    monkeypatch.setenv("PATH", f"{binary}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("EVENT_LOG", str(events))
    monkeypatch.setenv("FAKE_WORLD", str(world.path))
    monkeypatch.setenv("FAKE_ROOT", str(root))
    ctx = helper.context(root, hotspot_timeout=1.0, poll=0.05)
    return SimpleNamespace(root=root, ctx=ctx, world=world, events=events, tmp=tmp_path)


def hostapd_conf(ssid="Bosun-Hotspot", password=HOTSPOT_PASSWORD, country="DE"):
    template = (TOOLS / "hotspot/hostapd.conf.example").read_text()
    return (template.replace("ssid=Bosun-Hotspot", f"ssid={ssid}")
            .replace("country_code=\n", f"country_code={country}\n")
            .replace("wpa_passphrase=\n", f"wpa_passphrase={password}\n"))


def manual_hotspot(pi, *, home_client=True):
    """The tested Pi: a hand-made hotspot (hotspot/README.md) and Imager's Wi-Fi."""
    (pi.root / "etc/hostapd/bosun.conf").write_text(hostapd_conf())
    (pi.root / "etc/hostapd/bosun.conf").chmod(0o600)
    shutil.copy(TOOLS / "hotspot/80-bosun-hotspot.conf", pi.root / "etc/NetworkManager/conf.d")
    shutil.copy(TOOLS / "systemd/bosun-hotspot.service", pi.root / "etc/systemd/system")
    connections = [eth0(),
                   {"name": "bosun-ap", "uuid": "uuid-bridge", "type": "bridge", "active": True,
                    "device": "bosunap", "props": {"connection.autoconnect": "yes"}},
                   {"name": "bosun-hotspot", "uuid": "uuid-old-ap", "type": "802-11-wireless", "active": False,
                    "device": "", "ssid": "Bosun-Hotspot", "psk": "old-ap-password"}]
    if home_client:
        connections.append({"name": "netplan-wlan0-bosun", "uuid": "uuid-imager", "type": "802-11-wireless",
                            "active": False, "device": "", "ssid": "HomeNet", "psk": HOME_PASSWORD})
    pi.world.update(connections=connections, unit={"enabled": True, "active": "active"},
                    radio=True, managed=False)


def home_client(pi, name="netplan-wlan0-bosun", uuid="uuid-imager"):
    """A Pi on the home network, as Raspberry Pi Imager sets it up."""
    pi.world.update(connections=[eth0(), {"name": name, "uuid": uuid, "type": "802-11-wireless", "active": True,
                                          "device": "wlan0", "ssid": "HomeNet", "psk": HOME_PASSWORD}],
                    managed=True, radio=True)


def request(pi, **fields):
    job = secrets.token_hex(16)
    (pi.root / "var/lib/bosun-hub/wifi/request.json").write_text(json.dumps({"job": job, **fields}))
    return job


def events(pi):
    return pi.events.read_text().splitlines()


def mutations(pi):
    return [line for line in events(pi) if not READ_ONLY.match(line)]


def run(pi, *secret_values):
    """One helper run; checks what every run must guarantee."""
    results = helper.run(pi.ctx)
    status_path = pi.ctx.state / "status.json"
    for result in results or ():
        assert json.loads(status_path.read_text()) == results[-1]
        assert stat.S_IMODE(status_path.stat().st_mode) == 0o644
        assert set(result) == {"job", "phase", "mode", "hotspot", "client", "connected", "error", "time"}
    # The request (it may hold a password) never stays in the hub's directory.
    assert not (pi.root / "var/lib/bosun-hub/wifi/request.json").exists()
    # Ethernet is never touched.
    for line in mutations(pi):
        assert "eth0" not in line and ETH_UUID not in line, line
    for value in (HOME_PASSWORD, HOTSPOT_PASSWORD, *secret_values):
        for path in (status_path, pi.root / "etc/bosun/wifi.json"):
            if path.exists():
                assert value not in path.read_text(), path
    config = pi.root / "etc/bosun/wifi.json"
    if config.exists():
        assert stat.S_IMODE(config.stat().st_mode) == 0o600
    return results


def single(pi, *secret_values):
    [result] = run(pi, *secret_values)
    return result


# -- detection ---------------------------------------------------------------

def test_the_tested_pi_is_detected_as_hotspot_without_changing_anything(pi, capsys):
    manual_hotspot(pi)
    job = request(pi, action="status")
    result = single(pi)
    assert result["job"] == job and result["phase"] == "done" and result["error"] is None
    assert result["mode"] == "hotspot" and result["connected"] is True
    assert result["hotspot"] == {"ssid": "Bosun-Hotspot", "country": "DE"}
    assert result["client"] == {"ssid": None}
    assert mutations(pi) == []
    state = json.loads((pi.root / "etc/bosun/wifi.json").read_text())
    assert state["mode"] == "hotspot" and state["client"]["connection"] is None
    output = capsys.readouterr()
    assert HOTSPOT_PASSWORD not in output.out + output.err and HOME_PASSWORD not in output.out + output.err


def test_an_active_wifi_connection_is_detected_as_client(pi):
    home_client(pi)
    request(pi, action="status")
    result = single(pi)
    assert (result["mode"], result["client"], result["connected"]) == ("client", {"ssid": "HomeNet"}, True)
    assert json.loads((pi.root / "etc/bosun/wifi.json").read_text())["client"]["connection"] == "uuid-imager"


def test_nothing_configured_is_detected_as_off(pi):
    request(pi, action="status")
    result = single(pi)
    assert (result["mode"], result["connected"], result["hotspot"]["ssid"]) == ("off", False, None)
    assert json.loads((pi.root / "etc/bosun/wifi.json").read_text())["previous"] is None


def test_a_stopped_hotspot_is_off_and_the_toggle_starts_it(pi):
    manual_hotspot(pi, home_client=False)
    pi.world.update(unit={"enabled": False, "active": "inactive"})
    request(pi, action="status")
    assert single(pi)["mode"] == "off"
    request(pi, action="toggle")
    result = single(pi)
    assert (result["phase"], result["mode"], result["connected"]) == ("done", "hotspot", True)
    assert pi.world.get()["unit"] == {"enabled": True, "active": "active"}


# -- client ------------------------------------------------------------------

def test_client_replaces_the_hotspot_and_joins_the_network(pi):
    manual_hotspot(pi)
    job = request(pi, action="apply", mode="client", ssid="HomeNet", password=HOME_PASSWORD)
    result = single(pi)
    assert (result["job"], result["phase"], result["error"]) == (job, "done", None)
    assert (result["mode"], result["client"], result["connected"]) == ("client", {"ssid": "HomeNet"}, True)
    world = pi.world.get()
    assert world["unit"] == {"enabled": False, "active": "inactive"} and world["managed"] and world["radio"]
    assert not (pi.root / "etc/NetworkManager/conf.d/80-bosun-hotspot.conf").exists()
    own = pi.world.connection("bosun-wifi")
    assert own["active"] and own["ssid"] == "HomeNet" and own["psk"] == HOME_PASSWORD
    assert own["props"]["connection.autoconnect"] == "yes"
    assert own["props"]["connection.autoconnect-priority"] == "10"
    bridge = pi.world.connection("bosun-ap")
    assert not bridge["active"] and bridge["props"]["connection.autoconnect"] == "no"
    steps = mutations(pi)
    order = [next(i for i, line in enumerate(steps) if line.startswith(prefix)) for prefix in (
        "systemctl stop bosun-hotspot.service", "systemctl disable bosun-hotspot.service",
        "nmcli general reload conf", "nmcli device set wlan0 managed yes", "nmcli radio wifi on",
        "nmcli connection add type wifi con-name bosun-wifi ifname wlan0", "nmcli --wait 30 connection up uuid")]
    assert order == sorted(order)
    # The hand-made hotspot's configuration stays for a later switch back.
    assert (pi.root / "etc/hostapd/bosun.conf").read_text() == hostapd_conf()
    state = json.loads((pi.root / "etc/bosun/wifi.json").read_text())
    assert state["client"] == {"ssid": "HomeNet", "connection": own["uuid"]}


def test_a_wrong_password_restores_the_hotspot(pi):
    manual_hotspot(pi)
    before = (pi.root / "etc/NetworkManager/conf.d/80-bosun-hotspot.conf").read_bytes()
    request(pi, action="apply", mode="client", ssid="HomeNet", password="not-the-password")
    result = single(pi, "not-the-password")
    assert result["phase"] == "error" and result["mode"] == "hotspot" and result["connected"] is True
    assert result["error"].startswith("Wrong password for HomeNet")
    assert "The previous setting (hotspot) was restored" in result["error"]
    assert pi.world.connection("bosun-wifi") is None
    assert (pi.root / "etc/NetworkManager/conf.d/80-bosun-hotspot.conf").read_bytes() == before
    world = pi.world.get()
    assert world["unit"] == {"enabled": True, "active": "active"} and not world["managed"]
    assert pi.world.connection("bosun-ap")["props"]["connection.autoconnect"] == "yes"
    assert json.loads((pi.root / "etc/bosun/wifi.json").read_text())["mode"] == "hotspot"


def test_a_network_out_of_range_restores_the_previous_network(pi):
    home_client(pi)
    request(pi, action="status")
    run(pi)
    request(pi, action="apply", mode="client", ssid="Elsewhere", password="elsewhere-pass")
    result = single(pi, "elsewhere-pass")
    assert result["phase"] == "error" and result["error"].startswith("Elsewhere was not found")
    assert "(home Wi-Fi) was restored" in result["error"]
    assert (result["mode"], result["client"], result["connected"]) == ("client", {"ssid": "HomeNet"}, True)
    assert pi.world.connection("bosun-wifi") is None
    assert pi.world.connection("netplan-wlan0-bosun")["active"]


def test_changing_the_network_of_bosun_wifi_is_undone_on_failure(pi):
    home_client(pi, name="bosun-wifi", uuid="uuid-own")
    request(pi, action="status")
    run(pi)
    request(pi, action="apply", mode="client", ssid="Elsewhere", password="elsewhere-pass")
    assert single(pi, "elsewhere-pass")["phase"] == "error"
    own = pi.world.connection("bosun-wifi")
    assert (own["uuid"], own["ssid"], own["psk"], own["active"]) == ("uuid-own", "HomeNet", HOME_PASSWORD, True)
    restore = [line for line in mutations(pi) if line.startswith("nmcli connection modify uuid uuid-own")][-1]
    assert HOME_PASSWORD in restore  # the fake's log; the helper itself never prints it


def test_without_a_password_the_stored_one_is_kept(pi, capsys):
    home_client(pi, name="bosun-wifi", uuid="uuid-own")
    request(pi, action="apply", mode="client", ssid="HomeNet")
    result = single(pi)
    assert (result["phase"], result["mode"]) == ("done", "client")
    modify = [line for line in mutations(pi) if line.startswith("nmcli connection modify uuid uuid-own")]
    assert modify and "802-11-wireless-security.psk" not in modify[0]
    assert pi.world.connection("bosun-wifi")["psk"] == HOME_PASSWORD
    assert HOME_PASSWORD not in capsys.readouterr().out


def test_without_a_password_imagers_stored_password_is_reused(pi, capsys):
    manual_hotspot(pi)
    request(pi, action="apply", mode="client", ssid="HomeNet", password="")
    result = single(pi)
    assert (result["phase"], result["mode"], result["connected"]) == ("done", "client", True)
    assert pi.world.connection("bosun-wifi")["psk"] == HOME_PASSWORD
    output = capsys.readouterr().out
    assert HOME_PASSWORD not in output and "802-11-wireless-security.psk ***" in output


def test_without_a_password_an_unknown_network_changes_nothing(pi):
    manual_hotspot(pi)
    request(pi, action="apply", mode="client", ssid="Studio")
    result = single(pi)
    assert result["phase"] == "error" and result["error"] == "Enter the password for Studio"
    assert result["mode"] == "hotspot" and mutations(pi) == []


# -- hotspot -----------------------------------------------------------------

def test_hotspot_from_scratch_installs_every_piece(pi):
    home_client(pi)
    request(pi, action="apply", mode="hotspot", ssid="Stage Wi-Fi é", password="stage-pass-1", country="IT")
    result = single(pi, "stage-pass-1")
    assert (result["phase"], result["mode"], result["connected"]) == ("done", "hotspot", True)
    assert result["hotspot"] == {"ssid": "Stage Wi-Fi é", "country": "IT"}
    conf = pi.root / "etc/hostapd/bosun.conf"
    assert stat.S_IMODE(conf.stat().st_mode) == 0o600
    text = conf.read_text()
    assert "\nssid=Stage Wi-Fi é\n" in text and "\nwpa_passphrase=stage-pass-1\n" in text
    assert "\ncountry_code=IT\n" in text and "\nbridge=bosunap\n" in text and "\nwpa=2\n" in text
    for target, source in (("etc/NetworkManager/conf.d/80-bosun-hotspot.conf", "hotspot/80-bosun-hotspot.conf"),
                           ("etc/systemd/system/bosun-hotspot.service", "systemd/bosun-hotspot.service")):
        assert (pi.root / target).read_bytes() == (TOOLS / source).read_bytes().replace(b"\r\n", b"\n")
        assert stat.S_IMODE((pi.root / target).stat().st_mode) == 0o644
    assert (" ".join(["nmcli connection add type bridge ifname bosunap con-name bosun-ap", *helper.BRIDGE_SETTINGS])
            in mutations(pi))
    world = pi.world.get()
    assert world["unit"] == {"enabled": True, "active": "active"} and world["reloads"] == 1
    assert not world["managed"] and not pi.world.connection("netplan-wlan0-bosun")["active"]
    steps = mutations(pi)
    assert steps.index("nmcli radio wifi on") < steps.index("systemctl enable bosun-hotspot.service") \
        < steps.index("systemctl restart bosun-hotspot.service")


def test_hotspot_settings_rewrite_only_their_lines(pi):
    manual_hotspot(pi)
    conf = pi.root / "etc/hostapd/bosun.conf"
    conf.write_text("# mine\n" + hostapd_conf() + "ssid2=\"Other\"\nwpa_psk=" + "a" * 64 + "\nchannel=11\n")
    request(pi, action="apply", mode="hotspot", ssid="Renamed", password="new-pass-12", country="FR")
    assert single(pi, "new-pass-12")["phase"] == "done"
    text = conf.read_text()
    assert text.startswith("# mine\n")
    for line in ("ssid=Renamed", "wpa_passphrase=new-pass-12", "country_code=FR", "channel=11", "channel=6"):
        assert line in text.splitlines()
    assert [line for line in text.splitlines() if line.startswith("ssid")] == ["ssid=Renamed"]
    assert "wpa_psk" not in text
    # The existing unit and NetworkManager rule are kept as they are.
    assert "systemctl daemon-reload" not in mutations(pi)


def test_hotspot_without_a_password_keeps_the_stored_one(pi):
    manual_hotspot(pi)
    request(pi, action="apply", mode="hotspot", ssid="Renamed", country="DE")
    assert single(pi)["hotspot"] == {"ssid": "Renamed", "country": "DE"}
    assert f"wpa_passphrase={HOTSPOT_PASSWORD}" in (pi.root / "etc/hostapd/bosun.conf").read_text()


def test_a_new_hotspot_needs_a_password(pi):
    request(pi, action="apply", mode="hotspot", ssid="Stage", country="DE")
    result = single(pi)
    assert result["error"] == "Enter a password for the hotspot" and mutations(pi) == []
    assert not (pi.root / "etc/hostapd/bosun.conf").exists()


def test_hotspot_without_hostapd_reports_it_and_changes_nothing(pi):
    home_client(pi)
    (pi.root / "usr/sbin/hostapd").unlink()
    request(pi, action="apply", mode="hotspot", ssid="Stage", password="stage-pass-1", country="DE")
    result = single(pi, "stage-pass-1")
    assert result["phase"] == "error" and "needs hostapd" in result["error"]
    assert result["mode"] == "client" and mutations(pi) == []


def test_a_hotspot_that_does_not_start_restores_the_home_network(pi):
    home_client(pi)
    pi.world.update(hostapd_fails=True)
    request(pi, action="apply", mode="hotspot", ssid="Stage", password="stage-pass-1", country="DE")
    result = single(pi, "stage-pass-1")
    assert result["phase"] == "error" and result["error"].startswith("The hotspot did not start")
    assert "(home Wi-Fi) was restored" in result["error"]
    assert (result["mode"], result["connected"]) == ("client", True)
    # Every file the attempt created is gone again, the bridge too.
    for path in ("etc/hostapd/bosun.conf", "etc/NetworkManager/conf.d/80-bosun-hotspot.conf",
                 "etc/systemd/system/bosun-hotspot.service"):
        assert not (pi.root / path).exists(), path
    assert pi.world.connection("bosun-ap") is None
    world = pi.world.get()
    assert world["managed"] and pi.world.connection("netplan-wlan0-bosun")["active"]
    assert world["unit"]["enabled"] is False


def test_a_failed_new_hotspot_password_restores_the_old_hotspot(pi, monkeypatch):
    manual_hotspot(pi)
    pi.world.update(control_socket=False)  # a steady "active" stands in for hostapd's state
    original, calls = helper.enter_hotspot, []

    def first_fails(ctx, step):
        calls.append(step)
        original(ctx, step)
        if len(calls) == 1:  # e.g. the phone's chipset refuses the new settings
            raise helper.Failure("simulated failure")

    monkeypatch.setattr(helper, "enter_hotspot", first_fails)
    request(pi, action="apply", mode="hotspot", ssid="Renamed", password="new-pass-12", country="DE")
    result = single(pi, "new-pass-12")
    assert len(calls) == 2 and calls[1] == {"conf": None}
    assert result["phase"] == "error" and "simulated failure" in result["error"]
    assert (result["mode"], result["hotspot"]["ssid"], result["connected"]) == ("hotspot", "Bosun-Hotspot", True)
    assert (pi.root / "etc/hostapd/bosun.conf").read_text() == hostapd_conf()
    assert stat.S_IMODE((pi.root / "etc/hostapd/bosun.conf").stat().st_mode) == 0o600


# -- off and toggle ----------------------------------------------------------

def test_off_then_toggle_returns_to_the_hotspot(pi):
    manual_hotspot(pi)
    request(pi, action="apply", mode="off")
    result = single(pi)
    assert (result["phase"], result["mode"], result["connected"]) == ("done", "off", False)
    world = pi.world.get()
    assert world["unit"] == {"enabled": False, "active": "inactive"} and not world["radio"]
    state = json.loads((pi.root / "etc/bosun/wifi.json").read_text())
    assert (state["mode"], state["previous"]) == ("off", "hotspot")
    request(pi, action="toggle")
    result = single(pi)
    assert (result["phase"], result["mode"], result["connected"]) == ("done", "hotspot", True)
    assert pi.world.get()["radio"]
    request(pi, action="toggle")
    assert single(pi)["mode"] == "off"


def test_toggle_returns_to_the_home_network(pi):
    home_client(pi)
    request(pi, action="toggle")
    result = single(pi)
    assert result["mode"] == "off" and not pi.world.get()["radio"]
    assert not pi.world.connection("netplan-wlan0-bosun")["active"]
    request(pi, action="toggle")
    result = single(pi)
    assert (result["mode"], result["client"], result["connected"]) == ("client", {"ssid": "HomeNet"}, True)
    assert "nmcli --wait 30 connection up uuid uuid-imager" in mutations(pi)


def test_toggle_without_any_setup_says_so(pi):
    request(pi, action="toggle")
    result = single(pi)
    assert result["phase"] == "error" and "not set up yet" in result["error"] and mutations(pi) == []


def test_a_failed_toggle_on_leaves_the_wifi_off(pi):
    home_client(pi)
    request(pi, action="toggle")
    run(pi)
    pi.world.update(networks={})  # the home network is out of range now
    request(pi, action="toggle")
    result = single(pi)
    assert result["phase"] == "error" and "HomeNet was not found" in result["error"]
    assert "(Wi-Fi off) was restored" in result["error"]
    assert result["mode"] == "off" and not pi.world.get()["radio"]


# -- requests ----------------------------------------------------------------

@pytest.mark.parametrize("fields, message", [
    ({"mode": "client", "ssid": "", "password": "password1"}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "x" * 33, "password": "password1"}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "é" * 17, "password": "password1"}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "Home\nwpa=0", "password": "password1"}, "control characters"),
    ({"mode": "client", "ssid": 42, "password": "password1"}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "Home", "password": "short"}, "8 to 63"),
    ({"mode": "client", "ssid": "Home", "password": "x" * 64}, "8 to 63"),
    ({"mode": "client", "ssid": "Home", "password": "pässword1"}, "8 to 63"),
    ({"mode": "hotspot", "ssid": "Stage", "password": "password1", "country": "de"}, "two capital letters"),
    ({"mode": "hotspot", "ssid": "Stage", "password": "password1"}, "two capital letters"),
    ({"mode": "ethernet"}, "Choose the Wi-Fi mode"),
])
def test_root_validates_every_request_again(pi, fields, message):
    manual_hotspot(pi)
    request(pi, action="apply", **fields)
    result = single(pi)
    assert result["phase"] == "error" and message in result["error"] and result["mode"] == "hotspot"
    assert mutations(pi) == []


def test_unknown_action_is_an_error(pi):
    request(pi, action="reboot")
    assert single(pi)["error"] == "Unknown Wi-Fi action"


@pytest.mark.parametrize("content", ["", "not json", '{"job": "../../etc"}', '{"action": "toggle"}', "[]"])
def test_requests_without_a_job_are_ignored_and_removed(pi, content):
    (pi.root / "var/lib/bosun-hub/wifi/request.json").write_text(content)
    assert run(pi) == []
    assert not (pi.ctx.state / "status.json").exists()


@pytest.mark.parametrize("kind", ["symlink", "fifo", "directory", "oversize"])
def test_unsafe_requests_are_refused(pi, kind):
    path = pi.root / "var/lib/bosun-hub/wifi/request.json"
    target = pi.tmp / "elsewhere.json"
    target.write_text(json.dumps({"job": "a" * 32, "action": "apply", "mode": "off"}))
    if kind == "symlink":
        path.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(path)
    elif kind == "directory":
        path.mkdir()
    else:
        path.write_text(json.dumps({"job": "a" * 32, "action": "status", "pad": "x" * 5000}))
    assert helper.run(pi.ctx) == []
    assert os.path.isdir(path) if kind == "directory" else not os.path.lexists(path)
    assert target.exists() and events(pi) == []


def test_a_repeated_request_is_handled_once(pi):
    home_client(pi)
    job = request(pi, action="toggle")
    run(pi)
    (pi.root / "var/lib/bosun-hub/wifi/request.json").write_text(json.dumps({"job": job, "action": "toggle"}))
    before = events(pi)
    assert run(pi) == []
    assert events(pi) == before and pi.world.get()["radio"] is False


def test_an_expired_request_changes_nothing(pi):
    home_client(pi)
    request(pi, action="toggle")
    path = pi.root / "var/lib/bosun-hub/wifi/request.json"
    os.utime(path, (path.stat().st_atime - 600, path.stat().st_mtime - 600))
    result = single(pi)
    assert result["phase"] == "error" and "expired" in result["error"] and result["mode"] == "client"
    assert mutations(pi) == []


def test_catches_up_with_a_request_written_during_the_run(pi, monkeypatch):
    home_client(pi)
    first = request(pi, action="toggle")
    original, written = helper.handle, []

    def handle_then_request(ctx, data, age):
        result = original(ctx, data, age)
        if not written:
            written.append(request(pi, action="toggle"))  # its path event is lost
        return result

    monkeypatch.setattr(helper, "handle", handle_then_request)
    results = run(pi)
    assert [(r["job"], r["mode"]) for r in results] == [(first, "off"), (written[0], "client")]


def test_the_status_says_applying_while_a_change_runs(pi, monkeypatch):
    home_client(pi)
    job = request(pi, action="apply", mode="off")
    seen = []
    original = helper.change

    def watch(ctx, state, mode, settings=None):
        seen.append(json.loads((pi.ctx.state / "status.json").read_text()))
        return original(ctx, state, mode, settings)

    monkeypatch.setattr(helper, "change", watch)
    run(pi)
    assert seen[0]["job"] == job and seen[0]["phase"] == "applying"


def test_networkmanager_not_running_is_reported(pi):
    pi.world.update(nm_down=True)
    request(pi, action="apply", mode="off")
    result = single(pi)
    assert result["phase"] == "error" and "NetworkManager is not running" in result["error"]


def test_a_second_run_leaves_requests_to_the_lock_holder(pi):
    import fcntl
    request(pi, action="status")
    pi.ctx.state.mkdir(parents=True)
    lock = os.open(pi.ctx.state / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert helper.run(pi.ctx) is None
    finally:
        os.close(lock)
    assert (pi.root / "var/lib/bosun-hub/wifi/request.json").exists()


def test_unsafe_state_directory_is_refused(pi):
    pi.ctx.state.mkdir(parents=True)
    pi.ctx.state.chmod(0o777)
    with pytest.raises(ValueError, match="root-owned"):
        helper.run(pi.ctx)


def test_rewrite_keeps_unrelated_lines_and_appends_missing_keys():
    text = "# comment ssid=x\ninterface=wlan0\nssid=Old\nssid=Older\nwpa_passphrase=oldpass1\n"
    assert helper.rewrite_hostapd(text, "New", "DE", None) == (
        "# comment ssid=x\ninterface=wlan0\nssid=New\nwpa_passphrase=oldpass1\ncountry_code=DE\n")
    assert helper.hostapd_values('ssid2="Quoted"\nwpa_psk=' + "0" * 64 + "\ncountry_code=AT\n") == {
        "ssid": "Quoted", "country": "AT", "secret": True}
    assert helper.hostapd_values("ssid2=48692c\nwpa_passphrase=short\n") == {
        "ssid": "Hi,", "country": None, "secret": False}


def test_terse_fields_are_unescaped():
    assert helper.split_terse(r"My\:Net:uuid:802-11-wireless:yes:wlan0") == [
        "My:Net", "uuid", "802-11-wireless", "yes", "wlan0"]
    assert helper.split_terse(r"back\\slash:x") == ["back\\slash", "x"]


def test_command_line_runs_the_requests(pi):
    home_client(pi)
    job = request(pi, action="apply", mode="off")
    result = subprocess.run([sys.executable, "-I", str(SOURCE), "--root", str(pi.root)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Bosun Wi-Fi {job}: done, Wi-Fi off" in result.stdout
    assert json.loads((pi.ctx.state / "status.json").read_text())["mode"] == "off"
