"""
Bluetooth front-end: the editor's line protocol over RFCOMM.

The Android app reaches the hub over Bluetooth when it shares no network with
the Pi. BlueZ owns the RFCOMM listener: the hub registers a profile with the
Bosun service UUID through ``org.bluez.ProfileManager1``, BlueZ publishes the
SDP record, requires an encrypted link with a bonded phone, and hands every
accepted connection's socket to ``Profile1.NewConnection``. That socket then
runs the same per-client handler as the raw TCP endpoint
(:func:`bosun_hub.server.serve_client`), so the app speaks the same protocol
over either transport.

Pairing: the hub registers a ``NoInputNoOutput`` agent and makes the adapter
discoverable and pairable for a window (``--bluetooth-pairing-window``, five
minutes by default) the first time Bluetooth becomes ready after the hub
starts. BlueZ closes the window by itself through the adapter's
``DiscoverableTimeout``/``PairableTimeout``; the agent refuses every request
after it. A bonded phone reconnects at any time; a new phone pairs after the
next restart, or after the Captain's footswitch shortcut reopened the window
(:meth:`BluetoothFrontEnd.reopen_pairing`).

Bluetooth is optional: without ``dbus-fast`` (``python3-dbus-fast``), BlueZ,
an adapter or the D-Bus permission, the hub logs why and keeps retrying while
the network endpoints serve as usual.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import socket
import time
from typing import Awaitable, Callable, Optional

log = logging.getLogger("bosun_hub.bluetooth")

# Bosun's own RFCOMM service. The app connects to this UUID and uses it to
# mark Bosun hubs among the phone's paired devices; keep in sync with
# BosunBluetoothBridge.kt.
SERVICE_UUID = "6a1d3b52-8f0e-4c57-9b3e-2f6d7c1a9e04"
SERVICE_NAME = "Bosun Hub"
PROFILE_PATH = "/com/bosun/hub/profile"
AGENT_PATH = "/com/bosun/hub/agent"
DEFAULT_PAIRING_WINDOW = 300
RETRY_SECONDS = 15.0

BLUEZ = "org.bluez"
ADAPTER_IFACE = "org.bluez.Adapter1"
REJECTED = "org.bluez.Error.Rejected"
# Raspberry Pi OS images start with the radios blocked by rfkill; setting the
# Wi-Fi country unblocks only Wi-Fi. install.sh unblocks Bluetooth.
BLOCKED = ("the Bluetooth adapter is blocked by rfkill; rerun the Bosun installer "
           "or run: sudo rfkill unblock bluetooth")

ClientHandler = Callable[[asyncio.StreamReader, asyncio.StreamWriter, str], Awaitable[None]]

_DEVICE_PATH = re.compile(r"/dev_([0-9A-Fa-f]{2}(?:_[0-9A-Fa-f]{2}){5})$")


class BluetoothUnavailable(Exception):
    """Bluetooth cannot serve right now; the reason is logged and setup retried."""


class PairingWindow:
    """When new phones may pair: from :meth:`open` for ``seconds``."""

    def __init__(self, seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.seconds = max(0, int(seconds))
        self._clock = clock
        self._deadline: Optional[float] = None

    def open(self) -> None:
        if self.seconds > 0:
            self._deadline = self._clock() + self.seconds

    def close(self) -> None:
        self._deadline = None

    @property
    def deadline(self) -> Optional[float]:
        """When the last :meth:`open` ends, on this window's clock; None after :meth:`close`."""
        return self._deadline

    def is_open(self) -> bool:
        return self._deadline is not None and self._clock() < self._deadline

    def remaining(self) -> int:
        if not self.is_open():
            return 0
        return max(0, math.ceil(self._deadline - self._clock()))


def device_address(device_path: str) -> str:
    """``/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF`` -> ``AA:BB:CC:DD:EE:FF``."""
    match = _DEVICE_PATH.search(device_path or "")
    return match.group(1).replace("_", ":").upper() if match else (device_path or "?")


