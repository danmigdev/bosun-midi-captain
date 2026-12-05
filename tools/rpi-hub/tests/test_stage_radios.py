"""The Pi's Bluetooth and Wi-Fi reach Stage's status icons.

HUB status frames carry ``"bluetooth": {"pairing", "clients"}`` while the
Bluetooth service is ready and ``"wifi": {"mode", "ssid"}`` while the Pi's
Wi-Fi is on and up, in up and down frames alike. The hub re-sends a frame only
when what Stage shows changes; ``HUB_INFO`` carries both (or null) for app
clients. FakeRoot (test_wifi_hub.py) stands in for root's Wi-Fi helper.

    python -m pytest -q tests/test_stage_radios.py
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bosun_hub.bluetooth import BluetoothFrontEnd, PairingWindow  # noqa: E402
from bosun_hub.hub import Hub  # noqa: E402
from bosun_hub.wifi import live_wifi  # noqa: E402
from tests.test_wifi_hub import PASSWORD, make_hub, send, take, until  # noqa: E402

UP = {"type": "HUB", "link": "up"}
DOWN = {"type": "HUB", "link": "down"}
DEVICE = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
OTHER = "/org/bluez/hci0/dev_11_22_33_44_55_66"


def _isolated_hub():
    hub = Hub(None)
    sent: list[dict] = []

    def capture(line: str):
        sent.append(json.loads(line))
        return True

    hub.link.send = capture
    hub.link._connected = True
    return hub, sent


def _queued(sub) -> list[dict]:
    lines = []
    while not sub._queue.empty():
        lines.append(json.loads(sub._queue.get_nowait()))
    return lines


def _hub_frames(sub) -> list[dict]:
    return [line for line in _queued(sub) if line.get("type") == "HUB"]


def _ready(front: BluetoothFrontEnd) -> None:
    """What BluetoothFrontEnd._setup ends with, without BlueZ."""
    front.window.open()
    front.ready.set()
    front._changed()


def _socket_pair():
    if hasattr(socket, "AF_UNIX"):
        return socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    return socket.socketpair()


def _hub_info(sub) -> dict:
    sub.send('{"type":"HUB_INFO","id":"i"}')
    [reply] = _queued(sub)
    assert reply["type"] == "HUB_INFO" and reply["id"] == "i"
    return reply


# -- Bluetooth -----------------------------------------------------------------

def test_bluetooth_appears_while_ready_with_its_pairing_window():
    async def body():
        hub, _ = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        raw = hub.subscribe()
        front = BluetoothFrontEnd(None, pairing_window=300)
        try:
            assert _queued(stage) == [UP]
            hub.attach_bluetooth(front)
            assert front.on_change == hub.radios_changed
            assert _queued(stage) == []  # not ready yet: nothing to show

            _ready(front)
            assert _queued(stage) == [{**UP, "bluetooth": {"pairing": 300, "clients": 0}}]
            assert hub._pairing_timer is not None
            # Nothing changed: no frame, however often it is asked.
            hub.radios_changed()
            front._changed()
            assert _queued(stage) == []

            # Other frames carry the current countdown.
            hub._dispatch('{"type":"SCREENSAVER","id":null,"active":true,"effect":"drift"}')
            [frame] = _hub_frames(stage)
            assert frame["screensaver"] == {"effect": "drift"}
            assert 299 <= frame["bluetooth"]["pairing"] <= 300 and frame["bluetooth"]["clients"] == 0
            # It describes the Pi, so a lost Captain keeps it.
            hub.link._connected = False
            hub._link_state(False)
            [frame] = _hub_frames(stage)
            assert frame["link"] == "down" and "screensaver" not in frame and "bluetooth" in frame

            # BlueZ went away: the icon goes too, and so does the pairing timer.
            front.ready.clear()
            front._changed()
            assert _queued(stage) == [DOWN]
            assert hub._pairing_timer is None
            # Raw clients get the Captain's lines, never HUB frames.
            assert [line["type"] for line in _queued(raw)] == ["SCREENSAVER"]
        finally:
            hub.stop()

    asyncio.run(body())


def test_a_hub_without_bluetooth_or_with_pairing_disabled():
    async def body():
        hub, _ = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        try:
            _queued(stage)
            hub.radios_changed()
            assert _queued(stage) == []
            front = BluetoothFrontEnd(None, pairing_window=0)
            hub.attach_bluetooth(front)
            _ready(front)
            assert _queued(stage) == [{**UP, "bluetooth": {"pairing": 0, "clients": 0}}]
            assert hub._pairing_timer is None
        finally:
            hub.stop()

    asyncio.run(body())


def test_the_pairing_badge_ends_with_the_window_once():
    async def body():
        hub, _ = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        front = BluetoothFrontEnd(None, pairing_window=1)
        try:
            _queued(stage)
            hub.attach_bluetooth(front)
            _ready(front)
            assert _queued(stage) == [{**UP, "bluetooth": {"pairing": 1, "clients": 0}}]
            await asyncio.sleep(1.4)
            assert not front.window.is_open()
            assert _queued(stage) == [{**UP, "bluetooth": {"pairing": 0, "clients": 0}}]
            assert hub._pairing_timer is None
            await asyncio.sleep(0.2)
            assert _queued(stage) == []
        finally:
            hub.stop()

    asyncio.run(body())


def test_reopening_pairing_is_a_change_even_while_it_is_open():
    async def body():
        hub, _ = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        clock = [1000.0]
        front = BluetoothFrontEnd(None, pairing_window=300)
        front.window = PairingWindow(300, lambda: clock[0])
        try:
            _queued(stage)
            hub.attach_bluetooth(front)
            _ready(front)
            assert _hub_frames(stage) == [{**UP, "bluetooth": {"pairing": 300, "clients": 0}}]
            clock[0] += 200
            hub.radios_changed()
            assert _queued(stage) == []  # the countdown alone is not a change
            front.window.open()
            hub.radios_changed()
            assert _queued(stage) == [{**UP, "bluetooth": {"pairing": 300, "clients": 0}}]
        finally:
            hub.stop()

    asyncio.run(body())


class ShortcutFront:
    """A ready front-end whose reopen_pairing works like the real one."""

    def __init__(self, error: Exception | None = None) -> None:
        self.ready = asyncio.Event()
        self.ready.set()
        self.window = PairingWindow(300)
        self.on_change = None
        self.error = error

    def client_count(self) -> int:
        return 0

    async def reopen_pairing(self) -> int:
        self.window.open()
        await asyncio.sleep(0)
        if self.error is not None:
            self.window.close()
            raise self.error
        return self.window.seconds


SHORTCUT = '{"type":"EVENT","id":null,"event":"shortcut","shortcut":"bluetooth_pairing"}'


def test_the_pairing_shortcut_shows_the_window_on_stage():
    async def body():
        hub, sent = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        front = ShortcutFront()
        try:
            _queued(stage)
            hub.attach_bluetooth(front)
            assert _hub_frames(stage) == [{**UP, "bluetooth": {"pairing": 0, "clients": 0}}]
            hub._dispatch(SHORTCUT)
            await until(lambda: sent)
            assert sent[0]["text"] == "Pairing open 5 min"
            assert _hub_frames(stage) == [{**UP, "bluetooth": {"pairing": 300, "clients": 0}}]

            # A reopen that fails closes the window again: Stage follows.
            front.error = RuntimeError("bus closed")
            hub._dispatch(SHORTCUT)
            await until(lambda: len(sent) == 2)
            assert sent[1]["text"] == "No Bluetooth"
            assert _hub_frames(stage) == [{**UP, "bluetooth": {"pairing": 0, "clients": 0}}]
        finally:
            hub.stop()

    asyncio.run(body())


def test_each_bluetooth_app_session_is_counted_as_it_comes_and_goes():
    async def body():
        hub, _ = _isolated_hub()
        stage = hub.subscribe(want_status=True)
        release = {DEVICE: asyncio.Event(), OTHER: asyncio.Event()}
        started: list[str] = []

        async def handle(reader, writer, peer):
            device = DEVICE if peer == "AA:BB:CC:DD:EE:FF" else OTHER
            started.append(device)
            await release[device].wait()
            writer.close()

        front = BluetoothFrontEnd(handle, pairing_window=0)
        sockets = []
        try:
            hub.attach_bluetooth(front)
            _ready(front)
            _queued(stage)
            for device in (DEVICE, OTHER):
                ours, theirs = _socket_pair()
                sockets.append(ours)
                front.accept(device, theirs.detach())
                await until(lambda: device in started)
            assert front.client_count() == 2
            assert _hub_frames(stage) == [
                {**UP, "bluetooth": {"pairing": 0, "clients": 1}},
                {**UP, "bluetooth": {"pairing": 0, "clients": 2}},
            ]
            assert _hub_info(hub.subscribe())["bluetooth"] == {"pairing": 0, "clients": 2}

            release[OTHER].set()
            await until(lambda: front.client_count() == 1)
            release[DEVICE].set()
            await until(lambda: front.client_count() == 0)
            assert _hub_frames(stage) == [
                {**UP, "bluetooth": {"pairing": 0, "clients": 1}},
                {**UP, "bluetooth": {"pairing": 0, "clients": 0}},
            ]
        finally:
            for sock in sockets:
                sock.close()
            await front._shutdown()
            hub.stop()

    asyncio.run(body())


def test_a_failing_status_listener_never_breaks_bluetooth(caplog):
    front = BluetoothFrontEnd(None)
    front.on_change = lambda: 1 / 0
    front._changed()
    assert "status listener failed" in caplog.text


# -- Wi-Fi ---------------------------------------------------------------------

def test_live_wifi_is_the_wifi_that_is_on_and_up():
    def body(mode, connected=True, supported=True):
        return {"supported": supported, "mode": mode, "connected": connected,
                "hotspot": {"ssid": "Bosun-RPi3", "country": "DE"}, "client": {"ssid": "HomeNet"}}

    assert live_wifi(body("hotspot")) == {"mode": "hotspot", "ssid": "Bosun-RPi3"}
    assert live_wifi(body("client")) == {"mode": "client", "ssid": "HomeNet"}
    assert live_wifi({**body("client"), "client": {"ssid": None}}) == {"mode": "client", "ssid": None}
    assert live_wifi(body("client", connected=False)) is None
    assert live_wifi(body("off")) is None
    assert live_wifi(body("hotspot", supported=False)) is None
    assert live_wifi({}) is None


def _wifi_runner(body, **options):
    def runner(tmp_path):
        async def main():
            hub, sent, root = make_hub(tmp_path, **options)
            task = asyncio.create_task(root.run())
            stage = hub.subscribe(want_status=True)
            app = hub.subscribe()
            _queued(stage)
            try:
                await body(hub, root, stage, app)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                hub.stop()
            assert sent == []  # nothing for the Captain
        asyncio.run(main())
    return runner


def test_wifi_follows_status_requests_and_changes(tmp_path):
    up = {"hotspot": True, "client": True}

    async def probe(mode):
        return up.get(mode, False)

    async def body(hub, root, stage, app):
        root.write("0" * 32, "done")
        send(app, id="s")
        await take(app)
        hotspot = {**UP, "wifi": {"mode": "hotspot", "ssid": "Bosun-Hotspot", "clients": 0}}
        assert _queued(stage) == [hotspot]
        send(app, id="again")
        await take(app)
        assert _queued(stage) == []  # no change, no frame

        send(app, id="off", action="toggle")
        await take(app, 2)
        assert _queued(stage) == [UP]
        send(app, id="on", action="toggle")
        await take(app, 2)
        assert _queued(stage) == [hotspot]

        send(app, id="home", action="apply", mode="client", ssid="HomeNet", password=PASSWORD)
        _, final = await take(app, 2)
        assert final["error"] is None
        frames = _queued(stage)
        assert frames == [{**UP, "wifi": {"mode": "client", "ssid": "HomeNet", "clients": 0}}]
        assert PASSWORD not in json.dumps(frames)
        assert _hub_info(app)["wifi"] == {"mode": "client", "ssid": "HomeNet", "clients": 0}

        # The home network drops outside the hub: the next re-check sees it.
        up["client"] = False
        await hub.wifi.recheck()
        assert _queued(stage) == [UP]
        await hub.wifi.recheck()
        assert _queued(stage) == []
        assert _hub_info(app)["wifi"] is None

    _wifi_runner(body, probe=probe)(tmp_path)


def test_wifi_rechecks_by_itself_while_the_hub_runs(tmp_path):
    async def probe(mode):
        return None  # cannot check: root's last value stands in

    async def body(hub, root, stage, app):
        root.write("0" * 32, "done")
        hub.wifi.start()
        await until(lambda: hub.wifi.live is not None)
        assert _queued(stage) == [{**UP, "wifi": {"mode": "hotspot", "ssid": "Bosun-Hotspot", "clients": 0}}]
        # Changed outside the hub (for example by hand): seen within a re-check.
        root.mode = "client"
        root.client = {"ssid": "HomeNet"}
        root.write("1" * 32, "done")
        await until(lambda: hub.wifi.live == {"mode": "client", "ssid": "HomeNet"})
        root.mode = "off"
        root.write("2" * 32, "done")
        await until(lambda: hub.wifi.live is None)
        await asyncio.sleep(0.2)
        assert _queued(stage) == [{**UP, "wifi": {"mode": "client", "ssid": "HomeNet", "clients": 0}}, UP]
        assert root.requests == []  # re-checks only read

    _wifi_runner(body, probe=probe, recheck_s=0.02)(tmp_path)


def test_wifi_rechecks_wait_while_a_change_runs(tmp_path):
    async def body(hub, root, stage, app):
        root.write("0" * 32, "done")
        await hub.wifi.recheck()
        assert _queued(stage) == [{**UP, "wifi": {"mode": "hotspot", "ssid": "Bosun-Hotspot", "clients": 0}}]
        root.hold = asyncio.Event()
        send(app, id="off", action="toggle")
        await until(lambda: root.requests)
        await hub.wifi.recheck()  # root's "applying" is no answer
        assert hub.wifi.live is not None and _queued(stage) == []
        root.hold.set()
        await take(app, 2)
        assert _queued(stage) == [UP]

    _wifi_runner(body)(tmp_path)


@pytest.mark.parametrize("missing", ["nmcli", "helper"])
def test_unsupported_wifi_never_shows(tmp_path, missing):
    async def body(hub, root, stage, app):
        root.write("0" * 32, "done")
        hub.wifi.start()
        await hub.wifi.recheck()
        send(app, id="s")
        await take(app)
        assert hub.wifi._watch is None and hub.wifi.live is None
        assert _queued(stage) == []
        assert _hub_info(app)["wifi"] is None

    _wifi_runner(body, **{missing: False})(tmp_path)


# -- HUB_INFO and both together ----------------------------------------------

def test_hub_info_and_frames_carry_both_radios(tmp_path):
    async def probe(mode):
        return True

    async def body(hub, root, stage, app):
        info = _hub_info(app)
        assert info["bluetooth"] is None and info["wifi"] is None
        front = BluetoothFrontEnd(None, pairing_window=300)
        hub.attach_bluetooth(front)
        _ready(front)
        root.write("0" * 32, "done")
        await hub.wifi.recheck()
        both = {"bluetooth": {"pairing": 300, "clients": 0},
                "wifi": {"mode": "hotspot", "ssid": "Bosun-Hotspot", "clients": 0}}
        assert _queued(stage) == [{**UP, "bluetooth": both["bluetooth"]}, {**UP, **both}]
        info = _hub_info(app)
        assert 299 <= info["bluetooth"]["pairing"] <= 300
        assert info["wifi"] == both["wifi"] and info["version"]
        # Answered by the hub during a Captain update too, never forwarded.
        hub.updates.maintenance = True
        assert _hub_info(app)["wifi"] == both["wifi"]
        # A Stage that connects later learns both from its first frame.
        late = hub.subscribe(want_status=True)
        [first] = _queued(late)
        assert first["wifi"] == both["wifi"] and first["bluetooth"]["clients"] == 0

    _wifi_runner(body, probe=probe)(tmp_path)


def test_sessions_through_the_pis_wifi_mark_the_wifi_icon_in_use(tmp_path, monkeypatch):
    """Like Bluetooth's clients: app (TCP) and browser Stage (WebSocket)
    sessions whose local address is the Pi's Wi-Fi; never other interfaces."""
    from bosun_hub import server

    async def probe(mode):
        return True

    async def body(hub, root, stage, app):
        root.write("0" * 32, "done")
        await hub.wifi.recheck()
        hotspot = {"mode": "hotspot", "ssid": "Bosun-Hotspot"}
        assert _queued(stage) == [{**UP, "wifi": {**hotspot, "clients": 0}}]

        networks = {"bosunap": server.ipaddress.IPv4Interface("127.0.0.1/8")}
        monkeypatch.setattr(server, "interface_networks", lambda: dict(networks))
        tcp = await server._serve_tcp(hub, "127.0.0.1", 0)
        port = tcp.sockets[0].getsockname()[1]
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await until(lambda: hub._wifi_clients == 1)
            assert _queued(stage) == [{**UP, "wifi": {**hotspot, "clients": 1}}]
            assert _hub_info(app)["wifi"] == {**hotspot, "clients": 1}
            writer.close()
            await writer.wait_closed()
            await until(lambda: hub._wifi_clients == 0)
            assert _queued(stage) == [{**UP, "wifi": {**hotspot, "clients": 0}}]

            # Ethernet (or the kiosk on localhost) is not the Wi-Fi.
            networks.clear()
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await asyncio.sleep(0.1)
            assert hub._wifi_clients == 0 and _queued(stage) == []
            writer.close()
            await writer.wait_closed()
        finally:
            tcp.close()
            tcp._bosun_close_clients()
            await tcp.wait_closed()

    _wifi_runner(body, probe=probe)(tmp_path)


