"""Loopback-only strict-CSP Morning-After Viewer HTTP server with pull-only SSE.

Reuses sibling ../gp8th-flow-board-zlayer/web/{tokens.css, primitives.css, primitives.js} strictly read-only.
Never pushes full state over SSE — GET /events emits ONLY lightweight `control_available` digest notices;
tabs pull /api { action: "state.get" } themselves and verify SHA-256 via Web Crypto before rendering.
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import tempfile
import threading
from typing import Any, Dict, List, Optional

from .courts import run_all_18_courts
from .demo import DEFAULT_TASK_ID, inspect_proposal_view, open_custody
from .policy import FIXTURE_PRINCIPALS
from .publication import ContinuityCustody
from .records import canonical_json_bytes, parse_canonical_json_bytes, sha256_canonical
from .runner import execute_world_roundtrip

EXHIBIT_ROOT = Path(__file__).resolve().parent.parent
FLOW_BOARD_WEB = (EXHIBIT_ROOT.parent / "gp8th-flow-board-zlayer" / "web").resolve()

CSP_HEADER = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'; "
    "object-src 'none'"
)


class PullNoticeBroadcaster:
    """Thread-safe pull-only SSE broadcaster with clean sentinel shutdown."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: set[queue.Queue[Optional[dict]]] = set()

    def subscribe(self) -> queue.Queue[Optional[dict]]:
        q: queue.Queue[Optional[dict]] = queue.Queue(maxsize=32)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[Optional[dict]]) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, notice: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(notice)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(notice)
                except queue.Full:
                    pass

    def close_all(self) -> None:
        with self._lock:
            subs = list(self._subs)
            self._subs.clear()
        for q in subs:
            try:
                q.put_nowait(None)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(None)
                except Exception:
                    pass


class LoopbackServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, broadcaster: PullNoticeBroadcaster) -> None:
        self._broadcaster = broadcaster
        super().__init__(server_address, RequestHandlerClass)

    def server_close(self) -> None:
        self._broadcaster.close_all()
        super().server_close()