def pick_adapter(objects: dict) -> Optional[tuple[str, dict]]:
    """The adapter to serve on from ``GetManagedObjects``: hci0 when present,
    otherwise the first by path. Returns its path and plain property values."""
    adapters = sorted(
        path for path, interfaces in objects.items() if ADAPTER_IFACE in interfaces
    )
    if not adapters:
        return None
    path = "/org/bluez/hci0" if "/org/bluez/hci0" in adapters else adapters[0]
    props = {
        name: getattr(value, "value", value)
        for name, value in objects[path][ADAPTER_IFACE].items()
    }
    return path, props


def _unavailable_reason(error_name: str, text: str) -> str:
    if error_name in ("org.freedesktop.DBus.Error.ServiceUnknown",
                      "org.freedesktop.DBus.Error.NameHasNoOwner"):
        return "BlueZ (bluetoothd) is not running"
    if error_name == "org.freedesktop.DBus.Error.AccessDenied":
        return ("BlueZ refused access; add the hub account to the bluetooth group "
                "and restart the hub")
    if error_name == "org.bluez.Error.Blocked" or "rfkill" in text.lower():
        return BLOCKED
    return f"{error_name}: {text}" if text else error_name


class BluetoothFrontEnd:
    """Registers the Bosun RFCOMM service with BlueZ and serves its clients.

    ``handle_client(reader, writer, peer)`` serves one connection and returns
    when it ends; it owns closing the writer.
    """

    def __init__(
        self,
        handle_client: ClientHandler,
        *,
        pairing_window: int = DEFAULT_PAIRING_WINDOW,
        bus_address: Optional[str] = None,
        retry_seconds: float = RETRY_SECONDS,
    ) -> None:
        self._handle_client = handle_client
        self.window = PairingWindow(pairing_window)
        self._bus_address = bus_address
        self._retry_seconds = retry_seconds
        self._bus = None
        self._adapter: Optional[str] = None
        self._window_used = False
        self._lost: Optional[asyncio.Event] = None
        self._clients: dict[str, set[asyncio.StreamWriter]] = {}
        self._tasks: set[asyncio.Task] = set()
        self.ready = asyncio.Event()
        # Called when ``ready`` or the number of app sessions changes (the
        # hub's Stage status icons); the pairing window's owner reports its own.
        self.on_change: Optional[Callable[[], None]] = None

    def client_count(self) -> int:
        """Bluetooth app sessions being served now."""
        return sum(len(writers) for writers in self._clients.values())

    def _changed(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - a status listener never breaks Bluetooth
                log.exception("Bluetooth status listener failed")

    # -- lifecycle ---------------------------------------------------------

    async def run(self) -> None:
        """Serve until cancelled, retrying while Bluetooth is unavailable."""
        try:
            import dbus_fast  # noqa: F401
        except ImportError:
            log.warning(
                "Bluetooth editing unavailable: python3-dbus-fast is not installed; "
                "the network connection is unaffected"
            )
            return
        last_reason: Optional[str] = None
        try:
            while True:
                try:
                    await self._setup()
                    last_reason = None
                    await self._lost.wait()
                    log.info("BlueZ went away; registering the Bluetooth service again")
                except BluetoothUnavailable as exc:
                    reason = str(exc)
                    if reason != last_reason:
                        log.warning(
                            "Bluetooth editing unavailable: %s; retrying every %.0f s",
                            reason, self._retry_seconds,
                        )
                    last_reason = reason
                except Exception:  # noqa: BLE001 - never take the hub down
                    if last_reason != "unexpected":
                        log.exception("Bluetooth setup failed; retrying every %.0f s",
                                      self._retry_seconds)
                    last_reason = "unexpected"
                # Not in a finally: on cancellation _shutdown still needs the
                # bus to close the pairing window.
                self.ready.clear()
                self._changed()
                self._disconnect_bus()
                await asyncio.sleep(self._retry_seconds)
        finally:
            self.ready.clear()
            self._changed()
            await self._shutdown()

    async def _shutdown(self) -> None:
        if self.window.is_open() and self._adapter is not None:
            # Do not leave the Pi discoverable after the hub stops.
            try:
                await asyncio.wait_for(self._close_pairing(), timeout=2)
            except Exception:  # noqa: BLE001 - best effort while stopping
                pass
        self._disconnect_bus()
        for writers in list(self._clients.values()):
            for writer in list(writers):
                writer.close()
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _disconnect_bus(self) -> None:
        bus, self._bus = self._bus, None
        if bus is not None:
            try:
                bus.disconnect()
            except Exception:  # noqa: BLE001 - already gone
                pass

    async def _setup(self) -> None:
        from dbus_fast import BusType, Message, MessageType
        from dbus_fast.aio import MessageBus

        lost = asyncio.Event()
        self._lost = lost
        try:
            if self._bus_address is not None:
                bus = MessageBus(bus_address=self._bus_address, negotiate_unix_fd=True)
            else:
                bus = MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True)
            self._bus = await bus.connect()
        except Exception as exc:  # noqa: BLE001 - any connection failure
            raise BluetoothUnavailable(f"system D-Bus unavailable ({exc})") from exc

        profile, agent = _interfaces(self)
        self._bus.export(PROFILE_PATH, profile)
        self._bus.export(AGENT_PATH, agent)

        def on_message(msg) -> None:
            if (msg.message_type == MessageType.SIGNAL
                    and msg.member == "NameOwnerChanged"
                    and msg.interface == "org.freedesktop.DBus"
                    and msg.body and msg.body[0] == BLUEZ):
                lost.set()

        self._bus.add_message_handler(on_message)
        await self._call(Message(
            destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=["type='signal',sender='org.freedesktop.DBus',"
                  "interface='org.freedesktop.DBus',member='NameOwnerChanged',"
                  f"arg0='{BLUEZ}'"],
        ))
        def on_disconnect(done: asyncio.Future) -> None:
            if not done.cancelled():
                done.exception()  # retrieved: a broken bus is just "lost"
            lost.set()

        disconnected = asyncio.ensure_future(self._bus.wait_for_disconnect())
        disconnected.add_done_callback(on_disconnect)
        self._track(disconnected)

        objects = (await self._call(Message(
            destination=BLUEZ, path="/", interface="org.freedesktop.DBus.ObjectManager",
            member="GetManagedObjects",
        )))[0]
        picked = pick_adapter(objects)
        if picked is None:
            raise BluetoothUnavailable("no Bluetooth adapter found")
        self._adapter, props = picked
        # BlueZ 5.66+ reports a soft-blocked adapter here. Powering it would
        # only fail with a bare "Failed" and log it in bluetoothd each retry.
        if props.get("PowerState") == "off-blocked":
            raise BluetoothUnavailable(BLOCKED)

        await self._register()
        if not props.get("Powered"):
            await self._set_adapter("Powered", "b", True)

        if not self._window_used:
            self._window_used = True
            self.window.open()
            if self.window.is_open():
                try:
                    await self._open_pairing()
                except BluetoothUnavailable as exc:
                    self.window.close()
                    log.warning("Bluetooth pairing could not be opened: %s", exc)
        log.info(
            "Bluetooth editing on %s (%s, %s): service %s; %s",
            self._adapter, props.get("Alias") or props.get("Name") or "?",
            props.get("Address", "?"), SERVICE_UUID,
            f"pairing open for {self.window.remaining()} s" if self.window.is_open()
            else "pairing closed, paired phones can connect",
        )
        self.ready.set()
        self._changed()

    async def _register(self) -> None:
        from dbus_fast import Message, Variant

        await self._call(Message(
            destination=BLUEZ, path="/org/bluez", interface="org.bluez.ProfileManager1",
            member="RegisterProfile", signature="osa{sv}",
            body=[PROFILE_PATH, SERVICE_UUID, {
                "Name": Variant("s", SERVICE_NAME),
                "Role": Variant("s", "server"),
                # 0 = BlueZ picks a free RFCOMM channel and publishes it in the
                # SDP record. Without "Channel", a custom UUID gets no RFCOMM
                # server at all (src/profile.c ext_start_servers): Android
                # then finds the record but no channel ("scn: 0") and fails.
                "Channel": Variant("q", 0),
                # Encrypted link with a bonded device only; the pairing
                # window decides who may bond.
                "RequireAuthentication": Variant("b", True),
                "RequireAuthorization": Variant("b", False),
                "AutoConnect": Variant("b", False),
            }],
        ))
        await self._call(Message(
            destination=BLUEZ, path="/org/bluez", interface="org.bluez.AgentManager1",
            member="RegisterAgent", signature="os", body=[AGENT_PATH, "NoInputNoOutput"],
        ))
        await self._call(Message(
            destination=BLUEZ, path="/org/bluez", interface="org.bluez.AgentManager1",
            member="RequestDefaultAgent", signature="o", body=[AGENT_PATH],
        ))

    async def reopen_pairing(self) -> int:
        """Open the pairing window again for its full length, as at startup.

        For the Captain's ``bluetooth_pairing`` shortcut; any number of times.
        Returns the window in seconds (0 when pairing is disabled). Raises
        :class:`BluetoothUnavailable` while Bluetooth is not ready.
        """
        if not self.ready.is_set() or self._adapter is None or self._bus is None:
            raise BluetoothUnavailable("Bluetooth is not ready")
        if self.window.seconds <= 0:
            return 0
        self.window.open()
        try:
            await self._open_pairing()
        except BluetoothUnavailable:
            self.window.close()
            raise
        log.info("Bluetooth pairing open again for %d s", self.window.seconds)
        return self.window.seconds

    async def _open_pairing(self) -> None:
        seconds = self.window.remaining()
        await self._set_adapter("PairableTimeout", "u", seconds)
        await self._set_adapter("DiscoverableTimeout", "u", seconds)
        await self._set_adapter("Pairable", "b", True)
        await self._set_adapter("Discoverable", "b", True)

    async def _close_pairing(self) -> None:
        self.window.close()
        await self._set_adapter("Discoverable", "b", False)
        await self._set_adapter("Pairable", "b", False)

    async def _set_adapter(self, name: str, signature: str, value) -> None:
        from dbus_fast import Message, Variant

        await self._call(Message(
            destination=BLUEZ, path=self._adapter,
            interface="org.freedesktop.DBus.Properties", member="Set", signature="ssv",
            body=[ADAPTER_IFACE, name, Variant(signature, value)],
        ))

    async def _call(self, msg) -> list:
        from dbus_fast import MessageType

        bus = self._bus
        if bus is None:
            raise BluetoothUnavailable("system D-Bus connection closed")
        try:
            reply = await bus.call(msg)
        except Exception as exc:  # noqa: BLE001 - bus closed mid-call
            raise BluetoothUnavailable(f"system D-Bus call failed ({exc})") from exc
        if reply is None:
            return []
        if reply.message_type == MessageType.ERROR:
            text = reply.body[0] if reply.body and isinstance(reply.body[0], str) else ""
            raise BluetoothUnavailable(_unavailable_reason(reply.error_name or "", text))
        return reply.body

    def _track(self, task: asyncio.Future) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # -- BlueZ callbacks (via _interfaces) ---------------------------------

    def accept(self, device_path: str, fd) -> None:
        """Profile1.NewConnection: take ownership of ``fd`` and serve it."""
        if not isinstance(fd, int):
            raise ValueError("BlueZ passed no socket")
        try:
            sock = socket.socket(fileno=fd)
        except OSError:
            try:
                socket.close(fd)
            except OSError:
                pass
            raise
        self._track(asyncio.ensure_future(self._serve(device_path, sock)))

    async def _serve(self, device_path: str, sock: socket.socket) -> None:
        peer = device_address(device_path)
        try:
            reader, writer = await asyncio.open_connection(sock=sock)
        except Exception:  # noqa: BLE001 - connection gone before it started
            sock.close()
            log.info("bluetooth client %s left before the session started", peer)
            return
        writers = self._clients.setdefault(device_path, set())
        writers.add(writer)
        self._changed()
        try:
            await self._handle_client(reader, writer, peer)
        except (ConnectionError, OSError):
            pass  # the link dropped while closing
        finally:
            writers.discard(writer)
            if not writers:
                self._clients.pop(device_path, None)
            self._changed()

    def request_disconnection(self, device_path: str) -> None:
        """Profile1.RequestDisconnection: BlueZ is dropping this device."""
        for writer in list(self._clients.get(device_path, ())):
            writer.close()

    def released(self) -> None:
        """Profile1.Release / Agent1.Release: BlueZ dropped our registration."""
        if self._lost is not None:
            self._lost.set()

    def authorize_pairing(self, device_path: str) -> None:
        """Agent request to pair (Just Works confirmation): only in the window."""
        if not self.window.is_open():
            log.info("bluetooth pairing from %s refused: pairing window closed",
                     device_address(device_path))
            raise PermissionError("pairing window closed")
        log.info("bluetooth pairing from %s accepted", device_address(device_path))


