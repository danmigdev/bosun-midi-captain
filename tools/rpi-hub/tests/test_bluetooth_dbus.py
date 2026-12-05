"""
The Bluetooth front-end against a real dbus-daemon and a fake BlueZ.

A private bus stands in for the system bus. FakeBluez owns ``org.bluez``,
records the profile and agent registrations, exports one adapter and, like
bluetoothd after accepting an RFCOMM link, calls the hub's
``Profile1.NewConnection`` with a socket passed as a Unix fd. The hub must
then speak its protocol over that socket.

Linux only; needs ``dbus-daemon`` and ``dbus-fast`` (python3-dbus-fast).

    python -m pytest -q tests/test_bluetooth_dbus.py
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

dbus_fast = pytest.importorskip("dbus_fast")
if sys.platform != "linux" or shutil.which("dbus-daemon") is None:
    pytest.skip("needs Linux with dbus-daemon", allow_module_level=True)

from dbus_fast import Message, MessageType, Variant  # noqa: E402
from dbus_fast.aio import MessageBus  # noqa: E402
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property  # noqa: E402

from bosun_hub.bluetooth import (  # noqa: E402
    AGENT_PATH, PROFILE_PATH, SERVICE_UUID, BluetoothFrontEnd,
)
from bosun_hub.server import run  # noqa: E402
from tests.fake_pedal import FakePedal  # noqa: E402

DEVICE = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"


@pytest.fixture
def bus_address():
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address=1"],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        address = daemon.stdout.readline().strip()
        assert address.startswith("unix:"), address
        yield address
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)


class Adapter(ServiceInterface):
    def __init__(self, powered: bool) -> None:
        super().__init__("org.bluez.Adapter1")
        self.values = {
            "Powered": powered, "Pairable": False, "Discoverable": False,
            "PairableTimeout": 0, "DiscoverableTimeout": 180,
            "PowerState": "on" if powered else "off",
        }
        self.writes: list[tuple[str, object]] = []

    def _set(self, name, value):
        self.values[name] = value
        self.writes.append((name, value))

    @dbus_property(access=PropertyAccess.READ)
    def Address(self) -> "s":  # noqa: N802,F821
        return "B8:27:EB:00:00:01"

    @dbus_property(access=PropertyAccess.READ)
    def Alias(self) -> "s":  # noqa: N802,F821
        return "bosun"

    @dbus_property(access=PropertyAccess.READ)
    def PowerState(self) -> "s":  # noqa: N802,F821
        return self.values["PowerState"]

    @dbus_property()
    def Powered(self) -> "b":  # noqa: N802,F821
        return self.values["Powered"]

    @Powered.setter
    def Powered(self, value: "b"):  # noqa: N802,F821
        self._set("Powered", value)

    @dbus_property()
    def Pairable(self) -> "b":  # noqa: N802,F821
        return self.values["Pairable"]

    @Pairable.setter
    def Pairable(self, value: "b"):  # noqa: N802,F821
        self._set("Pairable", value)

    @dbus_property()
    def Discoverable(self) -> "b":  # noqa: N802,F821
        return self.values["Discoverable"]

    @Discoverable.setter
    def Discoverable(self, value: "b"):  # noqa: N802,F821
        self._set("Discoverable", value)

    @dbus_property()
    def PairableTimeout(self) -> "u":  # noqa: N802,F821
        return self.values["PairableTimeout"]

    @PairableTimeout.setter
    def PairableTimeout(self, value: "u"):  # noqa: N802,F821
        self._set("PairableTimeout", value)

    @dbus_property()
    def DiscoverableTimeout(self) -> "u":  # noqa: N802,F821
        return self.values["DiscoverableTimeout"]

    @DiscoverableTimeout.setter
    def DiscoverableTimeout(self, value: "u"):  # noqa: N802,F821
        self._set("DiscoverableTimeout", value)


class FakeBluez:
    """bluetoothd's D-Bus surface, as far as the hub uses it."""

    def __init__(self, address: str, *, powered: bool = False) -> None:
        self.address = address
        self.adapter = Adapter(powered)
        self.calls: list[tuple[str, str, list]] = []
        self.registered = asyncio.Event()
        self.bus: MessageBus | None = None

    async def start(self, *, with_adapter: bool = True) -> "FakeBluez":
        self.registered = asyncio.Event()
        self.bus = await MessageBus(bus_address=self.address, negotiate_unix_fd=True).connect()
        self.bus.add_message_handler(self._handle)
        if with_adapter:
            self.bus.export("/org/bluez/hci0", self.adapter)
        await self.bus.request_name("org.bluez")
        return self

    def add_adapter(self) -> None:
        self.bus.export("/org/bluez/hci0", self.adapter)

    def stop(self) -> None:
        self.bus.disconnect()

    def _handle(self, msg: Message):
        if msg.message_type != MessageType.METHOD_CALL or msg.path != "/org/bluez":
            return None
        if msg.interface not in ("org.bluez.ProfileManager1", "org.bluez.AgentManager1"):
            return None
        self.calls.append((msg.member, msg.sender, list(msg.body)))
        if msg.member == "RequestDefaultAgent":
            self.registered.set()
        return Message.new_method_return(msg)

    def call_of(self, member: str):
        return next(call for call in reversed(self.calls) if call[0] == member)

    async def hub_call(self, path, interface, member, signature="", body=(), unix_fds=()):
        hub = self.call_of("RegisterProfile")[1]
        return await self.bus.call(Message(
            destination=hub, path=path, interface=interface, member=member,
            signature=signature, body=list(body), unix_fds=list(unix_fds),
        ))

    async def connect_client(self) -> socket.socket:
        """Hand the hub one end of a fresh link, as after an RFCOMM accept."""
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            reply = await self.hub_call(
                PROFILE_PATH, "org.bluez.Profile1", "NewConnection", "oha{sv}",
                [DEVICE, 0, {}], [theirs.fileno()],
            )
        finally:
            theirs.close()  # the hub received its own duplicate
        assert reply.message_type == MessageType.METHOD_RETURN, reply.body
        ours.setblocking(False)
        return ours


