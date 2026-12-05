"""HUB_WIFI and the Captain's footswitch shortcuts in the hub.

FakeRoot stands in for root's bosun-wifi helper: it takes the hub's request
file and writes the status file, as the real helper does (covered in
test_wifi_helper.py). The last test runs the real helper against fake system
tools. The Captain is a captured ``link.send``.

    python -m pytest -q tests/test_wifi_hub.py
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
import stat
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bosun_hub import wifi as wifi_module  # noqa: E402
from bosun_hub.bluetooth import PairingWindow  # noqa: E402
from bosun_hub.hub import Hub, pairing_notice  # noqa: E402
from bosun_hub.link import UpstreamLink  # noqa: E402
from bosun_hub.wifi import WifiService  # noqa: E402

PASSWORD = "secret-pass-1"
STATUS_KEYS = {"type", "id", "supported", "mode", "hotspot", "client", "connected", "busy", "error"}


class FakeRoot:
    """Root's helper as the hub sees it: takes request.json, writes status.json."""

    def __init__(self, request_dir: Path, status_path: Path) -> None:
        self.request_dir, self.status_path = request_dir, status_path
        self.requests: list[dict] = []
        self.modes: list[int] = []
        self.mode, self.previous = "hotspot", None
        self.hotspot = {"ssid": "Bosun-Hotspot", "country": "DE"}
        self.client = {"ssid": None}
        self.fail = None
        self.ignore = False
        self.hold: asyncio.Event | None = None

    async def run(self) -> None:
        path = self.request_dir / "request.json"
        while True:
            await asyncio.sleep(0.005)
            if self.ignore or not path.exists():
                continue
            self.modes.append(stat.S_IMODE(path.stat().st_mode))
            request = json.loads(path.read_text())
            path.unlink()
            self.requests.append(request)
            self.write(request["job"], "applying")
            if self.hold is not None:
                await self.hold.wait()
            error = self.apply(request)
            self.write(request["job"], "error" if error else "done", error)

    def apply(self, request: dict):
        if self.fail:
            return self.fail
        if request["action"] == "toggle":
            if self.mode != "off":
                self.previous, self.mode = self.mode, "off"
            else:
                self.mode = self.previous or "hotspot"
        elif request["action"] == "apply":
            self.mode = request["mode"]
            if self.mode == "hotspot":
                self.hotspot = {"ssid": request["ssid"], "country": request["country"]}
            elif self.mode == "client":
                self.client = {"ssid": request["ssid"]}
        return None

    def write(self, job, phase, error=None) -> None:
        self.status_path.write_text(json.dumps({
            "job": job, "phase": phase, "mode": self.mode, "hotspot": self.hotspot,
            "client": self.client, "connected": self.mode != "off", "error": error, "time": 0}))


def make_hub(tmp_path: Path, *, nmcli=True, helper=True, probe=None, **timeouts):
    hub = Hub(None)
    sent: list[dict] = []

    def capture(line: str) -> bool:
        sent.append(json.loads(line))
        return True

    hub.link.send = capture
    hub.link._connected = True
    request_dir = tmp_path / "hub-state/wifi"
    request_dir.mkdir(parents=True)
    status = tmp_path / "bosun-wifi/status.json"
    status.parent.mkdir()
    files = [tmp_path / "root" / name for name in ("bosun-wifi", "bosun-wifi.path", "bosun-wifi.service")]
    if helper:
        for path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("installed\n")

    async def no_probe(mode):
        return None

    settings = {"poll_s": 0.01, "start_timeout_s": 0.5, "retrigger_s": 0.1, "job_timeout_s": 5.0, **timeouts}
    hub.wifi = WifiService(hub, request_dir=request_dir, status=status, helper=files,
                           nmcli=lambda: nmcli, probe=probe or no_probe, **settings)
    root = FakeRoot(request_dir, status)
    return hub, sent, root


