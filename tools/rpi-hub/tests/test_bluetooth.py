"""
Bluetooth front-end logic that needs no D-Bus: the pairing window, BlueZ
path and error handling, and serving a socket handed over by BlueZ.

The D-Bus side (profile/agent registration, fd passing) is covered against
a real dbus-daemon in test_bluetooth_dbus.py.

    python -m pytest -q tests/test_bluetooth.py
"""

from __future__ import annotations

import asyncio
import builtins
import json
import logging
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bosun_hub import bluetooth  # noqa: E402
from bosun_hub.bluetooth import (  # noqa: E402
    BluetoothFrontEnd, PairingWindow, device_address, pick_adapter,
)
from bosun_hub.server import serve_client  # noqa: E402
from bosun_hub.hub import Hub  # noqa: E402
from tests.fake_pedal import FakePedal  # noqa: E402


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Value:
    """Stands in for dbus_fast.Variant: GetManagedObjects wraps every value."""

    def __init__(self, value) -> None:
        self.value = value


def test_pairing_window_opens_once_for_its_duration_and_zero_never_opens():
    clock = Clock()
    window = PairingWindow(300, clock)
    assert not window.is_open() and window.remaining() == 0
    window.open()
    assert window.is_open() and window.remaining() == 300
    clock.now += 299.5
    assert window.is_open() and window.remaining() == 1
    clock.now += 0.5
    assert not window.is_open() and window.remaining() == 0

    window.open()
    window.close()
    assert not window.is_open()

    never = PairingWindow(0, clock)
    never.open()
    assert not never.is_open()
    assert PairingWindow(-5, clock).seconds == 0


def test_device_address_from_bluez_object_path():
    assert device_address("/org/bluez/hci0/dev_aa_BB_0c_DD_ee_FF") == "AA:BB:0C:DD:EE:FF"
    assert device_address("/org/bluez/hci0") == "/org/bluez/hci0"
    assert device_address("") == "?"


def test_pick_adapter_prefers_hci0_and_unwraps_properties():
    adapter = {"org.bluez.Adapter1": {"Powered": Value(True), "Alias": Value("bosun")}}
    objects = {
        "/org/bluez": {"org.bluez.AgentManager1": {}},
        "/org/bluez/hci1": adapter,
        "/org/bluez/hci0": adapter,
        "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF": {"org.bluez.Device1": {}},
    }
    assert pick_adapter(objects) == ("/org/bluez/hci0", {"Powered": True, "Alias": "bosun"})
    del objects["/org/bluez/hci0"]
    assert pick_adapter(objects)[0] == "/org/bluez/hci1"
    assert pick_adapter({"/org/bluez": {}}) is None


def test_unavailable_reasons_name_the_fix():
    reason = bluetooth._unavailable_reason
    assert "not running" in reason("org.freedesktop.DBus.Error.ServiceUnknown", "")
    assert "bluetooth group" in reason("org.freedesktop.DBus.Error.AccessDenied", "x")
    assert "rfkill" in reason("org.bluez.Error.Blocked", "")
    assert "rfkill" in reason("org.bluez.Error.Failed", "Blocked through rfkill")
    assert reason("org.bluez.Error.Failed", "") == "org.bluez.Error.Failed"


def test_agent_accepts_pairing_only_inside_the_window():
    async def body():
        front = BluetoothFrontEnd(None, pairing_window=60)
        clock = Clock()
        front.window = PairingWindow(60, clock)
        with pytest.raises(PermissionError):
            front.authorize_pairing("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF")
        front.window.open()
        front.authorize_pairing("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF")
        clock.now += 60
        with pytest.raises(PermissionError):
            front.authorize_pairing("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF")

    asyncio.run(body())


def test_without_dbus_fast_bluetooth_is_skipped_with_a_warning(monkeypatch, caplog):
    real_import = builtins.__import__

    def no_dbus(name, *args, **kwargs):
        if name == "dbus_fast" or name.startswith("dbus_fast."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_dbus)
    caplog.set_level(logging.WARNING, logger="bosun_hub.bluetooth")
    asyncio.run(asyncio.wait_for(BluetoothFrontEnd(None).run(), timeout=2))
    assert "python3-dbus-fast is not installed" in caplog.text


def _socket_pair():
    if hasattr(socket, "AF_UNIX"):
        return socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    return socket.socketpair()


async def _exchange(sock: socket.socket, line: bytes, want: str) -> dict:
    loop = asyncio.get_running_loop()
    sock.setblocking(False)
    await loop.sock_sendall(sock, line)
    buf = b""
    deadline = loop.time() + 5
    while loop.time() < deadline:
        chunk = await asyncio.wait_for(loop.sock_recv(sock, 4096), timeout=5)
        assert chunk, "hub closed the Bluetooth socket"
        buf += chunk
        for raw in buf.split(b"\n")[:-1]:
            reply = json.loads(raw)
            if reply.get("id") == want:
                return reply
    raise AssertionError(f"no reply {want!r} in {buf!r}")


def test_handed_over_socket_speaks_the_hub_protocol_and_disconnects_on_request():
    async def body():
        pedal = FakePedal()
        hub = Hub(f"tcp://127.0.0.1:{pedal.port}")
        hub.start()
        front = BluetoothFrontEnd(
            lambda reader, writer, peer: serve_client(hub, reader, writer, peer, "bluetooth"))
        device = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        ours, theirs = _socket_pair()
        try:
            for _ in range(100):
                if hub.link.connected:
                    break
                await asyncio.sleep(0.02)
            front.accept(device, theirs.detach())
            # The app's connection handshake id (tcp_serial.rs sync_ping).
            sync = "__app_sync_4242_1765000000000000000"
            reply = await _exchange(ours, ('{"type":"PING","id":"%s"}\n' % sync).encode(), sync)
            assert reply["type"] == "ACK"
            assert device in front._clients

            front.request_disconnection(device)
            loop = asyncio.get_running_loop()
            while await asyncio.wait_for(loop.sock_recv(ours, 4096), timeout=5):
                pass  # until EOF
            for _ in range(100):
                if device not in front._clients:
                    break
                await asyncio.sleep(0.01)
            assert device not in front._clients
        finally:
            ours.close()
            await front._shutdown()
            hub.stop()
            pedal.close()

    asyncio.run(body())


def test_accept_rejects_a_missing_socket():
    async def body():
        front = BluetoothFrontEnd(None)
        with pytest.raises(ValueError):
            front.accept("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF", None)

    asyncio.run(body())


def test_reopening_pairing_needs_bluetooth_ready():
    async def body():
        front = BluetoothFrontEnd(None, pairing_window=300)
        with pytest.raises(bluetooth.BluetoothUnavailable):
            await front.reopen_pairing()
        assert not front.window.is_open()

    asyncio.run(body())
