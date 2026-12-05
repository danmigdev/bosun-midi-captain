"""
The three network front-ends, all just views of the same :class:`Hub`
stream:

  - ``tcp``   line-JSON endpoint on :9876, wire-compatible with the editor's
              ``tcp_connect`` (editor/src-tauri/src/tcp_serial.rs). It has no
              status injection; the hub may fulfil/cache/coalesce protocol
              reads locally while preserving each caller's correlation id.
  - ``ws``    the same protocol lines as WebSocket text messages (one
              line per message) for the Stage kiosk browser, plus
              ``{"type":"HUB","link":...}`` status frames (with ``update``
              while a firmware update runs, ``screensaver`` while the
              Captain's screensaver is on, ``bluetooth`` and ``wifi``
              while the Pi's radios are up).
  - ``http``  static file server for the built Stage kiosk bundle. A custom
              startup logo is substituted into ``index.html`` as it is sent
              and served as ``/boot-logo.png`` (404 without one). The kiosk
              page on the Pi posts ``/kiosk-alive`` while it runs; the Stage
              watchdog reads its age there. Only local clients may use it.

UDP discovery on :9877 advertises the TCP endpoint without contacting the
Captain or subscribing to its protocol stream.

With ``bluetooth=True`` the ``tcp`` front-end's per-client handler
(:func:`serve_client`) also serves Bluetooth RFCOMM clients
(bluetooth.py), for the Android app without a shared network.
"""

from __future__ import annotations

import asyncio
import functools
import io
import ipaddress
import json
import logging
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from .bluetooth import DEFAULT_PAIRING_WINDOW, BluetoothFrontEnd
from .boot_logo import BootLogoService, brand_page
from .hub import Hub
from .discovery import DISCOVERY_PORT, DiscoveryProtocol, serve_discovery

log = logging.getLogger("bosun_hub.server")
MAX_CLIENT_LINE = 64 * 1024


# --------------------------------------------------------------------------
# raw TCP  (:9876)
# --------------------------------------------------------------------------


async def serve_client(
    hub: Hub,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    peer,
    transport: str = "tcp",
) -> None:
    """One editor client on a byte stream: raw TCP, or Bluetooth RFCOMM
    (bluetooth.py). Returns when the client leaves; closes ``writer``."""
    log.info("%s client %s connected", transport, peer)
    sub = hub.subscribe(want_status=False)

    async def pump_down() -> None:
        async for line in sub.lines():
            writer.write(line.encode("utf-8") + b"\n")
            await writer.drain()

    down = asyncio.create_task(pump_down())
    buf = b""
    try:
        while True:
            data = await reader.read(4096)
            if not data:
                break
            buf += data
            if len(buf) > MAX_CLIENT_LINE and b"\n" not in buf:
                log.warning("%s client %s exceeded line limit", transport, peer)
                break
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                if len(raw) > MAX_CLIENT_LINE:
                    raise ConnectionError("protocol line too large")
                text = raw.decode("utf-8", "replace").strip("\r")
                if text:
                    sub.send(text)
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        sub.close()
        down.cancel()
        await asyncio.gather(down, return_exceptions=True)
        writer.close()
        try:
            await writer.wait_closed()
        finally:
            log.info("%s client %s disconnected", transport, peer)


# The Pi's Wi-Fi: the hotspot's bridge, or wlan0 on a home network.
WIFI_INTERFACES = ("bosunap", "wlan0")
_SIOCGIFADDR, _SIOCGIFNETMASK = 0x8915, 0x891B


def interface_networks() -> dict[str, ipaddress.IPv4Interface]:
    """Each interface's IPv4 address and network now (empty off Linux)."""
    try:
        import fcntl
        import socket
        import struct
    except ImportError:
        return {}
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        for _, name in socket.if_nameindex():
            request = struct.pack("256s", name.encode()[:15])
            try:
                address = fcntl.ioctl(probe.fileno(), _SIOCGIFADDR, request)[20:24]
                netmask = fcntl.ioctl(probe.fileno(), _SIOCGIFNETMASK, request)[20:24]
            except OSError:  # no IPv4 address on it
                continue
            found[name] = ipaddress.IPv4Interface(f"{socket.inet_ntoa(address)}/{socket.inet_ntoa(netmask)}")
    return found


def _ipv4(address) -> Optional[ipaddress.IPv4Address]:
    if not address:
        return None
    host = str(address[0])
    host = host[7:] if host.startswith("::ffff:") else host
    try:
        return ipaddress.IPv4Address(host)
    except ValueError:  # IPv6, or a Bluetooth address
        return None