async def take(sub, count=1, timeout=5.0) -> list[dict]:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    lines: list[dict] = []
    while len(lines) < count:
        try:
            lines.append(json.loads(sub._queue.get_nowait()))
        except asyncio.QueueEmpty:
            assert loop.time() < deadline, f"only {lines}"
            await asyncio.sleep(0.005)
    return lines


async def until(predicate, timeout=5.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        assert loop.time() < deadline, "condition not reached"
        await asyncio.sleep(0.005)


def send(sub, **msg) -> None:
    sub.send(json.dumps({"type": "HUB_WIFI", **msg}))


def with_root(body):
    """Run ``body(hub, sent, root, sub)`` with FakeRoot serving."""
    def runner(tmp_path, **options):
        async def main():
            hub, sent, root = make_hub(tmp_path, **options)
            task = asyncio.create_task(root.run())
            sub = hub.subscribe()
            try:
                await body(hub, sent, root, sub)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                hub.stop()
        asyncio.run(main())
    return runner


# -- HUB_WIFI ----------------------------------------------------------------

def test_status_reports_roots_view_and_the_live_connection(tmp_path):
    async def probe(mode):
        return mode == "hotspot"

    async def body(hub, sent, root, sub):
        root.write("0" * 32, "done")
        send(sub, id="w1")
        send(sub, id="w2", action="status")
        first, second = await take(sub, 2)
        assert set(first) == STATUS_KEYS
        assert first == {"type": "HUB_WIFI", "id": "w1", "supported": True, "mode": "hotspot",
                         "hotspot": {"ssid": "Bosun-Hotspot", "country": "DE"}, "client": {"ssid": None},
                         "connected": True, "busy": False, "error": None}
        assert second == {**first, "id": "w2"}
        assert root.requests == [] and sent == []

    with_root(body)(tmp_path, probe=probe)


def test_status_copies_only_known_fields_from_root(tmp_path):
    async def body(hub, sent, root, sub):
        hub.wifi.status_path.write_text(json.dumps({
            "job": "x", "phase": "done", "mode": "client", "password": PASSWORD,
            "hotspot": {"ssid": "", "country": 7, "wpa_passphrase": PASSWORD},
            "client": {"ssid": "HomeNet", "psk": PASSWORD}, "connected": "yes", "error": None}))
        send(sub)
        [reply] = await take(sub)
        assert reply == {"type": "HUB_WIFI", "supported": True, "mode": "client",
                         "hotspot": {"ssid": None, "country": None}, "client": {"ssid": "HomeNet"},
                         "connected": False, "busy": False, "error": None}

    with_root(body)(tmp_path)


@pytest.mark.parametrize("missing, reason", [("nmcli", "NetworkManager"), ("helper", "helper is not installed")])
def test_without_nmcli_or_the_helper_wifi_is_unsupported(tmp_path, missing, reason):
    async def body(hub, sent, root, sub):
        send(sub, id="s")
        [reply] = await take(sub)
        assert reply["supported"] is False and reason in reply["error"] and reply["mode"] == "off"
        send(sub, id="a", action="apply", mode="off")
        send(sub, id="t", action="toggle")
        for reply in await take(sub, 2):
            assert reply["type"] == "ERROR" and reply["of"] == "HUB_WIFI" and reason in reply["error"]
        await asyncio.sleep(0.05)
        assert root.requests == [] and not (hub.wifi.request_dir / "request.json").exists()

    with_root(body)(tmp_path, **{missing: False})


def test_a_fresh_install_asks_root_for_the_setup_first(tmp_path):
    async def body(hub, sent, root, sub):
        send(sub, id="s")
        [reply] = await take(sub)
        assert [request["action"] for request in root.requests] == ["status"]
        assert reply["id"] == "s" and reply["mode"] == "hotspot" and reply["error"] is None
        assert "phase" not in reply and reply["busy"] is False

    with_root(body)(tmp_path)


def test_apply_answers_applying_then_the_final_status(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="bosun_hub")
    lines: list[str] = []

    async def body(hub, sent, root, sub):
        other = hub.subscribe()
        send(sub, id="w", action="apply", mode="client", ssid="HomeNet", password=PASSWORD)
        applying, final = await take(sub, 2)
        assert applying == {"type": "HUB_WIFI", "id": "w", "phase": "applying"}
        assert set(final) == STATUS_KEYS
        assert (final["id"], final["mode"], final["client"], final["error"], final["busy"]) == (
            "w", "client", {"ssid": "HomeNet"}, None, False)
        [request] = root.requests
        assert request == {"job": request["job"], "action": "apply", "mode": "client", "ssid": "HomeNet",
                           "password": PASSWORD}
        if os.name != "nt":
            assert root.modes == [0o600]
        assert not list(hub.wifi.request_dir.iterdir())  # nothing with the password stays
        assert other._queue.empty()  # only the requester hears about it
        lines.extend(json.dumps(line) for line in (applying, final))
        assert sent == []

    with_root(body)(tmp_path)
    assert not any(PASSWORD in line for line in lines)
    assert PASSWORD not in caplog.text


@pytest.mark.parametrize("password", [None, ""])
def test_an_omitted_or_empty_password_keeps_the_stored_one(tmp_path, password):
    async def body(hub, sent, root, sub):
        msg = {"action": "apply", "mode": "hotspot", "ssid": "Stage", "country": "IT"}
        if password is not None:
            msg["password"] = password
        send(sub, id="w", **msg)
        _, final = await take(sub, 2)
        assert final["hotspot"] == {"ssid": "Stage", "country": "IT"}
        assert "password" not in root.requests[0]

    with_root(body)(tmp_path)


@pytest.mark.parametrize("msg, message", [
    ({"mode": "client", "ssid": "", "password": PASSWORD}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "x" * 33, "password": PASSWORD}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "ü" * 17, "password": PASSWORD}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "a\tb", "password": PASSWORD}, "control characters"),
    ({"mode": "client", "ssid": "Home\u0085", "password": PASSWORD}, "control characters"),
    ({"mode": "client", "ssid": ["Home"], "password": PASSWORD}, "1 to 32 bytes"),
    ({"mode": "client", "ssid": "Home", "password": "1234567"}, "8 to 63"),
    ({"mode": "client", "ssid": "Home", "password": "x" * 64}, "8 to 63"),
    ({"mode": "client", "ssid": "Home", "password": "pass\nword"}, "8 to 63"),
    ({"mode": "client", "ssid": "Home", "password": 12345678}, "8 to 63"),
    ({"mode": "hotspot", "ssid": "Stage", "password": PASSWORD, "country": "it"}, "two capital letters"),
    ({"mode": "hotspot", "ssid": "Stage", "password": PASSWORD, "country": "ITA"}, "two capital letters"),
    ({"mode": "hotspot", "ssid": "Stage", "password": PASSWORD}, "two capital letters"),
    ({"mode": "bridge"}, "Choose the Wi-Fi mode"),
    ({}, "Choose the Wi-Fi mode"),
])
def test_invalid_apply_is_refused_before_root_sees_it(tmp_path, msg, message):
    async def body(hub, sent, root, sub):
        send(sub, id="bad", action="apply", **msg)
        [reply] = await take(sub)
        assert reply["type"] == "ERROR" and reply["of"] == "HUB_WIFI" and reply["id"] == "bad"
        assert message in reply["error"]
        assert PASSWORD not in json.dumps(reply)
        await asyncio.sleep(0.05)
        assert root.requests == [] and not (hub.wifi.request_dir / "request.json").exists()

    with_root(body)(tmp_path)