def test_wifi_sessions_never_go_below_zero_and_need_wifi_up(tmp_path):
    async def body(hub, root, stage, app):
        hub.wifi_client(False)
        assert hub._wifi_clients == 0
        hub.wifi_client(True)
        # Counted, but nothing to show while the Pi's Wi-Fi is not up.
        assert _queued(stage) == [] and _hub_info(app)["wifi"] is None

    _wifi_runner(body)(tmp_path)


def test_via_wifi_reads_the_local_and_the_peer_address(monkeypatch):
    from bosun_hub import server

    def on(**interfaces):
        nets = {name: server.ipaddress.IPv4Interface(value) for name, value in interfaces.items()}
        monkeypatch.setattr(server, "interface_networks", lambda: nets)

    # The hotspot next to Ethernet, as on the test Pi.
    on(eth0="192.168.1.91/24", bosunap="10.42.0.1/24", lo="127.0.0.1/8")
    assert server.via_wifi(("10.42.0.1", 9876), ("10.42.0.127", 1))
    # A phone on the hotspot that kept the Pi's Ethernet address (seen on hardware).
    assert server.via_wifi(("192.168.1.91", 9876), ("10.42.0.127", 58130))
    assert server.via_wifi(("::ffff:192.168.1.91", 9876, 0, 0), ("::ffff:10.42.0.127", 1, 0, 0))
    assert not server.via_wifi(("192.168.1.91", 9876), ("192.168.1.27", 42704))
    assert not server.via_wifi(("127.0.0.1", 8081), ("127.0.0.1", 39370))  # the HDMI kiosk
    assert not server.via_wifi(None, None)
    assert not server.via_wifi(("B8:27:EB:BC:54:31", 1), ("5C:33:7B:F0:E7:46", 1))  # RFCOMM

    # Home Wi-Fi on the same network as Ethernet: the Pi address decides.
    on(eth0="192.168.1.91/24", wlan0="192.168.1.92/24")
    assert server.via_wifi(("192.168.1.92", 9876), ("192.168.1.27", 1))
    assert not server.via_wifi(("192.168.1.91", 9876), ("192.168.1.27", 1))
    # Home Wi-Fi without Ethernet on that network.
    on(eth0="10.0.0.5/24", wlan0="192.168.1.92/24")
    assert server.via_wifi(("10.0.0.5", 9876), ("192.168.1.27", 1))


def test_interface_networks_lists_ipv4_interfaces():
    from bosun_hub import server

    networks = server.interface_networks()
    if sys.platform.startswith("linux"):
        assert networks.get("lo") == server.ipaddress.IPv4Interface("127.0.0.1/8")
    else:
        assert networks == {}