def via_wifi(local_address, peer_address=None) -> bool:
    """Whether a connection came through the Pi's Wi-Fi.

    A peer on a network only the Wi-Fi has (the hotspot's 10.42.0.0/24)
    counts whichever Pi address it targets: a phone on the hotspot may still
    use the Pi's Ethernet address it saved earlier. On a network the Wi-Fi
    shares with Ethernet, the Pi address it targets decides."""
    networks = interface_networks()
    wifi = [network for name, network in networks.items() if name in WIFI_INTERFACES]
    other = [network for name, network in networks.items() if name not in WIFI_INTERFACES and name != "lo"]
    local, peer = _ipv4(local_address), _ipv4(peer_address)
    if local is not None and any(local == network.ip for network in wifi):
        return True
    return peer is not None and any(peer in network.network for network in wifi) and         not any(peer in network.network for network in other)


async def _serve_tcp(hub: Hub, host: str, port: int) -> asyncio.AbstractServer:
    clients: set[asyncio.StreamWriter] = set()
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        clients.add(writer)
        wifi = via_wifi(writer.get_extra_info("sockname"), writer.get_extra_info("peername"))
        if wifi:
            hub.wifi_client(True)
        try:
            await serve_client(hub, reader, writer, writer.get_extra_info("peername"))
        finally:
            clients.discard(writer)
            if wifi:
                hub.wifi_client(False)

    server = await asyncio.start_server(handle, host, port)
    def close_clients():
        for writer in list(clients):
            writer.close()
    server._bosun_close_clients = close_clients
    log.info("raw TCP protocol on %s:%d", host, port)
    return server


# --------------------------------------------------------------------------
# WebSocket
# --------------------------------------------------------------------------


async def _serve_ws(hub: Hub, host: str, port: int):
    from websockets.asyncio.server import serve

    async def handle(ws) -> None:
        log.info("ws client %s connected", ws.remote_address)
        # A phone's browser Stage over the Pi's Wi-Fi; never the Pi's own kiosk.
        wifi = via_wifi(getattr(ws, "local_address", None), getattr(ws, "remote_address", None))
        if wifi:
            hub.wifi_client(True)
        sub = hub.subscribe(want_status=True)

        async def pump_down() -> None:
            async for line in sub.lines():
                await ws.send(line)

        down = asyncio.create_task(pump_down())
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    message = message.decode("utf-8", "replace")
                for part in message.splitlines():
                    part = part.strip()
                    if part:
                        sub.send(part)
        except Exception as exc:  # noqa: BLE001 - normal close paths raise here
            log.debug("ws %s recv loop ended: %r", ws.remote_address, exc)
        finally:
            sub.close()
            down.cancel()
            if wifi:
                hub.wifi_client(False)
            reason = getattr(ws, "close_reason", None)
            code = getattr(ws, "close_code", None)
            log.info(
                "ws client %s disconnected (code=%s reason=%r)",
                ws.remote_address, code, reason,
            )

    # Keep long-idle connections alive: the Stage feed can be silent for
    # minutes and some paths (browser throttling, a busy Pi) delay the
    # pong past the default 20 s. Be generous.
    server = await serve(
        handle, host, port, ping_interval=30, ping_timeout=90,
        max_size=MAX_CLIENT_LINE, max_queue=16,
    )
    log.info("WebSocket protocol on ws://%s:%d", host, port)
    return server


# --------------------------------------------------------------------------
# static HTTP  (Stage kiosk bundle)
# --------------------------------------------------------------------------


class KioskHeartbeat:
    """When the kiosk page last reported that it runs."""

    def __init__(self) -> None:
        self._last: Optional[float] = None

    def beat(self) -> None:
        self._last = time.monotonic()

    def age(self) -> Optional[float]:
        last = self._last
        return None if last is None else time.monotonic() - last