def test_unknown_action_is_refused(tmp_path):
    async def body(hub, sent, root, sub):
        send(sub, action="reboot")
        [reply] = await take(sub)
        assert reply == {"type": "ERROR", "of": "HUB_WIFI", "error": "Unknown Wi-Fi action"}

    with_root(body)(tmp_path)


def test_one_change_at_a_time(tmp_path):
    async def body(hub, sent, root, sub):
        root.hold = asyncio.Event()
        send(sub, id="first", action="apply", mode="off")
        [applying] = await take(sub)
        assert applying["phase"] == "applying"
        await until(lambda: root.requests)
        send(sub, id="second", action="apply", mode="client", ssid="HomeNet", password=PASSWORD)
        send(sub, id="third", action="toggle")
        send(sub, id="status")
        second, third, status = await take(sub, 3)
        assert second["type"] == third["type"] == "ERROR" and "already running" in second["error"]
        assert status["busy"] is True and status["error"] is None
        # The footswitch is refused the same way.
        hub._dispatch('{"type":"EVENT","id":null,"event":"shortcut","shortcut":"wifi_toggle"}')
        await take(sub)  # the relayed event
        assert [n["text"] for n in sent] == ["Wi-Fi busy"]
        root.hold.set()
        [final] = await take(sub)
        assert final["id"] == "first" and final["mode"] == "off" and final["busy"] is False
        assert len(root.requests) == 1

    with_root(body)(tmp_path)