def _interfaces(front: BluetoothFrontEnd):
    """The D-Bus objects BlueZ calls: the RFCOMM profile and the pairing agent."""
    from dbus_fast import DBusError
    from dbus_fast.service import ServiceInterface, method

    def rejected(text: str) -> DBusError:
        return DBusError(REJECTED, text)

    class Profile(ServiceInterface):
        def __init__(self) -> None:
            super().__init__("org.bluez.Profile1")

        @method()
        def Release(self):  # noqa: N802 - D-Bus method name
            front.released()

        @method()
        def NewConnection(self, device: "o", fd: "h", properties: "a{sv}"):  # noqa: F821,N802
            try:
                front.accept(device, fd)
            except Exception as exc:  # noqa: BLE001 - BlueZ closes its side
                log.warning("bluetooth connection from %s failed: %s",
                            device_address(device), exc)
                raise rejected(str(exc)) from exc

        @method()
        def RequestDisconnection(self, device: "o"):  # noqa: F821,N802
            front.request_disconnection(device)

    class Agent(ServiceInterface):
        def __init__(self) -> None:
            super().__init__("org.bluez.Agent1")

        @method()
        def Release(self):  # noqa: N802
            front.released()

        @method()
        def RequestPinCode(self, device: "o") -> "s":  # noqa: F821,N802
            raise rejected("PIN pairing is not supported")

        @method()
        def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: F821,N802
            raise rejected("PIN pairing is not supported")

        @method()
        def RequestPasskey(self, device: "o") -> "u":  # noqa: F821,N802
            raise rejected("passkey entry is not supported")

        @method()
        def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):  # noqa: F821,N802
            pass

        @method()
        def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: F821,N802
            try:
                front.authorize_pairing(device)
            except PermissionError as exc:
                raise rejected(str(exc)) from exc

        @method()
        def RequestAuthorization(self, device: "o"):  # noqa: F821,N802
            try:
                front.authorize_pairing(device)
            except PermissionError as exc:
                raise rejected(str(exc)) from exc

        @method()
        def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: F821,N802
            # The Bosun profile needs no authorization; nothing else is offered.
            raise rejected("service not offered by Bosun")

        @method()
        def Cancel(self):  # noqa: N802
            pass

    return Profile(), Agent()
