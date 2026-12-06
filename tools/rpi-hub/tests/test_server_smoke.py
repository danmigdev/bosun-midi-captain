"""
Full-stack smoke test: fake pedal <-> hub server <-> a raw TCP client,
a WebSocket client, and the static HTTP endpoint, all at once.

    python -m pytest -q tests/test_server_smoke.py
    python tests/test_server_smoke.py
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bosun_hub.server import run  # noqa: E402
from bosun_hub.server import MAX_CLIENT_LINE  # noqa: E402
from tests.fake_pedal import FakePedal  # noqa: E402


def _free_ports(count: int) -> list[int]:
    """Ports that are free on 127.0.0.1 right now, all different.

    Fixed numbers failed on Windows computers where the system reserves a block
    that holds them: with Hyper-V or WSL, ranges such as 7998-8497 are excluded,
    and binding 8090 or 8091 is refused (WinError 10013). The system never hands
    out a reserved port, so it is asked for the ports instead.
    """
    sockets = [socket.socket() for _ in range(count)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


async def _tcp_roundtrip(port: int) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b'{"type":"PING","id":"smoke1"}\n')
    await writer.drain()
    deadline = asyncio.get_event_loop().time() + 5
    buf = b""
    while asyncio.get_event_loop().time() < deadline:
        buf += await reader.read(4096)
        if b"smoke1" in buf and b"ACK" in buf:
            break
    assert b"smoke1" in buf and b"ACK" in buf, buf
    writer.close()
    await writer.wait_closed()


async def _tcp_oversize_isolated(port: int) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"x" * (MAX_CLIENT_LINE + 1))
    await writer.drain()
    assert await asyncio.wait_for(reader.read(1), timeout=2) == b""
    writer.close()
    await writer.wait_closed()


async def _ws_roundtrip(port: int) -> None:
    from websockets.asyncio.client import connect

    async with connect(f"ws://127.0.0.1:{port}") as ws:
        first = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert first.get("type") == "HUB" and first.get("link") == "up", first
        await ws.send('{"type":"PING","id":"smokews"}')
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            if msg.get("id") == "smokews" and msg.get("type") == "ACK":
                return


def _http_get(port: int) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
        return r.read().decode("utf-8")


def test_server_smoke():
    async def body():
        tmp = tempfile.TemporaryDirectory()
        stage = Path(tmp.name)
        (stage / "index.html").write_text("<h1>stage kiosk</h1>", encoding="utf-8")

        pedal = FakePedal()
        tcp_port, ws_port, http_port = _free_ports(3)
        server_task = asyncio.create_task(
            run(
                f"tcp://127.0.0.1:{pedal.port}",
                host="127.0.0.1",
                tcp_port=tcp_port,
                ws_port=ws_port,
                http_port=http_port,
                stage_dir=stage,
            )
        )
        await asyncio.sleep(1.0)  # let the link sync and listeners bind
        try:
            await _tcp_roundtrip(tcp_port)
            await _tcp_oversize_isolated(tcp_port)
            # Rejecting one abusive client must not affect healthy clients.
            await _tcp_roundtrip(tcp_port)
            await _ws_roundtrip(ws_port)
            body_html = await asyncio.get_event_loop().run_in_executor(
                None, _http_get, http_port
            )
            assert "stage kiosk" in body_html
        finally:
            server_task.cancel()
            try:
                await server_task
            except asyncio.CancelledError:
                pass
            pedal.close()
            tmp.cleanup()

    asyncio.run(body())


def test_server_shutdown_closes_a_healthy_idle_tcp_client(monkeypatch):
    async def body():
        ready = asyncio.get_running_loop().create_future()

        async def discovery_stub(host, tcp_port):
            # Discover the real ephemeral TCP endpoint without reserving the
            # machine-wide UDP discovery port used by another running hub.
            assert host == "127.0.0.1" and tcp_port > 0
            ready.set_result(tcp_port)
            return None

        monkeypatch.setattr("bosun_hub.server.serve_discovery", discovery_stub)
        pedal = FakePedal()
        server_task = asyncio.create_task(run(
            f"tcp://127.0.0.1:{pedal.port}", host="127.0.0.1",
            tcp_port=0, ws_port=0, http_port=0,
        ))
        writer = None
        try:
            port = await asyncio.wait_for(ready, timeout=3)
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            # Wait for the real upstream sentinel handshake, then establish
            # that this connection is healthy before leaving it completely idle.
            for attempt in range(50):
                correlation = f"shutdown-health-{attempt}"
                writer.write((json.dumps({"type": "PING", "id": correlation}) + "\n").encode())
                await writer.drain()
                reply = json.loads(await asyncio.wait_for(reader.readline(), timeout=2))
                assert reply.get("id") == correlation
                if reply.get("type") == "ACK":
                    break
                assert reply.get("type") == "ERROR" and reply.get("error") == "link_down", reply
                await asyncio.sleep(0.02)
            else:
                raise AssertionError("The hub never completed its upstream handshake")
            assert not writer.is_closing() and not reader.at_eof()
            server_task.cancel()
            # Keep the client open throughout shutdown. Python 3.13 waits for
            # accepted clients in Server.wait_closed(); older Python must also
            # deliver EOF instead of leaking the handler after run() returns.
            await asyncio.wait_for(asyncio.shield(server_task), timeout=2)
            assert await asyncio.wait_for(reader.read(1), timeout=2) == b""
        finally:
            if writer is not None:
                writer.close()
                await writer.wait_closed()
            if not server_task.done():
                server_task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(server_task), timeout=2)
            except asyncio.CancelledError:
                pass
            pedal.close()

    asyncio.run(body())


if __name__ == "__main__":
    try:
        test_server_smoke()
        print("PASS test_server_smoke")
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL test_server_smoke: {exc!r}")
        raise