def test_a_change_root_still_runs_after_a_hub_restart_keeps_it_busy(tmp_path):
    async def body(hub, sent, root, sub):
        root.write("f" * 32, "applying")
        send(sub, id="s")
        [status] = await take(sub)
        send(sub, id="a", action="apply", mode="off")
        [refused] = await take(sub)
        assert status["busy"] is True and refused["type"] == "ERROR" and "already running" in refused["error"]
        # An "applying" left by a power loss does not block forever.
        old = 1_000_000_000
        os.utime(hub.wifi.status_path, (old, old))
        assert hub.wifi.busy() is False

    with_root(body)(tmp_path)


def test_roots_error_is_the_final_status_error(tmp_path):
    async def body(hub, sent, root, sub):
        root.fail = "Wrong password for HomeNet. The previous setting (hotspot) was restored"
        send(sub, id="w", action="apply", mode="client", ssid="HomeNet", password="wrong-password")
        _, final = await take(sub, 2)
        assert final["error"] == root.fail and final["mode"] == "hotspot" and final["busy"] is False
        # A later status shows the setup, not the last change's error.
        send(sub, id="s")
        [status] = await take(sub)
        assert status["error"] is None and status["mode"] == "hotspot"

    with_root(body)(tmp_path)


def test_a_helper_that_never_starts_is_reported_and_the_request_removed(tmp_path):
    async def body(hub, sent, root, sub):
        root.ignore = True
        writes = []
        original = hub.wifi._write_request
        hub.wifi._write_request = lambda payload: (writes.append(payload), original(payload))
        send(sub, id="w", action="apply", mode="client", ssid="HomeNet", password=PASSWORD)
        _, final = await take(sub, 2)
        assert "did not start" in final["error"] and final["busy"] is False
        # Rewritten while waiting: a path event lost between two runs is repeated.
        assert len(writes) >= 3 and len(set(writes)) == 1
        assert not list(hub.wifi.request_dir.iterdir())

    with_root(body)(tmp_path)


def test_a_helper_that_never_finishes_is_reported(tmp_path):
    async def body(hub, sent, root, sub):
        root.hold = asyncio.Event()
        send(sub, id="w", action="toggle")
        _, final = await take(sub, 2)
        assert "did not finish" in final["error"]

    with_root(body)(tmp_path, job_timeout_s=0.2)


def test_toggle_answers_like_apply(tmp_path):
    async def body(hub, sent, root, sub):
        send(sub, id="t", action="toggle")
        applying, final = await take(sub, 2)
        assert applying["phase"] == "applying" and final["mode"] == "off" and final["error"] is None
        assert [request["action"] for request in root.requests] == ["toggle"]
        assert sent == []  # no Captain notice for a change made in the app

    with_root(body)(tmp_path)