async def _request(sock: socket.socket, msg: dict) -> dict:
    loop = asyncio.get_running_loop()
    await loop.sock_sendall(sock, (json.dumps(msg) + "\n").encode())
    buf = b""
    while True:
        chunk = await asyncio.wait_for(loop.sock_recv(sock, 4096), timeout=5)
        assert chunk, "hub closed the Bluetooth link"
        buf += chunk
        for raw in buf.split(b"\n")[:-1]:
            reply = json.loads(raw)
            if reply.get("id") == msg["id"]:
                return reply


async def _eventually(predicate, timeout=5.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        assert loop.time() < deadline, "condition not reached"
        await asyncio.sleep(0.02)


def test_hub_registers_with_bluez_and_serves_a_bluetooth_client(bus_address, monkeypatch):
    async def body():
        async def no_discovery(host, tcp_port):
            return None

        monkeypatch.setattr("bosun_hub.server.serve_discovery", no_discovery)
        bluez = await FakeBluez(bus_address).start()
        pedal = FakePedal()
        server = asyncio.create_task(run(
            f"tcp://127.0.0.1:{pedal.port}", host="127.0.0.1",
            tcp_port=0, ws_port=0, http_port=0,
            bluetooth=True, bluetooth_pairing_window=120,
            bluetooth_bus_address=bus_address,
        ))
        link = None
        try:
            await asyncio.wait_for(bluez.registered.wait(), timeout=5)
            _, _, (path, uuid, options) = bluez.call_of("RegisterProfile")
            assert (path, uuid) == (PROFILE_PATH, SERVICE_UUID)
            assert options["Role"].value == "server"
            # An RFCOMM server on a channel BlueZ picks; without it Android
            # finds the service but no channel to connect to.
            assert options["Channel"].signature == "q" and options["Channel"].value == 0
            assert options["RequireAuthentication"].value is True
            assert options["RequireAuthorization"].value is False
            assert bluez.call_of("RegisterAgent")[2] == [AGENT_PATH, "NoInputNoOutput"]
            assert bluez.call_of("RequestDefaultAgent")[2] == [AGENT_PATH]

            # The adapter was off: powered, then discoverable and pairable
            # for the window, with BlueZ's own timeouts closing it.
            await _eventually(lambda: bluez.adapter.values["Discoverable"])
            assert bluez.adapter.values["Powered"] is True
            assert bluez.adapter.values["Pairable"] is True
            assert 0 < bluez.adapter.values["PairableTimeout"] <= 120
            assert 0 < bluez.adapter.values["DiscoverableTimeout"] <= 120

            link = await bluez.connect_client()
            for attempt in range(100):
                reply = await _request(link, {"type": "PING", "id": f"bt-{attempt}"})
                if reply["type"] == "ACK":
                    break
                assert reply.get("error") == "link_down", reply
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("the hub never reached the pedal")
            info = await _request(link, {"type": "GET_DEVICE_INFO", "id": "bt-info"})
            assert info["type"] == "DEVICE_INFO", info

            # Inside the window the agent accepts a Just Works confirmation;
            # it never authorizes other services or PIN pairing.
            ok = await bluez.hub_call(AGENT_PATH, "org.bluez.Agent1",
                                      "RequestAuthorization", "o", [DEVICE])
            assert ok.message_type == MessageType.METHOD_RETURN
            for member, signature, args in (
                ("AuthorizeService", "os", [DEVICE, "0000110a-0000-1000-8000-00805f9b34fb"]),
                ("RequestPinCode", "o", [DEVICE]),
                ("RequestPasskey", "o", [DEVICE]),
            ):
                reply = await bluez.hub_call(AGENT_PATH, "org.bluez.Agent1", member, signature, args)
                assert reply.message_type == MessageType.ERROR, member
                assert reply.error_name == "org.bluez.Error.Rejected", member

            # BlueZ dropping the device closes its session.
            await bluez.hub_call(PROFILE_PATH, "org.bluez.Profile1",
                                 "RequestDisconnection", "o", [DEVICE])
            loop = asyncio.get_running_loop()
            while await asyncio.wait_for(loop.sock_recv(link, 4096), timeout=5):
                pass
        finally:
            if link is not None:
                link.close()
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)
            pedal.close()

        # Stopping the hub does not leave the Pi discoverable.
        assert bluez.adapter.values["Discoverable"] is False
        assert bluez.adapter.values["Pairable"] is False
        bluez.stop()

    asyncio.run(body())