def _build_static_assets() -> Dict[str, tuple[str, bytes]]:
    specs = {
        "/": ("text/html; charset=utf-8", EXHIBIT_ROOT / "web" / "index.html"),
        "/index.html": ("text/html; charset=utf-8", EXHIBIT_ROOT / "web" / "index.html"),
        "/style.css": ("text/css; charset=utf-8", EXHIBIT_ROOT / "web" / "style.css"),
        "/app.js": ("application/javascript; charset=utf-8", EXHIBIT_ROOT / "web" / "app.js"),
        "/tokens.css": ("text/css; charset=utf-8", FLOW_BOARD_WEB / "tokens.css"),
        "/primitives.css": ("text/css; charset=utf-8", FLOW_BOARD_WEB / "primitives.css"),
        "/primitives.js": ("application/javascript; charset=utf-8", FLOW_BOARD_WEB / "primitives.js"),
    }
    missing = [str(p) for _, p in specs.values() if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing viewer assets: " + ", ".join(missing))
    return {route: (mime, path.read_bytes()) for route, (mime, path) in specs.items()}


class ViewerController:
    """Authoritative state projection over a cold-receiver custody store + court suite receipt."""

    def __init__(
        self,
        *,
        receiver_root: Path,
        suite_receipt: Dict[str, Any],
        assessment_basis: str = "imported-control-K1 / receiver-fixture-authority (live producer authority not contacted)",
    ) -> None:
        self.receiver_root = Path(receiver_root).resolve()
        self.custody: ContinuityCustody = open_custody(self.receiver_root, assessment_basis=assessment_basis)
        self.suite_receipt = suite_receipt
        self.state_seq = 1
        self.replay_counter = 0
        self.last_action_receipt: Optional[Dict[str, Any]] = None

    def _build_snapshot_core(self) -> Dict[str, Any]:
        cur = self.custody.read_current_control()
        task_pair = self.custody.read_latest_task_record(DEFAULT_TASK_ID)
        attempt_ids = (
            [a["attempt_id"] for a in task_pair[1]["attempts"]]
            if task_pair is not None
            else ["attempt-wick-b", "attempt-aster-a", "attempt-recompose-ab", "attempt-pocket-successor"]
        )
        # Put Wick's alternative first so the morning-after card opens on the losing proposal!
        ordered = []
        for pref in ("attempt-wick-b", "attempt-aster-a", "attempt-recompose-ab", "attempt-pocket-successor"):
            if pref in attempt_ids and pref not in ordered:
                ordered.append(pref)
        for aid in attempt_ids:
            if aid not in ordered:
                ordered.append(aid)

        views = {
            aid: inspect_proposal_view(self.custody, task_id=DEFAULT_TASK_ID, attempt_id=aid)
            for aid in ordered
        }
        return {
            "schema": "continuity-viewer-state.v1",
            "state_seq": self.state_seq,
            "task_id": DEFAULT_TASK_ID,
            "achieved_cold_grade": self.suite_receipt["achieved_cold_grade"],
            "assessment_basis": self.custody.assessment_basis,
            "current_control": {
                "control_oid": cur.control_oid,
                "label": cur.envelope["label"],
                "sequence": cur.envelope["sequence"],
                "policy_revision": cur.authority_snapshot["policy_revision"],
                "world_manifest_sha256": cur.envelope["world_manifest_sha256"],
                "accepted_attempt_id": cur.envelope["accepted_attempt_id"],
            },
            "attempt_order": ordered,
            "views": views,
            "courts": self.suite_receipt["courts"],
            "claim_populations": self.suite_receipt["claim_populations"],
            "unresolved_boundaries": self.suite_receipt["unresolved_boundaries"],
            "toolchain_inventory": self.suite_receipt["toolchain_inventory"],
            "handoff_archive_sha256": self.suite_receipt["handoff_archive_sha256"],
            "last_action_receipt": self.last_action_receipt,
        }

    def get_state(self) -> Dict[str, Any]:
        core = self._build_snapshot_core()
        return {
            "snapshot": core,
            "snapshot_sha256": sha256_canonical(core),
        }

    def get_notice(self) -> Dict[str, Any]:
        st = self.get_state()
        snap = st["snapshot"]
        return {
            "state_seq": snap["state_seq"],
            "current_control_oid": snap["current_control"]["control_oid"],
            "current_control_label": snap["current_control"]["label"],
            "snapshot_sha256": st["snapshot_sha256"],
        }

    def replay_attempt(self, attempt_id: str) -> Dict[str, Any]:
        self.replay_counter += 1
        cur = self.custody.read_current_control()
        att_oid, att = self.custody.read_attempt(DEFAULT_TASK_ID, attempt_id)
        view = inspect_proposal_view(self.custody, task_id=DEFAULT_TASK_ID, attempt_id=attempt_id)
        hist_oid = view["standing_dimensions"]["historical_evidence"]["receipt_oid"]
        run_id = f"run-viewer-replay-{self.replay_counter:04d}-{attempt_id[:20]}"
        ev_oid, rec = execute_world_roundtrip(
            self.custody,
            run_id=run_id,
            task_id=DEFAULT_TASK_ID,
            attempt_id=attempt_id,
            attempt_oid=att_oid,
            world_manifest=att["world_manifest"],
            principal_binding=FIXTURE_PRINCIPALS["fixture:reader"],
            authority_snapshot=cur.authority_snapshot,
            obligation_manifest=cur.obligation_manifest,
            environment_grade=self.suite_receipt["achieved_cold_grade"],
            replay_of_receipt_oid=hist_oid,
            result_scope="viewer-triggered-historical-replay",
            scratch_parent=self.receiver_root / "viewer_scratch",
        )
        self.state_seq += 1
        self.last_action_receipt = {
            "kind": "execution.replay",
            "attempt_id": attempt_id,
            "evidence_oid": ev_oid,
            "verdict": rec["semantic_result"],
            "detail": (
                f"Replayed {attempt_id} in disposable dir (0 worktrees; dir destroyed): "
                f"checked_codec={rec['executed_population'].get('checked_codec')}/"
                f"{rec['executed_population'].get('expected_n')} -> {rec['semantic_result']}"
            ),
        }
        return {"receipt": rec, "evidence_oid": ev_oid, "state": self.get_state()}

    def test_stale_publish(self, attempt_id: str, expected_control_oid: str) -> Dict[str, Any]:
        self.replay_counter += 1
        view = inspect_proposal_view(self.custody, task_id=DEFAULT_TASK_ID, attempt_id=attempt_id)
        ev_oid = view["standing_dimensions"]["new_replay"]["receipt_oid"] or view["standing_dimensions"]["historical_evidence"]["receipt_oid"]
        req_id = f"req-viewer-stale-{self.replay_counter:04d}"
        pub_oid, pub_rec = self.custody.submit_publication_request(
            request_id=req_id,
            task_id=DEFAULT_TASK_ID,
            attempt_id=attempt_id,
            expected_control_oid=expected_control_oid,
            principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
            evidence_oids=[ev_oid] if ev_oid else [],
            allow_attach_receipt=False,
        )
        self.last_action_receipt = {
            "kind": "publication.test_stale",
            "attempt_id": attempt_id,
            "evidence_oid": pub_oid,
            "verdict": pub_rec["verdict"],
            "reason_code": pub_rec["reason_code"],
            "detail": pub_rec["detail"],
        }
        # Note: stale refusal does NOT mutate durable state_seq unless state changed
        return {"receipt": pub_rec, "state": self.get_state()}


def create_viewer_server(
    port: int,
    *,
    receiver_root: Path,
    suite_receipt: Dict[str, Any],
) -> LoopbackServer:
    controller = ViewerController(receiver_root=receiver_root, suite_receipt=suite_receipt)
    lock = threading.Lock()
    broadcaster = PullNoticeBroadcaster()
    assets = _build_static_assets()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send(self, status: int, body: bytes | dict, content_type: str = "application/json; charset=utf-8") -> None:
            raw = body if isinstance(body, bytes) else canonical_json_bytes(body)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", CSP_HEADER)
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)

        def _guard_loopback(self) -> bool:
            expected = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") != [expected]:
                self._send(403, {"ok": False, "code": "UNWANTED_HOST"})
                return False
            origins = self.headers.get_all("Origin")
            if origins is not None and origins != [f"http://{expected}"]:
                self._send(403, {"ok": False, "code": "UNWANTED_ORIGIN"})
                return False
            return True

        def _serve_sse(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", CSP_HEADER)
            self.end_headers()

            q = broadcaster.subscribe()
            try:
                with lock:
                    init_notice = controller.get_notice()
                self.wfile.write(
                    f"event: control_available\ndata: {json.dumps(init_notice, separators=(',', ':'))}\n\n".encode("utf-8")
                )
                self.wfile.flush()
                while True:
                    try:
                        item = q.get(timeout=0.5)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    if item is None:
                        break
                    self.wfile.write(
                        f"event: control_available\ndata: {json.dumps(item, separators=(',', ':'))}\n\n".encode("utf-8")
                    )
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
            finally:
                broadcaster.unsubscribe(q)

        def do_GET(self) -> None:
            if not self._guard_loopback():
                return
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._send(200, {"ok": True, "service": "exhibit-project-continuity-viewer", "pull_only_sse": True})
                return
            if path == "/events":
                self._serve_sse()
                return
            if path == "/receipt.json":
                self._send(200, controller.suite_receipt, "application/json; charset=utf-8")
                return
            asset = assets.get(path)
            if asset is not None:
                mime, data = asset
                self._send(200, data, mime)
                return
            self._send(404, {"ok": False, "code": "NOT_FOUND"})

        def do_POST(self) -> None:
            if not self._guard_loopback():
                return
            if self.path.split("?", 1)[0] != "/api":
                self._send(404, {"ok": False, "code": "NOT_FOUND"})
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self._send(415, {"ok": False, "code": "UNSUPPORTED_MEDIA_TYPE"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 65536:
                    raise ValueError("Invalid body length")
                req = parse_canonical_json_bytes(self.rfile.read(length), require_exact_canonical=False)
                action = req.get("action")
                payload = req.get("payload") or {}
            except Exception as exc:
                self._send(400, {"ok": False, "code": "BAD_REQUEST", "reason": str(exc)})
                return

            notice: Optional[dict] = None
            with lock:
                try:
                    if action == "state.get":
                        res = {"state": controller.get_state()}
                    elif action == "execution.replay":
                        res = controller.replay_attempt(str(payload.get("attempt_id", "")))
                        notice = controller.get_notice()
                    elif action == "publication.test_stale":
                        res = controller.test_stale_publish(
                            str(payload.get("attempt_id", "")),
                            str(payload.get("expected_control_oid", "")),
                        )
                    else:
                        self._send(400, {"ok": False, "code": "UNKNOWN_ACTION"})
                        return
                except Exception as exc:
                    self._send(400, {"ok": False, "code": "ACTION_REFUSED", "reason": str(exc)})
                    return

            if notice is not None:
                broadcaster.publish(notice)
            self._send(200, {"ok": True, **res})

    return LoopbackServer(("127.0.0.1", port), Handler, broadcaster)


def main() -> int:
    ap = argparse.ArgumentParser(description="Morning-After Recovery Viewer (strict CSP, pull-only SSE)")
    ap.add_argument("--port", type=int, default=43210)
    ap.add_argument("--receiver-root", type=Path, default=None)
    ap.add_argument("--suite-receipt", type=Path, default=None)
    args = ap.parse_args()

    tmp_ctx = None
    if args.receiver_root is not None and args.suite_receipt is not None:
        receiver_root = args.receiver_root.resolve()
        suite = parse_canonical_json_bytes(args.suite_receipt.read_bytes(), require_exact_canonical=False)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="continuity-viewer-")
        suite = run_all_18_courts(Path(tmp_ctx.name))
        receiver_root = Path(suite["cold_receiver_root"])

    srv = create_viewer_server(args.port, receiver_root=receiver_root, suite_receipt=suite)
    print(f"Morning-After Viewer listening on http://127.0.0.1:{srv.server_port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