def test_hub_wifi_is_answered_during_maintenance_and_never_forwarded(tmp_path):
    async def body(hub, sent, root, sub):
        hub.updates.maintenance = True
        root.write("0" * 32, "done")
        send(sub, id="s")
        [status] = await take(sub)
        send(sub, id="t", action="toggle")
        applying, final = await take(sub, 2)
        assert status["type"] == "HUB_WIFI" and status["mode"] == "hotspot"
        assert applying["phase"] == "applying" and final["mode"] == "off"
        assert sent == []

    with_root(body)(tmp_path)


def test_a_closed_client_gets_nothing_and_the_change_completes(tmp_path):
    async def body(hub, sent, root, sub):
        root.hold = asyncio.Event()
        send(sub, id="w", action="apply", mode="off")
        await take(sub)
        sub.close()
        root.hold.set()
        await until(lambda: hub.wifi._job is None)
        assert root.mode == "off"

    with_root(body)(tmp_path)


def test_hub_start_removes_a_request_left_by_an_earlier_hub(tmp_path):
    hub, _, _ = make_hub(tmp_path)
    stale = hub.wifi.request_dir / "request.json"
    stale.write_text(json.dumps({"job": "a" * 32, "action": "apply", "password": PASSWORD}))
    hub.wifi.start()
    assert not stale.exists()


def test_a_fresh_install_detects_the_setup_when_the_hub_starts(tmp_path):
    async def body(hub, sent, root, sub):
        root.hold = asyncio.Event()
        hub.wifi.start()
        await until(lambda: root.requests)
        send(sub, id="s")  # joins root's first run instead of guessing
        await asyncio.sleep(0.05)
        assert sub._queue.empty()
        root.hold.set()
        [reply] = await take(sub)
        assert reply["id"] == "s" and reply["mode"] == "hotspot" and reply["busy"] is False
        assert [request["action"] for request in root.requests] == ["status"]
        hub.wifi.start()  # root has reported: nothing to ask
        await asyncio.sleep(0.05)
        assert len(root.requests) == 1

    with_root(body)(tmp_path)


def test_status_without_a_running_loop_answers_from_roots_file(tmp_path):
    hub, _, root = make_hub(tmp_path)
    sub = hub.subscribe()
    root.write("0" * 32, "done")
    send(sub, id="s")
    reply = json.loads(sub._queue.get_nowait())
    assert reply["mode"] == "hotspot" and reply["connected"] is True


def test_default_probe_reads_the_unit_and_device_state(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("POSIX shell scripts stand in for systemctl and nmcli")
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / "systemctl").write_text("#!/bin/sh\necho active\n")
    (binary / "nmcli").write_text("#!/bin/sh\necho 'eth0:connected'\necho 'wlan0:disconnected'\n")
    for name in ("systemctl", "nmcli"):
        (binary / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary}{os.pathsep}{os.environ['PATH']}")

    async def body():
        assert await wifi_module.probe_connected("hotspot") is True
        assert await wifi_module.probe_connected("client") is False
        assert await wifi_module.probe_connected("off") is False

    asyncio.run(body())
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    assert asyncio.run(wifi_module.probe_connected("client")) is None


# -- the Captain's shortcuts -------------------------------------------------

SHORTCUT = '{"type":"EVENT","id":null,"event":"shortcut","shortcut":"%s"}'


def test_wifi_shortcut_toggles_and_shows_the_result_on_the_captain(tmp_path):
    async def body(hub, sent, root, sub):
        stage = hub.subscribe(want_status=True)
        hub._dispatch(SHORTCUT % "wifi_toggle")
        # Still relayed to every client as before.
        assert (await take(sub))[0]["shortcut"] == "wifi_toggle"
        assert [line for line in await take(stage, 2) if line["type"] == "EVENT"]
        # Feedback at once, then the result replaces it.
        await until(lambda: len(sent) == 2)
        assert sent == [
            {"type": "SHOW_NOTICE", "id": "__hub_notice_1", "text": "Wi-Fi switching...", "seconds": 10},
            {"type": "SHOW_NOTICE", "id": "__hub_notice_2", "text": "Wi-Fi off", "seconds": 3}]
        hub._dispatch(SHORTCUT % "wifi_toggle")
        await until(lambda: len(sent) == 4)
        assert [n["text"] for n in sent[2:]] == ["Wi-Fi switching...", "Wi-Fi on"]
        assert sent[3]["id"] == "__hub_notice_4"
        root.fail = "Joining HomeNet timed out"
        hub._dispatch(SHORTCUT % "wifi_toggle")
        await until(lambda: len(sent) == 6)
        assert [n["text"] for n in sent[4:]] == ["Wi-Fi switching...", "Wi-Fi error"]
        assert all(1 <= len(n["text"]) <= 20 and n["text"].isascii() for n in sent)
        assert [request["action"] for request in root.requests] == ["toggle"] * 3
        assert sub._queue.qsize() == 2  # the relayed events only; no HUB_WIFI replies

    with_root(body)(tmp_path)


