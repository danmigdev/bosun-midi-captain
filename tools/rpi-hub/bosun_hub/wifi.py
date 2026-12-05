"""Raspberry Pi Wi-Fi from the app and the Captain's shortcut (``HUB_WIFI``).

The hub (user bosun) never changes the network itself. It checks a request,
writes it for root's ``bosun-wifi.path`` (``/usr/local/libexec/bosun-wifi``,
from tools/rpi-hub/wifi/bosun_wifi.py) and follows root's world-readable
status. A password passes only through the request file (mode 0600, removed
by root as soon as it is read) and is never logged or returned. Nothing here
reaches the Captain, so these requests are answered even during maintenance.

Requests (``id`` optional as everywhere):

  {"type":"HUB_WIFI"} or {"type":"HUB_WIFI","action":"status"}
  {"type":"HUB_WIFI","action":"apply","mode":"hotspot","ssid":..,"password"?:..,"country":..}
  {"type":"HUB_WIFI","action":"apply","mode":"client","ssid":..,"password"?:..}
  {"type":"HUB_WIFI","action":"apply","mode":"off"}
  {"type":"HUB_WIFI","action":"toggle"}

The status is ``{"type":"HUB_WIFI","supported","mode","hotspot":{"ssid",
"country"},"client":{"ssid"},"connected","busy","error"}``. ``apply`` and
``toggle`` answer ``{"type":"HUB_WIFI","phase":"applying"}`` first, then the
final status with that change's error (null on success). A request that
cannot start (invalid, busy, unsupported) gets one ``ERROR`` instead. An
omitted or empty password keeps the stored one. One change runs at a time.

Stage's Wi-Fi icon follows :attr:`WifiService.live`: ``{"mode","ssid"}`` while
the hotspot is active or the home Wi-Fi is connected, else None. It is updated
by every status the hub works out (a change's result, an app's status request)
and re-checked every 30 s, since the Wi-Fi can also change outside the hub;
the hub re-sends Stage's status frame when it changes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import time
from typing import Awaitable, Callable, Optional
import unicodedata

log = logging.getLogger("bosun_hub.wifi")

# The hub's StateDirectory holds the request; root writes status.json.
REQUEST_DIR = Path("/var/lib/bosun-hub/wifi")
REQUEST = "request.json"
STATUS = Path("/var/lib/bosun-wifi/status.json")
# The root helper and its trigger, installed by install.sh.
HELPER = (Path("/usr/local/libexec/bosun-wifi"), Path("/etc/systemd/system/bosun-wifi.path"),
          Path("/etc/systemd/system/bosun-wifi.service"))
MODES = ("hotspot", "client", "off")
HOTSPOT_UNIT = "bosun-hotspot.service"
WLAN = "wlan0"
POLL_S = 0.5
# Root picks a request up within a second; rewriting it re-triggers the path
# unit if its event was lost while an earlier run was finishing.
START_TIMEOUT_S = 30.0
RETRIGGER_S = 5.0
# Root bounds every step; a hotspot that fails and is rolled back takes a few minutes.
JOB_TIMEOUT_S = 600.0
# Root's "applying" from a run that never finished (power loss) is not a job.
STALE_APPLYING_S = 900.0
PROBE_TIMEOUT_S = 5.0
# Stage's Wi-Fi icon: how often the live state is checked again.
RECHECK_S = 30.0

_COUNTRY = re.compile(r"[A-Z]{2}")

Probe = Callable[[str], Awaitable[Optional[bool]]]


class WifiError(ValueError):
    """A request that cannot start; the message reaches the app."""


# -- validation (root checks the same again in bosun_wifi.py) --------------

def check_ssid(value) -> str:
    try:
        size = len(value.encode("utf-8")) if isinstance(value, str) else 0
    except UnicodeEncodeError:
        size = 0
    if not 1 <= size <= 32 or any(unicodedata.category(char) == "Cc" for char in value):
        raise WifiError("The Wi-Fi name must be 1 to 32 bytes without control characters")
    return value


def check_password(value) -> str:
    if (not isinstance(value, str) or not 8 <= len(value) <= 63
            or any(not " " <= char <= "~" for char in value)):
        raise WifiError("The Wi-Fi password must be 8 to 63 printable ASCII characters")
    return value


def check_country(value) -> str:
    if not isinstance(value, str) or not _COUNTRY.fullmatch(value):
        raise WifiError("The country must be two capital letters, for example DE")
    return value


def parse_apply(msg: dict) -> dict:
    """The request for root from an ``apply``; without a password, root keeps the stored one."""
    mode = msg.get("mode")
    if mode not in MODES:
        raise WifiError("Choose the Wi-Fi mode: hotspot, client or off")
    request = {"action": "apply", "mode": mode}
    if mode == "off":
        return request
    request["ssid"] = check_ssid(msg.get("ssid"))
    if mode == "hotspot":
        request["country"] = check_country(msg.get("country"))
    password = msg.get("password")
    if password not in (None, ""):
        request["password"] = check_password(password)
    return request


async def probe_connected(mode: str) -> Optional[bool]:
    """Whether the Wi-Fi of ``mode`` is up right now; None when it cannot be checked.

    Reading the state needs no privileges: the hotspot service is active, or
    wlan0 is connected to a network.
    """
    if mode == "hotspot":
        argv = ("systemctl", "is-active", HOTSPOT_UNIT)
    elif mode == "client":
        argv = ("nmcli", "-t", "-f", "DEVICE,STATE", "device", "status")
    else:
        return False
    try:
        process = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except OSError:
        return None
    try:
        out, _ = await asyncio.wait_for(process.communicate(), PROBE_TIMEOUT_S)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None
    text = out.decode("utf-8", "replace")
    if mode == "hotspot":
        return text.strip() == "active"
    return any(line.startswith(f"{WLAN}:connected") for line in text.splitlines())


def _text(value) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def live_wifi(body: dict) -> Optional[dict]:
    """Stage's view of a HUB_WIFI status: the Wi-Fi that is on and up, or None."""
    mode = body.get("mode")
    if body.get("supported") is not True or mode not in ("hotspot", "client") or body.get("connected") is not True:
        return None
    section = body.get(mode) if isinstance(body.get(mode), dict) else {}
    return {"mode": mode, "ssid": _text(section.get("ssid"))}