class _QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, boot_logo=None, kiosk=None, **kwargs) -> None:
        # The base constructor handles the request.
        self.boot_logo = boot_logo
        self.kiosk = kiosk
        super().__init__(*args, **kwargs)

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.debug("http %s - %s", self.address_string(), fmt % args)

    def _kiosk_request(self) -> bool:
        """A browser elsewhere on the network must not answer for the Pi's own."""
        return (self.kiosk is not None and urlsplit(self.path).path == "/kiosk-alive"
                and ipaddress.ip_address(self.client_address[0]).is_loopback)

    def do_POST(self) -> None:  # noqa: N802
        if not self._kiosk_request():
            self.send_error(404)
            return
        self.kiosk.beat()
        self.send_response(204)
        self.end_headers()

    def send_head(self):
        path = urlsplit(self.path).path
        if self._kiosk_request():
            body = json.dumps({"age": self.kiosk.age()}).encode("ascii")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return io.BytesIO(body)
        if path == "/boot-logo.png":
            # Stage's "Updating" screen; on 404 it shows the bundled Bosun icon.
            png = self.boot_logo.custom_png() if self.boot_logo is not None else None
            if png is None:
                self.send_error(404, "No custom startup logo")
                return None
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            return io.BytesIO(png)
        # Brand the loading screen per request: the installed bundle is never
        # rewritten, so a custom logo survives Stage redeploys.
        png = None
        if self.boot_logo is not None and path in ("/", "/index.html"):
            png = self.boot_logo.custom_png()
        if png is not None:
            try:
                page = brand_page(Path(self.directory, "index.html").read_bytes().decode("utf-8"), png)
            except (OSError, UnicodeDecodeError):
                page = None
            if page is not None:
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return io.BytesIO(body)
        return super().send_head()

    def end_headers(self) -> None:
        # The kiosk is a single local client; make sure it never serves a
        # stale bundle after an update.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def _start_http(stage_dir: Path, host: str, port: int, boot_logo=None) -> ThreadingHTTPServer:
    handler = functools.partial(_QuietHandler, directory=str(stage_dir), boot_logo=boot_logo,
                                kiosk=KioskHeartbeat())
    httpd = ThreadingHTTPServer((host, port), handler)
    threading.Thread(
        target=httpd.serve_forever, name="bosun-hub-http", daemon=True
    ).start()
    log.info("static Stage bundle from %s on http://%s:%d", stage_dir, host, port)
    return httpd


# --------------------------------------------------------------------------
# run everything
# --------------------------------------------------------------------------


async def run(
    target: Optional[str],
    *,
    host: str = "0.0.0.0",
    tcp_port: int = 9876,
    ws_port: int = 8081,
    http_port: int = 8080,
    stage_dir: Optional[Path] = None,
    boot_logo_dir: Optional[Path] = None,
    bluetooth: bool = False,
    bluetooth_pairing_window: int = DEFAULT_PAIRING_WINDOW,
    bluetooth_bus_address: Optional[str] = None,
) -> None:
    hub = Hub(target)
    if boot_logo_dir is not None:
        hub.boot_logo = BootLogoService(hub, boot_logo_dir)
    hub.start()
    servers = []
    discovery: DiscoveryProtocol | None = None
    httpd: Optional[ThreadingHTTPServer] = None
    bluetooth_task: Optional[asyncio.Task] = None
    try:
        tcp_server = await _serve_tcp(hub, host, tcp_port)
        servers.append(tcp_server)
        servers.append(await _serve_ws(hub, host, ws_port))
        if bluetooth:
            # Retries by itself and never raises: Bluetooth is optional.
            front = BluetoothFrontEnd(
                lambda reader, writer, peer: serve_client(hub, reader, writer, peer, "bluetooth"),
                pairing_window=bluetooth_pairing_window,
                bus_address=bluetooth_bus_address,
            )
            # The Captain's pairing shortcut reopens its window; Stage shows it.
            hub.attach_bluetooth(front)
            bluetooth_task = asyncio.create_task(front.run(), name="bosun-hub-bluetooth")
        try:
            # Resolve port=0 too, useful when running a local test instance.
            bound_tcp_port = tcp_server.sockets[0].getsockname()[1]
            discovery = await serve_discovery(host, bound_tcp_port)
        except Exception as exc:  # discovery must not take down the endpoints
            log.warning(
                "LAN discovery unavailable on %s:%d: %s; manual TCP connection remains available",
                host, DISCOVERY_PORT, exc,
            )
        if stage_dir is not None and stage_dir.is_dir():
            httpd = _start_http(stage_dir, host, http_port, hub.boot_logo)
        elif stage_dir is not None:
            raise FileNotFoundError(f"stage dir {stage_dir} missing")
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    finally:
        if bluetooth_task is not None:
            bluetooth_task.cancel()
            await asyncio.gather(bluetooth_task, return_exceptions=True)
        if discovery is not None:
            discovery.close()
        for s in servers:
            s.close()
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        hub.updates.stop()
        await hub.updates.wait()
        hub.stop()
        # Python 3.13's Server.wait_closed also waits for accepted clients.
        # An idle desktop must not hold a service restart open indefinitely.
        for s in servers:
            close_clients = getattr(s, "_bosun_close_clients", None)
            if close_clients is not None:
                close_clients()
        await asyncio.gather(*(s.wait_closed() for s in servers), return_exceptions=True)
        if discovery is not None:
            await discovery.wait_closed()