def test_wifi_shortcut_on_a_pi_without_wifi_control_says_error(tmp_path):
    async def body(hub, sent, root, sub):
        hub._dispatch(SHORTCUT % "wifi_toggle")
        await until(lambda: sent)
        assert [notice["text"] for notice in sent] == ["Wi-Fi error"]
        assert root.requests == []

    with_root(body)(tmp_path, nmcli=False)


class FakeFront:
    def __init__(self, ready=True, seconds=300, error=None):
        self.ready = asyncio.Event()
        if ready:
            self.ready.set()
        self.seconds, self.error, self.calls = seconds, error, 0
        self.window = PairingWindow(seconds)  # Stage's pairing badge reads it

    def client_count(self):
        return 0

    async def reopen_pairing(self):
        self.calls += 1
        if self.error:
            raise self.error
        self.window.open()
        return self.seconds


@pytest.mark.parametrize("front, text, seconds", [
    (None, "No Bluetooth", 3),
    ({"ready": False}, "No Bluetooth", 3),
    ({"error": RuntimeError("bus closed")}, "No Bluetooth", 3),
    ({}, "Pairing open 5 min", 4),
    ({"seconds": 120}, "Pairing open 2 min", 4),
    ({"seconds": 90}, "Pairing open 90 s", 4),
    ({"seconds": 0}, "Pairing disabled", 3),
])
def test_pairing_shortcut_reopens_the_window_and_tells_the_captain(tmp_path, front, text, seconds):
    async def body(hub, sent, root, sub):
        hub.bluetooth = FakeFront(**front) if front is not None else None
        hub._dispatch(SHORTCUT % "bluetooth_pairing")
        assert (await take(sub))[0]["shortcut"] == "bluetooth_pairing"
        await until(lambda: sent)
        assert sent == [{"type": "SHOW_NOTICE", "id": "__hub_notice_1", "text": text, "seconds": seconds}]
        if front is not None:
            assert hub.bluetooth.calls == (0 if front.get("ready") is False else 1)
        assert root.requests == []

    with_root(body)(tmp_path)


def test_pairing_shortcut_works_again_and_again(tmp_path):
    async def body(hub, sent, root, sub):
        hub.bluetooth = FakeFront()
        for count in range(1, 4):
            hub._dispatch(SHORTCUT % "bluetooth_pairing")
            await until(lambda: len(sent) == count)
        assert hub.bluetooth.calls == 3
        assert len({notice["id"] for notice in sent}) == 3

    with_root(body)(tmp_path)


def test_an_unknown_shortcut_is_only_relayed(tmp_path):
    async def body(hub, sent, root, sub):
        hub._dispatch(SHORTCUT % "reboot_everything")
        hub._dispatch('{"type":"EVENT","id":null,"event":"shortcut"}')
        assert len(await take(sub, 2)) == 2
        await asyncio.sleep(0.05)
        assert sent == [] and root.requests == []

    with_root(body)(tmp_path)


def test_the_link_swallows_the_captains_replies_to_notices():
    for reply in ('{"type":"ACK","id":"__hub_notice_7"}',
                  '{"type":"ERROR","id":"__hub_notice_8","error":"update_lock","of":"SHOW_NOTICE"}'):
        assert UpstreamLink._is_own_reply(reply)