class _Job:
    __slots__ = ("id", "action", "request", "waiters", "done")

    def __init__(self, request: dict, waiter=None, done=None) -> None:
        self.id = secrets.token_hex(16)
        self.action = request["action"]
        self.request: Optional[dict] = request
        self.waiters = [waiter] if waiter is not None else []
        self.done = done


class WifiService:
    def __init__(self, hub, *, request_dir=REQUEST_DIR, status=STATUS, helper=HELPER,
                 nmcli: Optional[Callable[[], bool]] = None, probe: Optional[Probe] = None,
                 poll_s: float = POLL_S, start_timeout_s: float = START_TIMEOUT_S,
                 retrigger_s: float = RETRIGGER_S, job_timeout_s: float = JOB_TIMEOUT_S,
                 recheck_s: float = RECHECK_S) -> None:
        self.hub = hub
        self.request_dir = Path(request_dir)
        self.status_path = Path(status)
        self.helper = tuple(Path(path) for path in helper)
        self._nmcli = nmcli or (lambda: shutil.which("nmcli") is not None)
        self._probe = probe or probe_connected
        self._poll_s = poll_s
        self._start_timeout_s = start_timeout_s
        self._retrigger_s = retrigger_s
        self._job_timeout_s = job_timeout_s
        self._recheck_s = recheck_s
        self._job: Optional[_Job] = None
        self._tasks: set[asyncio.Task] = set()
        self._watch: Optional[asyncio.Task] = None
        # Stage's Wi-Fi icon (see live_wifi); never holds a password.
        self.live: Optional[dict] = None

    @property
    def _request_path(self) -> Path:
        return self.request_dir / REQUEST

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        """Drop a request left by an earlier hub (nobody waits for it, and it
        may hold a password); on a fresh install, have root detect the setup."""
        self._remove_request()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if not self.supported():
            return
        if self._read_status() is None and not self.busy():
            self._begin({"action": "status"})
        if self._watch is None or self._watch.done():
            self._watch = self._spawn(self._watch_live())

    def stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()

    async def _watch_live(self) -> None:
        while True:
            try:
                await self.recheck()
            except Exception:  # noqa: BLE001 - the next round tries again
                log.debug("Wi-Fi re-check failed", exc_info=True)
            await asyncio.sleep(self._recheck_s)

    async def recheck(self) -> None:
        """Follow the Wi-Fi as it is now, for Stage. While a change runs, its
        result answers instead."""
        if self.busy():
            return
        status = self._read_status()
        connected = await self._connected(status)
        if self.busy():
            return  # a change started meanwhile
        self._set_live(live_wifi(self._body(status, connected=connected)))

    def _set_live(self, live: Optional[dict]) -> None:
        if live == self.live:
            return
        self.live = live
        log.info("Wi-Fi for Stage: %s", live["mode"] if live else "off or down")
        self.hub.radios_changed()

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # -- state -----------------------------------------------------------

    def supported(self) -> bool:
        return self._nmcli() and self._helper_installed()

    def _helper_installed(self) -> bool:
        return (all(path.is_file() for path in self.helper) and self.request_dir.is_dir()
                and os.access(self.request_dir, os.W_OK))

    def _unsupported_reason(self) -> str:
        if not self._nmcli():
            return "This Pi has no NetworkManager (nmcli), so Bosun cannot change its Wi-Fi"
        return "The Wi-Fi helper is not installed on this Pi; update the Pi software"

    def _read_status(self) -> Optional[dict]:
        try:
            status = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return status if isinstance(status, dict) else None

    def busy(self) -> bool:
        if self._job is not None:
            return True
        status = self._read_status()
        if status is None or status.get("phase") != "applying":
            return False
        try:
            return time.time() - self.status_path.stat().st_mtime < STALE_APPLYING_S
        except OSError:
            return False

    def _body(self, status: Optional[dict], *, error: Optional[str] = None,
              connected: Optional[bool] = None) -> dict:
        """The HUB_WIFI status. Root's file has no password, and only these fields are copied."""
        supported = self.supported()
        body = {"type": "HUB_WIFI", "supported": supported, "mode": "off",
                "hotspot": {"ssid": None, "country": None}, "client": {"ssid": None},
                "connected": False, "busy": self.busy(), "error": None}
        if status is not None:
            if status.get("mode") in MODES:
                body["mode"] = status["mode"]
            hotspot = status.get("hotspot") if isinstance(status.get("hotspot"), dict) else {}
            client = status.get("client") if isinstance(status.get("client"), dict) else {}
            body["hotspot"] = {"ssid": _text(hotspot.get("ssid")), "country": _text(hotspot.get("country"))}
            body["client"] = {"ssid": _text(client.get("ssid"))}
            body["connected"] = status.get("connected") is True
        if connected is not None:
            body["connected"] = connected
        if not supported:
            body["error"] = self._unsupported_reason()
        if error is not None:
            body["error"] = error
        return body

    async def _connected(self, status: Optional[dict]) -> Optional[bool]:
        if status is None or status.get("mode") not in MODES or not self._nmcli():
            return None
        try:
            return await self._probe(status["mode"])
        except Exception:  # noqa: BLE001 - root's last value stands in
            log.debug("Wi-Fi state probe failed", exc_info=True)
            return None

    # -- requests --------------------------------------------------------

    def handle(self, sub, msg: dict) -> bool:
        if msg.get("type") != "HUB_WIFI":
            return False
        has_id, request_id = "id" in msg, msg.get("id")
        action = msg.get("action", "status")
        try:
            if action == "status":
                self._status(sub, has_id, request_id)
                return True
            if action not in ("apply", "toggle"):
                raise WifiError("Unknown Wi-Fi action")
            self._check_free()
            request = parse_apply(msg) if action == "apply" else {"action": "toggle"}
            self.hub._offer_correlated(sub, has_id, request_id, {"type": "HUB_WIFI", "phase": "applying"})
            self._begin(request, waiter=(sub, has_id, request_id))
        except WifiError as error:
            self.hub._offer_correlated(sub, has_id, request_id,
                                       {"type": "ERROR", "of": "HUB_WIFI", "error": str(error)})
        return True

    def toggle_for_shortcut(self, done: Callable[[dict], None]) -> Optional[str]:
        """Toggle for the Captain's shortcut; ``done`` gets the final status.

        Returns ``"busy"`` or ``"unsupported"`` instead when nothing started.
        """
        try:
            self._check_free()
        except WifiError:
            return "busy" if self.supported() and self.busy() else "unsupported"
        self._begin({"action": "toggle"}, done=done)
        return None

    def _check_free(self) -> None:
        if not self.supported():
            raise WifiError(self._unsupported_reason())
        if self.busy():
            raise WifiError("A Wi-Fi change is already running; try again when it has finished")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            raise WifiError("The hub is not running") from None

    def _status(self, sub, has_id: bool, request_id) -> None:
        status = self._read_status()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self.hub._offer_correlated(sub, has_id, request_id, self._body(status))
            return
        job = self._job
        if job is not None and (status is None or job.action == "status"):
            # Root is detecting the setup (a fresh install): its result answers;
            # its interim "applying" status knows no mode yet.
            job.waiters.append((sub, has_id, request_id))
            return
        if status is None and self.supported() and not self.busy():
            # Root has not reported yet: it detects the setup now.
            self._begin({"action": "status"}, waiter=(sub, has_id, request_id))
            return
        self._spawn(self._reply_status(sub, has_id, request_id, status))

    async def _reply_status(self, sub, has_id: bool, request_id, status: Optional[dict]) -> None:
        connected = await self._connected(status)
        body = self._body(status, connected=connected)
        if not body["busy"]:
            self._set_live(live_wifi(body))
        if sub in self.hub._subs:
            self.hub._offer_correlated(sub, has_id, request_id, body)

    # -- jobs ------------------------------------------------------------

    def _begin(self, request: dict, *, waiter=None, done=None) -> None:
        job = _Job(request, waiter, done)
        self._job = job
        self._spawn(self._run(job))

    async def _run(self, job: _Job) -> None:
        error: Optional[str] = None
        try:
            status = await self._exchange(job)
            if status.get("phase") == "error":
                error = _text(status.get("error")) or "The Wi-Fi change failed"
        except WifiError as exc:
            error, status = str(exc), self._read_status()
        except Exception:  # noqa: BLE001 - the waiters still get an answer
            log.exception("Wi-Fi job %s failed", job.id)
            error, status = "The hub could not follow the Wi-Fi change", self._read_status()
        finally:
            job.request = None
            self._remove_request()
            if self._job is job:
                self._job = None
        if error:
            log.warning("Wi-Fi job %s: %s", job.id, error)
        connected = await self._connected(status) if status is not None else None
        body = self._body(status, error=error, connected=connected)
        if self._job is None:
            self._set_live(live_wifi(body))
        for sub, has_id, request_id in job.waiters:
            if sub in self.hub._subs:
                self.hub._offer_correlated(sub, has_id, request_id, body)
        if job.done is not None:
            try:
                job.done(body)
            except Exception:  # noqa: BLE001
                log.exception("Wi-Fi result callback failed")

    async def _exchange(self, job: _Job) -> dict:
        """Hand the request to root and wait for its result."""
        loop = asyncio.get_running_loop()
        payload = json.dumps({"job": job.id, **job.request}, separators=(",", ":")).encode("utf-8")
        self._write_request(payload)
        log.info("Wi-Fi %s%s requested (job %s)", job.request["action"],
                 f" {job.request['mode']}" if "mode" in job.request else "", job.id)
        start = touched = loop.time()
        started = False
        while True:
            await asyncio.sleep(self._poll_s)
            status = self._read_status()
            if status is not None and status.get("job") == job.id:
                if status.get("phase") in ("done", "error"):
                    return status
                started = True
            now = loop.time()
            if not started:
                if now - start >= self._start_timeout_s:
                    raise WifiError("The Pi's Wi-Fi helper did not start; check bosun-wifi.path "
                                    "or rerun the Bosun installer")
                if now - touched >= self._retrigger_s and self._request_path.exists():
                    self._write_request(payload)
                    touched = now
            elif now - start >= self._job_timeout_s:
                raise WifiError("The Pi's Wi-Fi helper did not finish; "
                                "see journalctl -u bosun-wifi.service")

    def _write_request(self, payload: bytes) -> None:
        """Replaced atomically: the rename is the change bosun-wifi.path reacts to."""
        temporary = self.request_dir / f".{REQUEST}.tmp"
        try:
            temporary.unlink(missing_ok=True)
            flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0))
            fd = os.open(temporary, flags, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(payload)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, self._request_path)
        except OSError as error:
            self._remove_request()
            raise WifiError(f"Cannot hand the request to the Wi-Fi helper: {error.strerror or error}") from None

    def _remove_request(self) -> None:
        for path in (self._request_path, self.request_dir / f".{REQUEST}.tmp"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