def test_reregisters_after_bluez_restarts_without_reopening_pairing(bus_address):
    async def body():
        served = asyncio.Queue()

        async def handle(reader, writer, peer):
            served.put_nowait(peer)
            writer.close()

        bluez = await FakeBluez(bus_address, powered=True).start(with_adapter=False)
        front = BluetoothFrontEnd(handle, pairing_window=60, bus_address=bus_address,
                                  retry_seconds=0.1)
        task = asyncio.create_task(front.run())
        try:
            # No adapter yet (a Pi 3's UART adapter appears late): retried.
            await asyncio.sleep(0.3)
            assert not front.ready.is_set()
            bluez.add_adapter()
            await asyncio.wait_for(front.ready.wait(), timeout=5)
            assert ("Discoverable", True) in bluez.adapter.writes
            assert ("Powered", True) not in bluez.adapter.writes  # already on

            bluez.stop()  # bluetoothd restarts
            await _eventually(lambda: not front.ready.is_set())
            writes = len(bluez.adapter.writes)
            bluez.calls.clear()
            await bluez.start()
            await asyncio.wait_for(front.ready.wait(), timeout=5)
            await asyncio.wait_for(bluez.registered.wait(), timeout=5)
            assert bluez.call_of("RegisterProfile")[2][1] == SERVICE_UUID
            assert len(bluez.adapter.writes) == writes  # pairing not reopened

            link = await bluez.connect_client()
            assert await asyncio.wait_for(served.get(), timeout=5) == "AA:BB:CC:DD:EE:FF"
            link.close()

            # After the window, the agent refuses to pair.
            front.window.close()
            reply = await bluez.hub_call(AGENT_PATH, "org.bluez.Agent1",
                                         "RequestAuthorization", "o", [DEVICE])
            assert reply.error_name == "org.bluez.Error.Rejected"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            bluez.stop()

    asyncio.run(body())


def test_a_blocked_adapter_is_reported_then_used_once_unblocked(bus_address, caplog):
    # A Raspberry Pi OS image: the adapter is soft-blocked by rfkill.
    async def body():
        bluez = await FakeBluez(bus_address).start()
        bluez.adapter.values["PowerState"] = "off-blocked"
        front = BluetoothFrontEnd(None, pairing_window=60, bus_address=bus_address,
                                  retry_seconds=0.05)
        task = asyncio.create_task(front.run())
        try:
            await asyncio.sleep(0.4)
            assert not front.ready.is_set()
            # Not even attempted: bluetoothd would log every failed power-on.
            assert bluez.adapter.writes == []
            bluez.adapter.values["PowerState"] = "off"  # rfkill unblock
            await asyncio.wait_for(front.ready.wait(), timeout=5)
            assert ("Powered", True) in bluez.adapter.writes
            assert bluez.adapter.values["Discoverable"] is True
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            bluez.stop()

    caplog.set_level("WARNING", logger="bosun_hub.bluetooth")
    asyncio.run(body())
    warnings = [r.getMessage() for r in caplog.records if "unavailable" in r.getMessage()]
    assert len(warnings) == 1, warnings
    assert "blocked by rfkill" in warnings[0] and "sudo rfkill unblock bluetooth" in warnings[0]