def test_every_pairing_notice_fits_the_captain():
    assert pairing_notice(300) == "Pairing open 5 min"
    for seconds in range(1, 3601):
        text = pairing_notice(seconds)
        assert 1 <= len(text) <= 20 and text.isascii() and text.isprintable()


# -- the hub and root agree ----------------------------------------------------

def test_hub_and_root_validate_alike():
    if os.name == "nt":
        pytest.skip("the root helper imports fcntl")
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "bosun_wifi_for_hub_test", Path(__file__).resolve().parents[1] / "wifi/bosun_wifi.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    cases = [
        {"mode": "off"}, {"mode": "client", "ssid": "Home", "password": "password1"},
        {"mode": "client", "ssid": "Home"}, {"mode": "client", "ssid": "Home", "password": ""},
        {"mode": "client", "ssid": "x" * 32, "password": "~" * 63}, {"mode": "client", "ssid": "x" * 33},
        {"mode": "client", "ssid": "\ud800"}, {"mode": "client", "ssid": "a\x7fb"},
        {"mode": "client", "ssid": "Home", "password": " " * 8}, {"mode": "client", "ssid": "Home", "password": "é" * 8},
        {"mode": "hotspot", "ssid": "Stage", "country": "DE"}, {"mode": "hotspot", "ssid": "Stage", "country": "D1"},
        {"mode": "hotspot", "ssid": "Stage", "country": "DE\n"}, {"mode": None}, {"mode": "client", "ssid": None},
    ]
    for case in cases:
        try:
            hub_side = wifi_module.parse_apply(case)
        except ValueError:
            hub_side = None
        try:
            root_side = helper.parse_apply({"action": "apply", **case})
        except ValueError:
            root_side = None
        assert (hub_side is None) == (root_side is None), case


def test_hub_and_the_real_helper_switch_the_wifi(tmp_path, monkeypatch):
    """The hub's request through root's real helper, against fake system tools."""
    if os.name == "nt":
        pytest.skip("the root helper needs POSIX directory descriptors")
    from tests import test_wifi_helper as helper_tests

    pi = helper_tests.make_pi(tmp_path, monkeypatch)
    helper_tests.manual_hotspot(pi)

    async def main():
        hub = Hub(None)
        hub.link.send = lambda line: True
        hub.link._connected = True
        helper = [pi.root / "helper"]
        helper[0].write_text("installed\n")
        hub.wifi = WifiService(hub, request_dir=pi.root / "var/lib/bosun-hub/wifi",
                               status=pi.ctx.state / "status.json", helper=helper, nmcli=lambda: True,
                               poll_s=0.02, start_timeout_s=5.0, retrigger_s=1.0, job_timeout_s=60.0)

        async def path_unit():  # bosun-wifi.path
            while True:
                if (pi.root / "var/lib/bosun-hub/wifi/request.json").exists():
                    await asyncio.to_thread(helper_tests.helper.run, pi.ctx)
                await asyncio.sleep(0.02)

        unit = asyncio.create_task(path_unit())
        sub = hub.subscribe()
        try:
            send(sub, id="s")
            [status] = await take(sub, timeout=30)
            assert (status["mode"], status["hotspot"], status["connected"]) == (
                "hotspot", {"ssid": "Bosun-Hotspot", "country": "DE"}, True)
            send(sub, id="c", action="apply", mode="client", ssid="HomeNet",
                 password=helper_tests.HOME_PASSWORD)
            applying, final = await take(sub, 2, timeout=30)
            assert applying["phase"] == "applying"
            assert (final["mode"], final["client"], final["connected"], final["error"]) == (
                "client", {"ssid": "HomeNet"}, True, None)
            send(sub, id="t", action="toggle")
            _, final = await take(sub, 2, timeout=30)
            assert (final["mode"], final["connected"]) == ("off", False)
        finally:
            unit.cancel()
            await asyncio.gather(unit, return_exceptions=True)
            hub.stop()

    asyncio.run(main())
