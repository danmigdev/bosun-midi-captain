"""
Fan-out multiplexer between one :class:`UpstreamLink` (its own thread)
and many asyncio consumers (raw TCP clients, WebSocket clients).

Rules:

  - every upstream protocol line goes to every subscriber's queue. The
    queue is bounded and drops its oldest entry when full, so one stuck
    socket can never back-pressure the pedal reader.
  - any subscriber's line is forwarded to the upstream write queue,
    which the link serialises onto the wire.
  - concurrent ``GET_CONTEXT`` requests share one upstream snapshot.
    The hub gives that request a private id, then sends an individually
    re-correlated response to every waiting subscriber.  Unsolicited
    ``CONTEXT`` pushes (which have no private id) remain normal broadcasts.
  - concurrent canonical ``GET_PATCH`` requests for the same profile/bank/
    slot likewise share one upstream read, then populate the immutable patch
    cache. Different keys remain independent.
  - every other canonical protocol request carrying an ``id`` gets a private
    upstream id. Its first correlated reply is restored to the caller's exact
    id and delivered only to that subscriber. This prevents two independent
    clients using the same locally-generated id from accepting each other's
    ACK/ERROR.
  - link up/down transitions are delivered to subscribers that asked
    for status (the Stage kiosk, so it can show a "reconnecting"
    overlay). While a firmware update or recovery check runs, these
    frames also carry ``"update": {"phase", "detail"}``, re-sent on every
    step and once without it when the job ends. The raw TCP endpoint
    does not get these: it stays a line-JSON protocol-compatible
    endpoint with exact request ids.
  - the Captain's screensaver reaches Stage the same way: while it is on,
    ``up`` frames carry ``"screensaver": {"effect"}``, re-sent whenever
    the Captain's ``SCREENSAVER`` events change it and once without it
    when it ends. The hub remembers it for Stage clients that connect
    later, asks ``GET_SCREENSAVER`` on every Captain (re)connect (an
    ERROR from older firmware means off) and treats a lost link as off.
    The ``SCREENSAVER`` lines themselves are relayed like any other.
  - the Captain's footswitch shortcuts (``EVENT`` ``shortcut``) are relayed
    too, and the hub acts on them: ``bluetooth_pairing`` reopens the
    Bluetooth pairing window, ``wifi_toggle`` turns the Pi's Wi-Fi off or
    back on (wifi.py). The Captain shows the outcome: the hub sends it
    ``SHOW_NOTICE`` with a ``__hub_`` id, whose reply the link swallows.
  - ``HUB_WIFI`` requests (wifi.py) are answered by the hub, like
    ``HUB_BOOT_LOGO_*``, and never reach the Captain.
  - the Pi's own radios reach Stage's status icons the same way, in ``up``
    and ``down`` frames alike: ``"bluetooth": {"pairing", "clients"}`` while
    the Bluetooth service is ready (seconds left in the pairing window, app
    sessions connected) and ``"wifi": {"mode", "ssid"}`` while the hotspot is
    active or the home Wi-Fi connected. A frame is re-sent only when what
    Stage shows changes (pairing opened, reopened or ended, a session came or
    went, the Wi-Fi came up or went down). ``HUB_INFO`` carries both too
    (null when absent) for app clients, which get no status frames.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from typing import Optional

from .boot_logo import BootLogoService
from .link import _HUB_ID_PREFIX, UpstreamLink
from .update_service import UpdateService
from .wifi import WifiService

log = logging.getLogger("bosun_hub.hub")

SUBSCRIBER_QUEUE_MAX = 512
CONTEXT_SINGLE_FLIGHT_TIMEOUT_S = 12.0
CONTEXT_WAITERS_MAX = 512
CONTEXT_WAITERS_PER_SUB_MAX = 64
PATCH_SINGLE_FLIGHT_TIMEOUT_S = 12.0
PATCH_WAITERS_MAX = 512
PATCH_WAITERS_PER_SUB_MAX = 64
REQUEST_TIMEOUT_S = 30.0
# The Captain emits unsolicited Stage/Kemper events only between replies.
# Bound ordinary correlated fan-in, with a per-client fairness limit, so a
# burst of requests cannot monopolise that single reply path.
REQUESTS_MAX = 64
REQUESTS_PER_SUB_MAX = 32

# Reads the hub follows from the moment they are sent until the Captain
# answers or the session ends, even after the client gave up on them: a
# firmware update waits for these to drain before it takes the serial port.
_TRACKED_READS = frozenset({
    "GET_MANIFEST", "GET_GLOBAL", "STATS", "LED_DUMP", "LIST_PROFILES",
    "GET_PATCH", "GET_CONTEXT", "GET_DEVICE_INFO", "LIST_PATCHES",
})

# Deliberately does not begin with link._HUB_ID_PREFIX (``__hub_``): the
# UpstreamLink consumes ids in that namespace as its own keepalive replies.
_CONTEXT_ID_STEM = "__bosun_ctx_"
_PATCH_ID_STEM = "__bosun_patch_"
_REQUEST_ID_STEM = "__bosun_req_"
_SCREENSAVER_ID_STEM = "__bosun_ss_"
# Requests the hub makes of the Captain itself, for which no client waits:
# the link drops their replies.
_NOTICE_ID_STEM = _HUB_ID_PREFIX + "notice_"

# SHOW_NOTICE texts for the footswitch shortcuts (1 to 20 characters).
NOTICE_NO_BLUETOOTH = "No Bluetooth"
NOTICE_PAIRING_DISABLED = "Pairing disabled"
NOTICE_WIFI_ON = "Wi-Fi on"
NOTICE_WIFI_OFF = "Wi-Fi off"
NOTICE_WIFI_ERROR = "Wi-Fi error"
NOTICE_WIFI_BUSY = "Wi-Fi busy"
# Shown at once: the change takes several seconds, and without feedback the
# player presses again (seen on the first hardware test).
NOTICE_WIFI_SWITCHING = "Wi-Fi switching..."


def pairing_notice(seconds: int) -> str:
    """``Pairing open 5 min`` for the configured window (``... 90 s`` when not whole minutes)."""
    if seconds % 60 == 0:
        return f"Pairing open {seconds // 60} min"
    return f"Pairing open {seconds} s"


# Commands which can make a snapshot already in progress stale.  If one is
# forwarded during a flight, later GET_CONTEXT callers wait for a second
# snapshot ordered *after* the mutation instead of joining the old one.
_CONTEXT_BARRIER_TYPES = {
    "PUT_GLOBAL", "PUT_PATCH", "PUT_BINDING", "DELETE_PATCH", "DISCARD",
    "SWITCH_PATCH", "ACTIVATE_SWITCH", "MORPH_CONTROL", "CREATE_PROFILE", "SWITCH_PROFILE", "DELETE_PROFILE",
    "RENAME_PROFILE", "REBOOT", "SET_HARDWARE",
}
_CONTEXT_BARRIER_EVENTS = {"patch_switched", "binding_fired"}
_PATCH_LOCATION_MUTATIONS = {"PUT_PATCH", "PUT_BINDING", "DELETE_PATCH", "DISCARD"}
_PATCH_RESET_MUTATIONS = {
    "SWITCH_PROFILE", "DELETE_PROFILE", "CREATE_PROFILE", "RENAME_PROFILE",
    # SET_HARDWARE restarts the pedal when the model changes.
    "REBOOT", "SET_HARDWARE",
}
_PATCH_ORDERED_MUTATIONS = (
    _PATCH_LOCATION_MUTATIONS | _PATCH_RESET_MUTATIONS | {"SWITCH_PATCH"}
)


class Subscription:
    """One consumer's view of the stream. Async-iterate :meth:`lines` for
    inbound protocol lines; call :meth:`send` to write one upstream."""

    def __init__(self, hub: "Hub", want_status: bool) -> None:
        self._hub = hub
        self._want_status = want_status
        self._queue: asyncio.Queue[Optional[str]] = asyncio.Queue(
            maxsize=SUBSCRIBER_QUEUE_MAX
        )

    def _offer(self, line: str) -> None:
        try:
            self._queue.put_nowait(line)
        except asyncio.QueueFull:
            # A Stage client cannot safely resume after silently losing an
            # arbitrary transition. Collapse its backlog and force the same
            # down/up path as a reconnect, which re-pulls DEVICE_INFO,
            # CONTEXT and PATCH before delivering the newest line.
            if self._want_status:
                while True:
                    try:
                        self._queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                self._queue.put_nowait(self._hub._status_line(False))
                self._queue.put_nowait(self._hub._status_line(True))
            else:
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                self._queue.put_nowait(line)
            except asyncio.QueueFull:
                pass

    async def lines(self):
        while True:
            line = await self._queue.get()
            if line is None:  # close sentinel
                return
            yield line

    def send(self, line: str) -> None:
        self._hub._send(self, line)

    def close(self) -> None:
        self._hub._remove(self)
        try:
            self._queue.put_nowait(None)
        except asyncio.QueueFull:
            pass


class _PatchFlight:
    """One keyed PATCH generation plus an optional post-mutation batch."""

    __slots__ = (
        "key", "waiters", "next_waiters", "flight_id", "sealed",
        "timeout_handle",
    )

    def __init__(self, key: tuple[str, int, int]) -> None:
        self.key = key
        self.waiters: list[tuple[Subscription, bool, object]] = []
        self.next_waiters: list[tuple[Subscription, bool, object]] = []
        self.flight_id: Optional[str] = None
        self.sealed = False
        self.timeout_handle: Optional[asyncio.TimerHandle] = None


class _RequestPending:
    """One ordinary request awaiting its first id-correlated reply."""

    __slots__ = (
        "sub", "has_id", "request_id", "kind", "broadcast",
        "timeout_handle",
    )

    def __init__(
        self,
        sub: Subscription,
        has_id: bool,
        request_id: object,
        kind: str,
        *,
        broadcast: bool = False,
    ) -> None:
        self.sub: Optional[Subscription] = sub
        self.has_id = has_id
        self.request_id = request_id
        self.kind = kind
        self.broadcast = broadcast
        self.timeout_handle: Optional[asyncio.TimerHandle] = None


class Hub:
    def __init__(
        self,
        target: Optional[str],
        *,
        context_timeout_s: float = CONTEXT_SINGLE_FLIGHT_TIMEOUT_S,
        patch_timeout_s: float = PATCH_SINGLE_FLIGHT_TIMEOUT_S,
        request_timeout_s: float = REQUEST_TIMEOUT_S,
    ) -> None:
        if context_timeout_s <= 0 or patch_timeout_s <= 0:
            raise ValueError("single-flight timeouts must be positive")
        if request_timeout_s <= 0:
            raise ValueError("request timeout must be positive")
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subs: set[Subscription] = set()
        self._target = target
        self._update_device_info = None
        self.updates = UpdateService(self)
        # Unsupported until server.run() configures its state directory.
        self.boot_logo = BootLogoService(self)
        # Unsupported without nmcli and root's bosun-wifi helper.
        self.wifi = WifiService(self)
        # server.run() attaches the Bluetooth front-end when it serves Bluetooth.
        self.bluetooth = None
        # What Stage's radio icons showed in the last frame (see _radios_key),
        # and the timer that ends the pairing badge.
        self._radios_shown: tuple = (None, None)
        # App and browser Stage sessions that reached the hub through the Pi's
        # Wi-Fi (server.py tells, from their local address), like Bluetooth's.
        self._wifi_clients = 0
        self._pairing_timer: Optional[asyncio.TimerHandle] = None
        self._notice_seq = 0
        self._shortcut_tasks: set[asyncio.Task] = set()
        self.link = UpstreamLink(
            target=target,
            on_line=self._on_upstream_line,
            on_state=self._on_upstream_state,
        )
        # Complete PATCH replies are immutable JSON snapshots.  Keeping them
        # here removes the slow Captain CDC round-trip when Stage revisits a
        # rig.  Access happens only on the asyncio thread (link callbacks are
        # posted through _post), so no lock is required.
        self._patch_cache: dict[tuple[str, int, int], dict] = {}
        self._patch_flights: dict[tuple[str, int, int], _PatchFlight] = {}
        self._patch_flight_ids: dict[str, _PatchFlight] = {}
        self._patch_flight_seq = 0
        self._patch_id_prefix = _PATCH_ID_STEM + secrets.token_hex(8) + "_"
        self._patch_timeout_s = patch_timeout_s
        # A GET_CONTEXT response is a point-in-time snapshot and cannot be
        # cached across rig/effect changes.  It *can*, however, satisfy every
        # request which arrived while that same snapshot was being streamed.
        # Waiter tuples retain whether ``id`` was absent versus explicitly
        # null so the downstream wire response preserves the request exactly.
        self._context_waiters: list[tuple[Subscription, bool, object]] = []
        self._context_next_waiters: list[tuple[Subscription, bool, object]] = []
        self._context_flight_id: Optional[str] = None
        self._context_flight_sealed = False
        self._context_flight_seq = 0
        self._context_id_prefix = _CONTEXT_ID_STEM + secrets.token_hex(8) + "_"
        self._context_timeout_s = context_timeout_s
        self._context_timeout_handle: Optional[asyncio.TimerHandle] = None
        # Ordinary ids are client-local.  Always replace them on the shared
        # upstream link, otherwise two TCP/WS clients using e.g. ``id: 1``
        # both see and may accept the same reply.  The reverse index makes a
        # subscriber close bounded by its own in-flight limit.
        self._request_pending: dict[str, _RequestPending] = {}
        self._request_ids_by_sub: dict[Subscription, set[str]] = {}
        self._request_seq = 0
        self._request_id_prefix = _REQUEST_ID_STEM + secrets.token_hex(8) + "_"
        self._request_timeout_s = request_timeout_s
        # Reads in this set have reached (or may already have reached) the
        # Captain and still wait for their reply there.  This is intentionally
        # independent of downstream waiter state: closing a browser or timing
        # out its promise does not withdraw a request which is already queued
        # on the Captain.
        self._upstream_reads: set[str] = set()
        # The Captain's screensaver for Stage's HUB frames: {"effect": ...}
        # while it is on, None while it is off, unsupported or the link is
        # down. Only the reply to the hub's latest GET_SCREENSAVER counts.
        self._screensaver: Optional[dict] = None
        self._screensaver_query: Optional[str] = None
        self._screensaver_seq = 0
        self._screensaver_id_prefix = (
            _SCREENSAVER_ID_STEM + secrets.token_hex(8) + "_"
        )

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.boot_logo.start()
        self.wifi.start()
        self.updates.start()
        self.link.start()

    def stop(self) -> None:
        self.updates.stop()
        self.wifi.stop()
        if self._pairing_timer is not None:
            self._pairing_timer.cancel()
            self._pairing_timer = None
        for task in list(self._shortcut_tasks):
            task.cancel()
        self._clear_all_context_waiters()
        self._clear_all_patch_waiters()
        self._clear_all_requests()
        self._upstream_reads.clear()
        self.link.stop()
        for sub in list(self._subs):
            sub.close()

    def _restart_update_link(self) -> None:
        self._update_device_info = None
        self.link = UpstreamLink(target=self._target, on_line=self._on_upstream_line,
                                 on_state=self._on_upstream_state)
        self.link.start()

    # -- subscribers ----------------------------------------------------

    def subscribe(self, want_status: bool = False) -> Subscription:
        sub = Subscription(self, want_status)
        self._subs.add(sub)
        if want_status:
            sub._offer(self._status_line(self.link.connected))
        return sub

    def _remove(self, sub: Subscription) -> None:
        self._subs.discard(sub)
        if self._context_waiters:
            self._context_waiters = [
                waiter for waiter in self._context_waiters if waiter[0] is not sub
            ]
        if self._context_next_waiters:
            self._context_next_waiters = [
                waiter for waiter in self._context_next_waiters
                if waiter[0] is not sub
            ]
        for flight in self._patch_flights.values():
            if flight.waiters:
                flight.waiters = [
                    waiter for waiter in flight.waiters if waiter[0] is not sub
                ]
            if flight.next_waiters:
                flight.next_waiters = [
                    waiter for waiter in flight.next_waiters
                    if waiter[0] is not sub
                ]
        self._clear_subscriber_requests(sub)

    # -- upstream callbacks (called from the link thread) --------------

    def _post(self, fn, *args) -> None:
        """Hand work to the asyncio loop from the link thread, tolerating a
        loop that is shutting down."""
        if self._loop is None:
            return
        try:
            self._loop.call_soon_threadsafe(fn, *args)
        except RuntimeError:
            pass  # loop closed during shutdown

    def _on_upstream_line(self, line: str) -> None:
        self._post(self._dispatch, line)

    def _on_upstream_state(self, up: bool, detail: str) -> None:
        log.info("upstream link %s (%s)", "up" if up else "down", detail)
        # Build the frame on the loop: a line made here could carry update
        # progress that the loop has already replaced or ended.
        self._post(self._link_state, up)

    def _link_state(self, up: bool) -> None:
        # A lost Captain shows no screensaver, and a new session's is unknown
        # until the Captain answers: off until then.
        self._screensaver = None
        self._screensaver_query = None
        self._dispatch_status(self._status_line(up))
        if up:
            self._query_screensaver()

    # -- the Captain's screensaver, for Stage --------------------------

    def _query_screensaver(self) -> None:
        self._screensaver_seq += 1
        query_id = f"{self._screensaver_id_prefix}{self._screensaver_seq}"
        if self.link.send(json.dumps(
            {"type": "GET_SCREENSAVER", "id": query_id}, separators=(",", ":")
        )):
            self._screensaver_query = query_id

    def _consume_screensaver_reply(self, msg: dict) -> bool:
        """Apply the reply to the hub's own GET_SCREENSAVER, never relayed.

        Firmware without a screensaver answers ERROR (``unknown_type``); any
        reply other than SCREENSAVER therefore means off.
        """
        response_id = msg.get("id")
        if not (
            isinstance(response_id, str)
            and response_id.startswith(self._screensaver_id_prefix)
        ):
            return False
        if response_id != self._screensaver_query:
            log.debug("dropping stale GET_SCREENSAVER reply %s", response_id)
            return True
        self._screensaver_query = None
        if msg.get("type") == "SCREENSAVER":
            self._set_screensaver(msg)
        else:
            self._set_screensaver({"active": False})
        return True

    def _set_screensaver(self, msg: dict) -> None:
        active = msg.get("active")
        if not isinstance(active, bool):
            log.debug("ignoring malformed SCREENSAVER %r", msg)
            return
        effect = msg.get("effect")
        state = None
        if active:
            state = {"effect": effect} if isinstance(effect, str) else {}
        if state != self._screensaver:
            self._screensaver = state
            self._resend_status()

    # -- the Pi's radios, for Stage's status icons ---------------------

    def attach_bluetooth(self, front) -> None:
        """Serve Bluetooth through ``front`` (bluetooth.py): the Captain's
        pairing shortcut reopens its window and Stage shows its state."""
        self.bluetooth = front
        front.on_change = self.radios_changed
        self.radios_changed()

    def _bluetooth_status(self) -> Optional[dict]:
        front = self.bluetooth
        if front is None or not front.ready.is_set():
            return None
        return {"pairing": front.window.remaining(), "clients": front.client_count()}

    def _wifi_status(self) -> Optional[dict]:
        wifi = self.wifi.live
        return {**wifi, "clients": self._wifi_clients} if wifi else None

    def _radios(self) -> dict:
        """Both radios as Stage shows them, None for one that is not up."""
        return {"bluetooth": self._bluetooth_status(), "wifi": self._wifi_status()}

    def wifi_client(self, joined: bool) -> None:
        """A session arrived through (or left) the Pi's Wi-Fi: Stage marks the
        Wi-Fi icon as in use while any is connected, as it does Bluetooth's."""
        self._wifi_clients = self._wifi_clients + 1 if joined else max(0, self._wifi_clients - 1)
        self.radios_changed()

    def _radios_key(self) -> tuple:
        """What Stage shows, without the countdown: a pairing window by its end,
        so reopening it while it is open counts as a change too."""
        front = self.bluetooth
        bluetooth = None
        if front is not None and front.ready.is_set():
            window = front.window
            bluetooth = (window.deadline if window.is_open() else None, front.client_count())
        return bluetooth, self._wifi_status()

    def radios_changed(self) -> None:
        """Bluetooth or Wi-Fi may have changed: re-send Stage's frame if they did."""
        self._arm_pairing_timer()
        key = self._radios_key()
        if key == self._radios_shown:
            return
        self._radios_shown = key
        self._resend_status()

    def _arm_pairing_timer(self) -> None:
        """Check again when the pairing window ends; BlueZ closes it by itself."""
        if self._pairing_timer is not None:
            self._pairing_timer.cancel()
            self._pairing_timer = None
        front = self.bluetooth
        if front is None or not front.ready.is_set() or not front.window.is_open():
            return
        loop = self._loop
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return
        # remaining() rounds up: the window has ended when this runs.
        self._pairing_timer = loop.call_later(front.window.remaining() + 0.05, self.radios_changed)

    # -- reads still queued on the Captain -----------------------------

    def _track_read(self, private_id: str, kind: str) -> None:
        """Follow a read until the Captain answers it or the session ends.

        A client timeout or disconnect does not withdraw a request already
        queued on the Captain, so neither event ends the tracking.
        """
        if kind in _TRACKED_READS:
            self._upstream_reads.add(private_id)

    def _read_done(self, private_id: Optional[str]) -> None:
        if private_id is not None:
            self._upstream_reads.discard(private_id)

    @staticmethod
    def _patch_key(msg: dict) -> Optional[tuple[str, int, int]]:
        bank, slot = msg.get("bank"), msg.get("slot")
        if (not isinstance(bank, int) or isinstance(bank, bool)
                or not isinstance(slot, int) or isinstance(slot, bool)):
            return None
        profile = msg.get("profile", "")
        if profile is None:
            profile = ""
        if not isinstance(profile, str):
            return None
        return profile, bank, slot

    @classmethod
    def _canonical_patch_key(cls, msg: dict) -> Optional[tuple[str, int, int]]:
        if any(
            key not in {"type", "id", "profile", "bank", "slot"}
            for key in msg
        ):
            return None
        return cls._patch_key(msg)

    def _send(self, sub: Subscription, line: str) -> None:
        """Coalesce GET_CONTEXT, serve cached GET_PATCH, forward the rest.

        Invalidations happen *before* forwarding a mutation.  A failed write
        therefore merely causes one extra read later, while never exposing a
        stale patch.  ACK handling isn't needed for cache correctness.
        """
        try:
            msg = json.loads(line)
        except (TypeError, ValueError):
            if self.updates.maintenance:
                return
            self.link.send(line)
            return
        if not isinstance(msg, dict):
            if self.updates.maintenance:
                return
            self.link.send(line)
            return

        kind = msg.get("type")
        if self.updates.handle(sub, msg):
            return
        if kind == "HUB_INFO":
            # The hub release and self-update support, for Desktop's Pi update,
            # and the Pi's radios for Stage in the app (no status frames there).
            self._offer_correlated(sub, "id" in msg, msg.get("id"),
                                   {**self.updates.hub_info(), **self._radios()})
            return
        # Pi-local like the update jobs: never forwarded, so maintenance cannot block it.
        if self.boot_logo.handle(sub, msg):
            return
        if self.wifi.handle(sub, msg):
            return
        if kind == "PING" and self.updates.allows_local_ping():
            self._offer_correlated(sub, "id" in msg, msg.get("id"), {"type": "ACK"})
            return
        if self.updates.maintenance:
            response = {"type": "ERROR", "error": "maintenance_busy", "of": kind}
            self._offer_correlated(sub, "id" in msg, msg.get("id"), response)
            return
        if not isinstance(kind, str):
            self.link.send(line)
            return
        if kind == "GET_CONTEXT" and self._queue_context_request(sub, msg):
            return

        if kind in _CONTEXT_BARRIER_TYPES:
            self._seal_context_flight()

        if kind == "GET_PATCH" and self._queue_patch_request(sub, msg):
            return

        self._prepare_patch_mutation(kind, msg)

        # A non-canonical GET_CONTEXT/GET_PATCH must not be coalesced under
        # selectors we do not understand, but it still gets a private id so
        # the hub can follow it until the Captain answers.
        if self._queue_request(sub, msg):
            return

        accepted = self.link.send(line)
        if accepted is False and kind in _PATCH_ORDERED_MUTATIONS:
            self._offer_correlated(
                sub, "id" in msg, msg.get("id"),
                {"type": "ERROR",
                 "error": "link_down" if not self.link.connected else "link_busy",
                 "of": kind},
            )

    # -- generic per-subscriber request correlation --------------------

    def _queue_request(self, sub: Subscription, msg: dict) -> bool:
        """Privatise an ordinary request id before sharing the upstream.

        Ordinary requests without an id retain the historical transparent
        broadcast semantics. Tracked reads are the exception: they get a
        private upstream id even when the caller omitted one, so the hub can
        follow them until the Captain answers; their reply is broadcast again
        with that private id removed. Canonical GET_CONTEXT/GET_PATCH requests have
        already returned through their specialised paths before this method.
        """
        kind = msg["type"]
        has_id = "id" in msg
        if not has_id and kind not in _TRACKED_READS:
            return False
        if sub not in self._subs:
            return True  # late send from a socket which has already closed

        request_id = msg.get("id")
        if not self.link.connected:
            self._offer_correlated(
                sub, has_id, request_id,
                {"type": "ERROR", "error": "link_down", "of": kind},
            )
            return True

        subscriber_ids = self._request_ids_by_sub.get(sub)
        subscriber_count = len(subscriber_ids) if subscriber_ids else 0
        if (len(self._request_pending) >= REQUESTS_MAX
                or subscriber_count >= REQUESTS_PER_SUB_MAX):
            self._offer_correlated(
                sub, has_id, request_id,
                {"type": "ERROR", "error": "request_busy", "of": kind},
            )
            return True

        self._request_seq += 1
        private_id = f"{self._request_id_prefix}{self._request_seq}"
        self._track_read(private_id, kind)

        pending = _RequestPending(
            sub, has_id, request_id, kind, broadcast=not has_id,
        )
        self._request_pending[private_id] = pending
        if subscriber_ids is None:
            subscriber_ids = set()
            self._request_ids_by_sub[sub] = subscriber_ids
        subscriber_ids.add(private_id)

        loop = self._loop
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
        if loop is not None:
            pending.timeout_handle = loop.call_later(
                self._request_timeout_s, self._request_timed_out, private_id,
            )

        upstream = dict(msg)
        upstream["id"] = private_id
        accepted = self.link.send(json.dumps(upstream, separators=(",", ":")))
        if accepted is False:
            self._take_request(private_id)
            self._read_done(private_id)
            self._offer_correlated(
                sub, has_id, request_id,
                {"type": "ERROR",
                 "error": "link_down" if not self.link.connected else "link_busy",
                 "of": kind},
            )
        return True

    def _take_request(self, private_id: str) -> Optional[_RequestPending]:
        pending = self._request_pending.pop(private_id, None)
        if pending is None:
            return None
        if pending.timeout_handle is not None:
            pending.timeout_handle.cancel()
            pending.timeout_handle = None
        if pending.sub is not None:
            subscriber_ids = self._request_ids_by_sub.get(pending.sub)
            if subscriber_ids is not None:
                subscriber_ids.discard(private_id)
                if not subscriber_ids:
                    self._request_ids_by_sub.pop(pending.sub, None)
        return pending

    def _deliver_request_reply(self, pending: _RequestPending, msg: dict) -> None:
        if pending.broadcast:
            for sub in self._subs:
                self._offer_correlated(
                    sub, pending.has_id, pending.request_id, msg,
                )
        elif pending.sub is not None and pending.sub in self._subs:
            self._offer_correlated(
                pending.sub, pending.has_id, pending.request_id, msg,
            )

    def _request_timed_out(self, private_id: str) -> None:
        pending = self._take_request(private_id)
        if pending is None:
            return
        log.warning(
            "%s request %s timed out", pending.kind, private_id,
        )
        self._deliver_request_reply(
            pending,
            {"type": "ERROR", "error": "request_timeout", "of": pending.kind},
        )

    def _clear_subscriber_requests(self, sub: Subscription) -> None:
        for private_id in list(self._request_ids_by_sub.pop(sub, ())):
            pending = self._request_pending.get(private_id)
            if pending is not None and pending.broadcast:
                # An accepted idless request belongs to the broadcast stream,
                # not to the socket which happened to issue it. Detach its
                # fairness owner but retain correlation and tracking so a late
                # physical reply still reaches the remaining subscribers.
                pending.sub = None
            else:
                self._take_request(private_id)

    def _clear_all_requests(self) -> list[_RequestPending]:
        pending: list[_RequestPending] = []
        for private_id in list(self._request_pending):
            item = self._take_request(private_id)
            if item is not None:
                pending.append(item)
        return pending

    def _fail_all_requests(self, error: str) -> None:
        for pending in self._clear_all_requests():
            self._deliver_request_reply(
                pending,
                {"type": "ERROR", "error": error, "of": pending.kind},
            )

    def _consume_request_reply(self, msg: dict) -> bool:
        response_id = msg.get("id")
        if not (
            isinstance(response_id, str)
            and response_id.startswith(self._request_id_prefix)
        ):
            return False

        # Release even if the downstream waiter timed out/closed and its
        # correlation record is already gone.  The late reply is the first
        # proof that the Captain has finished this request.
        self._read_done(response_id)
        pending = self._take_request(response_id)
        if pending is None:
            # Never leak a late reply containing a hub-private id to clients.
            log.debug("dropping stale ordinary request reply %s", response_id)
            return True
        self._deliver_request_reply(pending, msg)
        return True

    # -- GET_PATCH keyed single flight + cache --------------------------

    @staticmethod
    def _patch_location(msg: dict) -> Optional[tuple[int, int]]:
        bank, slot = msg.get("bank"), msg.get("slot")
        if (not isinstance(bank, int) or isinstance(bank, bool)
                or not isinstance(slot, int) or isinstance(slot, bool)):
            return None
        return bank, slot

    def _patch_waiter_counts(self, sub: Subscription) -> tuple[int, int]:
        total = 0
        per_subscriber = 0
        for flight in self._patch_flights.values():
            total += len(flight.waiters) + len(flight.next_waiters)
            per_subscriber += sum(w[0] is sub for w in flight.waiters)
            per_subscriber += sum(w[0] is sub for w in flight.next_waiters)
        return total, per_subscriber

    def _queue_patch_request(self, sub: Subscription, msg: dict) -> bool:
        """Serve, join or start a canonical keyed GET_PATCH request.

        Unknown future fields and structurally invalid selectors return false
        for transparent pass-through; they must not be merged under semantics
        the current hub does not understand.
        """
        key = self._canonical_patch_key(msg)
        if key is None:
            return False
        has_id = "id" in msg
        request_id = msg.get("id")
        if sub not in self._subs:
            return True

        if not self.link.connected:
            self._offer_correlated(
                sub, has_id, request_id,
                {"type": "ERROR", "error": "link_down", "of": "GET_PATCH"},
            )
            return True
        cached = self._patch_cache.get(key)
        if cached is not None:
            self._offer_correlated(sub, has_id, request_id, cached)
            return True

        total, per_subscriber = self._patch_waiter_counts(sub)
        if (total >= PATCH_WAITERS_MAX
                or per_subscriber >= PATCH_WAITERS_PER_SUB_MAX):
            self._offer_correlated(
                sub, has_id, request_id,
                {"type": "ERROR", "error": "patch_busy", "of": "GET_PATCH"},
            )
            return True

        waiter = (sub, has_id, request_id)
        flight = self._patch_flights.get(key)
        if flight is not None:
            if flight.sealed:
                flight.next_waiters.append(waiter)
            else:
                flight.waiters.append(waiter)
            return True
        flight = _PatchFlight(key)
        flight.waiters.append(waiter)
        self._patch_flights[key] = flight
        self._start_patch_flight(flight)
        return True

    def _start_patch_flight(self, flight: _PatchFlight) -> None:
        if flight.flight_id is not None or not flight.waiters:
            return
        self._patch_flight_seq += 1
        flight_id = f"{self._patch_id_prefix}{self._patch_flight_seq}"
        flight.flight_id = flight_id
        flight.sealed = False
        self._track_read(flight_id, "GET_PATCH")
        self._patch_flight_ids[flight_id] = flight
        loop = self._loop
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
        if loop is not None:
            flight.timeout_handle = loop.call_later(
                self._patch_timeout_s, self._patch_timed_out,
                flight.key, flight_id,
            )

        profile, bank, slot = flight.key
        request = {
            "type": "GET_PATCH", "id": flight_id,
            "bank": bank, "slot": slot,
        }
        if profile:
            request["profile"] = profile
        accepted = self.link.send(json.dumps(request, separators=(",", ":")))
        if accepted is False:
            self._fail_patch_flight(
                flight, "link_down" if not self.link.connected else "link_busy"
            )

    def _patch_timed_out(
        self, key: tuple[str, int, int], flight_id: str
    ) -> None:
        flight = self._patch_flights.get(key)
        if flight is None or flight.flight_id != flight_id:
            return
        log.warning(
            "GET_PATCH single flight %s key=%r timed out with %d waiter(s)",
            flight_id, key, len(flight.waiters),
        )
        # The client deadline cannot withdraw the request already queued on
        # the Captain. Keep tracking it until late reply/link-down.
        self._fail_patch_flight(
            flight, "patch_timeout", stop_tracking=False,
        )

    def _take_patch_generation(
        self, flight: _PatchFlight, *, stop_tracking: bool = True
    ) -> list[tuple[Subscription, bool, object]]:
        handle = flight.timeout_handle
        flight.timeout_handle = None
        if handle is not None:
            handle.cancel()
        flight_id = flight.flight_id
        if flight_id is not None:
            self._patch_flight_ids.pop(flight_id, None)
            if stop_tracking:
                self._read_done(flight_id)
        waiters = flight.waiters
        flight.waiters = []
        flight.flight_id = None
        flight.sealed = False
        return waiters

    def _finish_patch_flight(
        self,
        flight: _PatchFlight,
        response: dict,
        *,
        stop_tracking: bool = True,
    ) -> None:
        waiters = self._take_patch_generation(
            flight, stop_tracking=stop_tracking,
        )
        for sub, has_id, request_id in waiters:
            if sub in self._subs:
                self._offer_correlated(sub, has_id, request_id, response)
        if flight.next_waiters:
            flight.waiters = flight.next_waiters
            flight.next_waiters = []
            self._start_patch_flight(flight)
        elif self._patch_flights.get(flight.key) is flight:
            self._patch_flights.pop(flight.key, None)

    def _fail_patch_flight(
        self,
        flight: _PatchFlight,
        error: str,
        *,
        stop_tracking: bool = True,
    ) -> None:
        self._finish_patch_flight(
            flight,
            {"type": "ERROR", "error": error, "of": "GET_PATCH"},
            stop_tracking=stop_tracking,
        )

    def _clear_all_patch_waiters(
        self,
    ) -> list[tuple[Subscription, bool, object]]:
        waiters: list[tuple[Subscription, bool, object]] = []
        for flight in self._patch_flights.values():
            handle = flight.timeout_handle
            if handle is not None:
                handle.cancel()
            waiters.extend(flight.waiters)
            waiters.extend(flight.next_waiters)
        self._patch_flights = {}
        self._patch_flight_ids = {}
        return waiters

    def _fail_all_patch_waiters(self, error: str) -> None:
        if not self._patch_flights:
            return
        waiters = self._clear_all_patch_waiters()
        response = {"type": "ERROR", "error": error, "of": "GET_PATCH"}
        for sub, has_id, request_id in waiters:
            if sub in self._subs:
                self._offer_correlated(sub, has_id, request_id, response)

    def _seal_patch_location(self, location: tuple[int, int]) -> None:
        for key, flight in self._patch_flights.items():
            if key[1:] == location and flight.flight_id is not None:
                flight.sealed = True

    def _seal_all_patch_flights(self) -> None:
        for flight in self._patch_flights.values():
            if flight.flight_id is not None:
                flight.sealed = True

    def _invalidate_patch_location(self, location: tuple[int, int]) -> None:
        for key in [key for key in self._patch_cache if key[1:] == location]:
            self._patch_cache.pop(key, None)

    def _prepare_patch_mutation(self, kind: object, msg: dict) -> None:
        if kind in _PATCH_LOCATION_MUTATIONS:
            location = self._patch_location(msg)
            if location is None:
                self._patch_cache.clear()
                self._seal_all_patch_flights()
            else:
                # Active-profile and explicit-profile keys can alias the same
                # on-disk patch, so conservatively invalidate/seal every
                # profile variant at this bank/slot.
                self._invalidate_patch_location(location)
                self._seal_patch_location(location)
        elif kind == "SWITCH_PATCH":
            location = self._patch_location(msg)
            if location is None:
                self._seal_all_patch_flights()
            else:
                self._seal_patch_location(location)
        elif kind in _PATCH_RESET_MUTATIONS:
            self._patch_cache.clear()
            self._seal_all_patch_flights()

    def _consume_patch_reply(self, msg: dict) -> bool:
        response_id = msg.get("id")
        if not (
            isinstance(response_id, str)
            and response_id.startswith(self._patch_id_prefix)
        ):
            return False
        # A timed-out generation no longer has a _PatchFlight entry, but its
        # eventual private reply still proves that the Captain has finished it.
        self._read_done(response_id)
        flight = self._patch_flight_ids.get(response_id)
        if flight is None:
            log.debug("dropping stale GET_PATCH reply %s", response_id)
            return True

        kind = msg.get("type")
        response_key = self._patch_key(msg) if kind == "PATCH" else None
        if kind == "PATCH" and (
            not isinstance(msg.get("patch"), dict)
            or msg.get("partial") is True
            or response_key != flight.key
        ):
            log.warning("malformed/mismatched reply for GET_PATCH flight %s", response_id)
            self._fail_patch_flight(flight, "patch_protocol")
        elif kind == "PATCH":
            if not flight.sealed:
                snapshot = dict(msg)
                snapshot.pop("id", None)
                self._patch_cache[flight.key] = snapshot
            self._finish_patch_flight(flight, msg)
        elif kind == "ERROR":
            self._finish_patch_flight(flight, msg)
        else:
            log.warning(
                "unexpected %r reply for GET_PATCH flight %s", kind, response_id
            )
            self._fail_patch_flight(flight, "patch_protocol")
        return True

    # -- GET_CONTEXT single flight --------------------------------------

    def _queue_context_request(self, sub: Subscription, msg: dict) -> bool:
        """Join or start the current context snapshot.

        Only the current canonical request shape (``type`` plus optional
        ``id``) is coalesced.  A future protocol revision with selector fields
        keeps transparent pass-through semantics rather than being incorrectly
        merged with a request for a different snapshot.
        """
        if any(key not in {"type", "id"} for key in msg):
            return False

        has_id = "id" in msg
        request_id = msg.get("id")
        if sub not in self._subs:
            return True  # ignore a late send from an already closed socket
        if not self.link.connected:
            self._offer_correlated(
                sub,
                has_id,
                request_id,
                {"type": "ERROR", "error": "link_down", "of": "GET_CONTEXT"},
            )
            return True

        waiter_count = len(self._context_waiters) + len(self._context_next_waiters)
        per_subscriber = (
            sum(waiter[0] is sub for waiter in self._context_waiters)
            + sum(waiter[0] is sub for waiter in self._context_next_waiters)
        )
        if (waiter_count >= CONTEXT_WAITERS_MAX
                or per_subscriber >= CONTEXT_WAITERS_PER_SUB_MAX):
            self._offer_correlated(
                sub,
                has_id,
                request_id,
                {"type": "ERROR", "error": "context_busy", "of": "GET_CONTEXT"},
            )
            return True

        waiter = (sub, has_id, request_id)
        if self._context_flight_id is not None:
            if self._context_flight_sealed:
                self._context_next_waiters.append(waiter)
            else:
                self._context_waiters.append(waiter)
            return True

        self._context_waiters.append(waiter)
        self._start_context_flight()
        return True

    def _start_context_flight(self) -> None:
        if self._context_flight_id is not None or not self._context_waiters:
            return
        self._context_flight_seq += 1
        flight_id = f"{self._context_id_prefix}{self._context_flight_seq}"
        self._context_flight_id = flight_id
        self._context_flight_sealed = False
        self._track_read(flight_id, "GET_CONTEXT")

        # The only coalesced request shape is canonical, so no request-owned
        # fields can be lost here.
        self._arm_context_timeout(flight_id)
        accepted = self.link.send(json.dumps(
            {"type": "GET_CONTEXT", "id": flight_id}, separators=(",", ":")
        ))
        if accepted is False:
            self._fail_context_flight(
                "link_down" if not self.link.connected else "link_busy"
            )

    def _seal_context_flight(self) -> None:
        if self._context_flight_id is not None:
            self._context_flight_sealed = True

    def _arm_context_timeout(self, flight_id: str) -> None:
        loop = self._loop
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                # Production calls start() from a running event loop.  This
                # fallback keeps synchronous construction/tests harmless.
                return
        self._context_timeout_handle = loop.call_later(
            self._context_timeout_s, self._context_timed_out, flight_id
        )

    def _context_timed_out(self, flight_id: str) -> None:
        if flight_id != self._context_flight_id:
            return  # timer from a completed/aborted older generation
        log.warning(
            "GET_CONTEXT single flight %s timed out with %d waiter(s)",
            flight_id,
            len(self._context_waiters),
        )
        # A downstream snapshot timeout does not withdraw the request queued on
        # the Captain. Tracking continues until late reply/down.
        self._fail_context_flight(
            "context_timeout", stop_tracking=False,
        )

    def _take_context_flight(
        self,
        *,
        stop_tracking: bool = True,
    ) -> list[tuple[Subscription, bool, object]]:
        handle = self._context_timeout_handle
        self._context_timeout_handle = None
        if handle is not None:
            handle.cancel()
        waiters = self._context_waiters
        self._context_waiters = []
        if stop_tracking:
            self._read_done(self._context_flight_id)
        self._context_flight_id = None
        self._context_flight_sealed = False
        return waiters


    def _clear_all_context_waiters(
        self,
    ) -> list[tuple[Subscription, bool, object]]:
        waiters = self._take_context_flight()
        waiters.extend(self._context_next_waiters)
        self._context_next_waiters = []
        return waiters

    @staticmethod
    def _offer_correlated(
        sub: Subscription,
        has_id: bool,
        request_id: object,
        response: dict,
    ) -> None:
        correlated = dict(response)
        if has_id:
            correlated["id"] = request_id
        else:
            correlated.pop("id", None)
        sub._offer(json.dumps(correlated, separators=(",", ":")))

    def _finish_context_flight(
        self,
        response: dict,
        *,
        stop_tracking: bool = True,
    ) -> None:
        waiters = self._take_context_flight(
            stop_tracking=stop_tracking,
        )
        for sub, has_id, request_id in waiters:
            if sub in self._subs:  # subscriber may have closed mid-stream
                self._offer_correlated(sub, has_id, request_id, response)
        if self._context_next_waiters:
            self._context_waiters = self._context_next_waiters
            self._context_next_waiters = []
            self._start_context_flight()

    def _fail_context_flight(
        self, error: str, *, stop_tracking: bool = True
    ) -> None:
        if self._context_flight_id is None:
            return
        self._finish_context_flight(
            {"type": "ERROR", "error": error, "of": "GET_CONTEXT"},
            stop_tracking=stop_tracking,
        )

    def _fail_all_context_waiters(self, error: str) -> None:
        if self._context_flight_id is None and not self._context_next_waiters:
            return
        waiters = self._clear_all_context_waiters()
        response = {"type": "ERROR", "error": error, "of": "GET_CONTEXT"}
        for sub, has_id, request_id in waiters:
            if sub in self._subs:
                self._offer_correlated(sub, has_id, request_id, response)

    def _consume_context_reply(self, msg: dict) -> bool:
        """Consume replies in the hub-private context id namespace.

        Returning true prevents both an active private id and a late reply
        from an expired generation leaking to unrelated raw/WS clients.
        Ordinary CONTEXT pushes, including ones without an id, return false
        and keep the normal broadcast path.
        """
        response_id = msg.get("id")
        if not (
            isinstance(response_id, str)
            and response_id.startswith(self._context_id_prefix)
        ):
            return False

        # Also releases a timed-out/stale generation no longer represented by
        # _context_flight_id; private ids never belong to downstream clients.
        self._read_done(response_id)
        if response_id != self._context_flight_id:
            log.debug("dropping stale GET_CONTEXT reply %s", response_id)
            return True

        kind = msg.get("type")
        if kind == "CONTEXT" and (
            not isinstance(msg.get("context"), dict) or msg.get("partial") is True
        ):
            log.warning("malformed/partial reply for GET_CONTEXT flight %s", response_id)
            self._fail_context_flight("context_protocol")
        elif kind in {"CONTEXT", "ERROR"}:
            self._finish_context_flight(msg)
        else:
            # The random per-Hub namespace makes this unambiguously a reply
            # to our request, even if a broken/upgraded firmware returns an
            # unexpected type.  Fail now instead of leaking the private id
            # and pinning every waiter until the long safety timeout.
            log.warning(
                "unexpected %r reply for GET_CONTEXT flight %s", kind, response_id
            )
            self._fail_context_flight("context_protocol")
        return True

    def _dispatch(self, line: str) -> None:
        try:
            msg = json.loads(line)
        except (TypeError, ValueError):
            msg = None
        if isinstance(msg, dict) and msg.get("type") == "DEVICE_INFO":
            self._update_device_info = dict(msg)
        if isinstance(msg, dict) and self._consume_screensaver_reply(msg):
            return
        if isinstance(msg, dict) and msg.get("type") == "SCREENSAVER":
            # Unsolicited events and the replies to a client's own
            # GET_SCREENSAVER both describe the Captain's screen right now.
            self._set_screensaver(msg)
        if isinstance(msg, dict) and self._consume_context_reply(msg):
            return
        if isinstance(msg, dict) and self._consume_patch_reply(msg):
            return
        if isinstance(msg, dict) and self._consume_request_reply(msg):
            return
        if isinstance(msg, dict) and (
            msg.get("type") == "CONTEXT"
            or (msg.get("type") == "EVENT"
                and msg.get("event") in _CONTEXT_BARRIER_EVENTS)
        ):
            self._seal_context_flight()
        if (isinstance(msg, dict) and msg.get("type") == "EVENT"
                and msg.get("event") == "patch_switched"):
            location = self._patch_location(msg)
            if location is not None:
                self._seal_patch_location(location)
        for sub in self._subs:
            sub._offer(line)
        if (isinstance(msg, dict) and msg.get("type") == "EVENT"
                and msg.get("event") == "shortcut"):
            self._on_shortcut(msg.get("shortcut"))

    # -- the Captain's footswitch shortcuts -----------------------------

    def _on_shortcut(self, name: object) -> None:
        if name == "bluetooth_pairing":
            task = asyncio.get_running_loop().create_task(self._pairing_shortcut())
            self._shortcut_tasks.add(task)
            task.add_done_callback(self._shortcut_tasks.discard)
        elif name == "wifi_toggle":
            outcome = self.wifi.toggle_for_shortcut(self._wifi_toggled)
            if outcome is not None:
                log.info("Captain shortcut wifi_toggle: Wi-Fi %s", outcome)
                self._show_notice(NOTICE_WIFI_BUSY if outcome == "busy" else NOTICE_WIFI_ERROR, 3)
            else:
                # Until the result replaces it (the helper's own timeout is longer).
                self._show_notice(NOTICE_WIFI_SWITCHING, 10)
        else:
            log.debug("ignoring unknown Captain shortcut %r", name)

    async def _pairing_shortcut(self) -> None:
        front = self.bluetooth
        if front is None or not front.ready.is_set():
            log.info("Captain shortcut bluetooth_pairing: Bluetooth is not ready")
            self._show_notice(NOTICE_NO_BLUETOOTH, 3)
            return
        try:
            seconds = await front.reopen_pairing()
        except Exception as exc:  # noqa: BLE001 - the Captain shows it instead
            log.warning("Captain shortcut bluetooth_pairing: %s", exc)
            self._show_notice(NOTICE_NO_BLUETOOTH, 3)
            return
        finally:
            # Stage shows the window (re)opened, or closed again after a failure.
            self.radios_changed()
        if seconds <= 0:
            self._show_notice(NOTICE_PAIRING_DISABLED, 3)
        else:
            self._show_notice(pairing_notice(seconds), 4)

    def _wifi_toggled(self, status: dict) -> None:
        if status.get("error"):
            text = NOTICE_WIFI_ERROR
        else:
            text = NOTICE_WIFI_OFF if status.get("mode") == "off" else NOTICE_WIFI_ON
        log.info("Captain shortcut wifi_toggle: %s", text)
        self._show_notice(text, 3)

    def _show_notice(self, text: str, seconds: int) -> None:
        self._notice_seq += 1
        self.link.send(json.dumps(
            {"type": "SHOW_NOTICE", "id": f"{_NOTICE_ID_STEM}{self._notice_seq}",
             "text": text, "seconds": seconds},
            separators=(",", ":"),
        ))

    def _dispatch_status(self, line: str) -> None:
        try:
            if json.loads(line).get("link") == "down":
                self._update_device_info = None
                self._patch_cache.clear()
                # Fail each request under its original id.  Raw clients do
                # not receive HUB status frames, so this is also their only
                # immediate signal that an awaited snapshot cannot finish.
                self._fail_all_context_waiters("link_down")
                self._fail_all_patch_waiters("link_down")
                self._fail_all_requests("link_down")
                # Session teardown is the only cancellation barrier which
                # proves the Captain has discarded every queued request.
                self._upstream_reads.clear()
        except (AttributeError, TypeError, ValueError):
            pass
        for sub in self._subs:
            if sub._want_status:
                sub._offer(line)

    def _update_progress(self) -> None:
        """A new update step, or its end, for Stage; never a link transition."""
        self._resend_status()

    def _resend_status(self) -> None:
        line = self._status_line(self.link.connected)
        for sub in self._subs:
            if sub._want_status:
                sub._offer(line)

    def _status_line(self, up: bool) -> str:
        status = {"type": "HUB", "link": "up" if up else "down"}
        # Stage shows an "Updating" screen while an update or recovery job runs.
        if self.updates.progress is not None:
            status["update"] = self.updates.progress
        # And covers itself while the Captain's screensaver is on.
        if up and self._screensaver is not None:
            status["screensaver"] = self._screensaver
        # The Pi's Bluetooth and Wi-Fi icons, whatever the Captain does.
        status.update((name, radio) for name, radio in self._radios().items() if radio is not None)
        return json.dumps(status)