def test_a_refused_bus_is_retried_quietly(bus_address, caplog):
    async def body():
        # Nobody owns org.bluez: BlueZ is not running (or not installed).
        front = BluetoothFrontEnd(None, bus_address=bus_address, retry_seconds=0.05)
        task = asyncio.create_task(front.run())
        await asyncio.sleep(0.4)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert not front.ready.is_set()

    caplog.set_level("WARNING", logger="bosun_hub.bluetooth")
    asyncio.run(body())
    warnings = [r for r in caplog.records if "unavailable" in r.getMessage()]
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    assert "not running" in warnings[0].getMessage()


async def _lines(sock: socket.socket, seconds: float) -> list[dict]:
    """Every line the hub sends within ``seconds``."""
    loop = asyncio.get_running_loop()
    deadline, buf = loop.time() + seconds, b""
    while (left := deadline - loop.time()) > 0:
        try:
            chunk = await asyncio.wait_for(loop.sock_recv(sock, 4096), timeout=left)
        except asyncio.TimeoutError:
            break
        assert chunk, "hub closed the Bluetooth link"
        buf += chunk
    return [json.loads(raw) for raw in buf.split(b"\n") if raw.strip()]


def test_pairing_can_be_reopened_again_and_again(bus_address):
    async def body():
        bluez = await FakeBluez(bus_address, powered=True).start()
        front = BluetoothFrontEnd(None, pairing_window=120, bus_address=bus_address,
                                  retry_seconds=0.1)
        task = asyncio.create_task(front.run())
        try:
            await asyncio.wait_for(front.ready.wait(), timeout=5)
            # The window ran out: BlueZ hid the adapter, the agent refuses.
            front.window.close()
            bluez.adapter.values.update(Discoverable=False, Pairable=False)
            bluez.adapter.writes.clear()
            for _ in range(2):
                assert await front.reopen_pairing() == 120
                assert front.window.is_open()
                assert bluez.adapter.values["Discoverable"] is True
                assert bluez.adapter.values["Pairable"] is True
                assert 0 < bluez.adapter.values["PairableTimeout"] <= 120
                assert 0 < bluez.adapter.values["DiscoverableTimeout"] <= 120
            assert [name for name, _ in bluez.adapter.writes] == [
                "PairableTimeout", "DiscoverableTimeout", "Pairable", "Discoverable"] * 2
            ok = await bluez.hub_call(AGENT_PATH, "org.bluez.Agent1",
                                      "RequestAuthorization", "o", [DEVICE])
            assert ok.message_type == MessageType.METHOD_RETURN
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            bluez.stop()

    asyncio.run(body())


def test_the_captains_pairing_shortcut_reopens_pairing(bus_address, monkeypatch):
    """The Captain's footswitch shortcut, end to end: event in, adapter
    discoverable again, a notice back to the Captain."""
    async def body():
        async def no_discovery(host, tcp_port):
            return None

        monkeypatch.setattr("bosun_hub.server.serve_discovery", no_discovery)
        bluez = await FakeBluez(bus_address, powered=True).start()
        pedal = FakePedal()
        server = asyncio.create_task(run(
            f"tcp://127.0.0.1:{pedal.port}", host="127.0.0.1",
            tcp_port=0, ws_port=0, http_port=0,
            bluetooth=True, bluetooth_pairing_window=120,
            bluetooth_bus_address=bus_address,
        ))
        link = None
        try:
            await asyncio.wait_for(bluez.registered.wait(), timeout=5)
            await _eventually(lambda: bluez.adapter.values["Discoverable"])
            bluez.adapter.values.update(Discoverable=False, Pairable=False)
            link = await bluez.connect_client()
            for attempt in range(100):
                reply = await _request(link, {"type": "PING", "id": f"bt-{attempt}"})
                if reply["type"] == "ACK":
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("the hub never reached the pedal")

            pedal.push({"type": "EVENT", "id": None, "event": "shortcut",
                        "shortcut": "bluetooth_pairing"})
            await _eventually(lambda: any("SHOW_NOTICE" in line for line in pedal.received))
            notice = json.loads(next(line for line in pedal.received if "SHOW_NOTICE" in line))
            assert notice["text"] == "Pairing open 2 min" and notice["seconds"] == 4
            assert notice["id"].startswith("__hub_")
            assert bluez.adapter.values["Discoverable"] is True
            assert bluez.adapter.values["Pairable"] is True
            # The app sees the event, never the Captain's ACK to the hub's notice.
            seen = await _lines(link, 0.5)
            assert any(line.get("event") == "shortcut" for line in seen)
            assert not any(str(line.get("id", "")).startswith("__hub_") for line in seen)
        finally:
            if link is not None:
                link.close()
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)
            pedal.close()
            bluez.stop()

    asyncio.run(body())
