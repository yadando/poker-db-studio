"""
Poker DB Studio — Backend HTTP Server & REST API
Zero external dependencies (Python 3 standard library + SQLite3).
Usage: python3 server.py [--port 8000] [--host 127.0.0.1]
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote, urlparse

from db import DEFAULT_DB_PATH, PokerDatabase
from poker_engine import PokerTable

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


class PokerAppContext:
    """Thread-safe container holding the DB handle and active in-memory PokerTable sessions."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db = PokerDatabase(db_path)
        self.tables: Dict[int, PokerTable] = {}
        self.lock = threading.RLock()

    def get_active_table_for_player(self, player_id: int) -> Optional[PokerTable]:
        with self.lock:
            for table in reversed(list(self.tables.values())):
                if any(s.player_id == player_id and s.player_type == "HUMAN" for s in table.seats):
                    return table
            return None

    def start_session(self, player_id: int, variant_id: int, ai_count: int = 5) -> Dict[str, Any]:
        with self.lock:
            # Close any previous active table for this human player
            existing = self.get_active_table_for_player(player_id)
            if existing is not None:
                self.db.end_session(existing.session_id)
                self.tables.pop(existing.session_id, None)

            session_id, table = self.db.create_session(
                host_player_id=player_id,
                variant_id=variant_id,
                ai_count=ai_count,
            )
            self.tables[session_id] = table
            table.start_new_hand()
            if table.hand_completed:
                self.db.save_completed_hand(table, human_player_id=player_id)
            return table.get_state()

    def next_hand(self, session_id: int) -> Dict[str, Any]:
        with self.lock:
            table = self.tables.get(session_id)
            if not table:
                raise ValueError("アクティブなセッションが見つかりません。新しいセッションを開始してください。")
            if table.hand_active:
                raise ValueError("現在のハンドが進行中です。")
            table.start_new_hand()
            if table.hand_completed:
                self.db.save_completed_hand(table)
            return table.get_state()

    def player_action(self, session_id: int, action_type: str, amount: Optional[int] = None) -> Dict[str, Any]:
        with self.lock:
            table = self.tables.get(session_id)
            if not table:
                raise ValueError("アクティブなセッションが見つかりません。")
            table.apply_human_action(action_type, amount)
            if table.hand_completed and not table.hand_saved:
                self.db.save_completed_hand(table)
            return table.get_state()

    def rebuy(self, session_id: int) -> Dict[str, Any]:
        with self.lock:
            table = self.tables.get(session_id)
            if not table:
                raise ValueError("アクティブなセッションが見つかりません。")
            if table.hand_active:
                raise ValueError("ハンド進行中はリバイできません。ハンド終了後に実行してください。")
            human = next((s for s in table.seats if s.player_type == "HUMAN"), None)
            if not human:
                raise ValueError("プレイヤーが見つかりません。")
            rebuy_amt = table.buy_in
            res = self.db.rebuy_player(session_id, human.player_id, rebuy_amt)
            human.stack += rebuy_amt
            state = table.get_state()
            state["rebuy_info"] = res
            return state

    def end_session(self, session_id: int) -> Dict[str, Any]:
        with self.lock:
            table = self.tables.pop(session_id, None)
            summary = self.db.end_session(session_id)
            return {"ended": True, "session": summary, "had_active_table": table is not None}


def make_handler(ctx: PokerAppContext):
    class RequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Concise server logging
            print(f"[HTTP] {self.address_string()} - {format % args}")

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def _send_error_json(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
            self._send_json({"error": message}, status=status)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, rel_path: str) -> None:
            clean = rel_path.lstrip("/")
            if not clean or clean == "index.html":
                target = STATIC_DIR / "index.html"
            else:
                target = (STATIC_DIR / clean).resolve()
                if not str(target).startswith(str(STATIC_DIR.resolve())):
                    self._send_error_json("Forbidden", HTTPStatus.FORBIDDEN)
                    return

            if not target.exists() or not target.is_file():
                self._send_error_json("Not Found", HTTPStatus.NOT_FOUND)
                return

            mime, _ = mimetypes.guess_type(str(target))
            content_type = mime or "application/octet-stream"
            if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
                content_type += "; charset=utf-8"

            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            try:
                parsed = urlparse(self.path)
                path = unquote(parsed.path)
                qs = parse_qs(parsed.query)

                if not path.startswith("/api/"):
                    self._serve_static(path)
                    return

                if path == "/api/bootstrap":
                    player_id = int(qs.get("player_id", ["1"])[0])
                    humans = ctx.db.list_players("HUMAN")
                    ais = ctx.db.list_players("AI")
                    variants = ctx.db.list_variants()
                    active_table = ctx.get_active_table_for_player(player_id)
                    schema = ctx.db.get_schema_overview()
                    self._send_json({
                        "human_players": humans,
                        "ai_players": ais,
                        "variants": variants,
                        "active_session": active_table.get_state() if active_table else None,
                        "db_summary": {
                            "table_count": schema["table_count"],
                            "view_count": schema["view_count"],
                            "trigger_count": schema["trigger_count"],
                            "index_count": schema["index_count"],
                        },
                    })
                    return

                m = re.fullmatch(r"/api/sessions/(\d+)/state", path)
                if m:
                    sid = int(m.group(1))
                    with ctx.lock:
                        table = ctx.tables.get(sid)
                        if not table:
                            self._send_error_json("セッションは終了しています。", HTTPStatus.NOT_FOUND)
                            return
                        self._send_json(table.get_state())
                    return

                m = re.fullmatch(r"/api/players/(\d+)/analytics", path)
                if m:
                    pid = int(m.group(1))
                    self._send_json(ctx.db.get_player_analytics(pid))
                    return

                m = re.fullmatch(r"/api/players/(\d+)/sessions", path)
                if m:
                    pid = int(m.group(1))
                    self._send_json({"sessions": ctx.db.get_sessions(pid)})
                    return

                m = re.fullmatch(r"/api/players/(\d+)/hands", path)
                if m:
                    pid = int(m.group(1))
                    sid_str = qs.get("session_id", [None])[0]
                    sid = int(sid_str) if sid_str else None
                    limit = int(qs.get("limit", ["60"])[0])
                    self._send_json({"hands": ctx.db.get_hand_history(pid, session_id=sid, limit=limit)})
                    return

                m = re.fullmatch(r"/api/hands/(\d+)", path)
                if m:
                    hid = int(m.group(1))
                    self._send_json(ctx.db.get_hand_detail(hid))
                    return

                if path == "/api/db/schema":
                    self._send_json(ctx.db.get_schema_overview())
                    return

                m = re.fullmatch(r"/api/db/table/([A-Za-z0-9_]+)", path)
                if m:
                    tname = m.group(1)
                    limit = int(qs.get("limit", ["50"])[0])
                    self._send_json(ctx.db.browse_table(tname, limit=limit))
                    return

                self._send_error_json("API endpoint not found", HTTPStatus.NOT_FOUND)

            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                traceback.print_exc()
                self._send_error_json(f"Server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:
            try:
                parsed = urlparse(self.path)
                path = unquote(parsed.path)
                body = self._read_json_body()

                if path == "/api/players":
                    player = ctx.db.create_human_player(
                        display_name=str(body.get("display_name", "")),
                        initial_bankroll=int(body.get("initial_bankroll", 10000)),
                    )
                    self._send_json({"player": player}, HTTPStatus.CREATED)
                    return

                if path == "/api/sessions":
                    state = ctx.start_session(
                        player_id=int(body.get("player_id", 1)),
                        variant_id=int(body.get("variant_id", 1)),
                        ai_count=int(body.get("ai_count", 5)),
                    )
                    self._send_json(state, HTTPStatus.CREATED)
                    return

                m = re.fullmatch(r"/api/sessions/(\d+)/next-hand", path)
                if m:
                    sid = int(m.group(1))
                    self._send_json(ctx.next_hand(sid))
                    return

                m = re.fullmatch(r"/api/sessions/(\d+)/action", path)
                if m:
                    sid = int(m.group(1))
                    action_type = str(body.get("action_type", ""))
                    amount = body.get("amount")
                    self._send_json(ctx.player_action(sid, action_type, amount))
                    return

                m = re.fullmatch(r"/api/sessions/(\d+)/rebuy", path)
                if m:
                    sid = int(m.group(1))
                    self._send_json(ctx.rebuy(sid))
                    return

                m = re.fullmatch(r"/api/sessions/(\d+)/end", path)
                if m:
                    sid = int(m.group(1))
                    self._send_json(ctx.end_session(sid))
                    return

                if path == "/api/db/query":
                    sql = str(body.get("sql", ""))
                    self._send_json(ctx.db.run_readonly_sql(sql))
                    return

                self._send_error_json("API endpoint not found", HTTPStatus.NOT_FOUND)

            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                traceback.print_exc()
                self._send_error_json(f"Server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    return RequestHandler


def run_server(host: str = "127.0.0.1", port: int = 8000, db_path: Path = DEFAULT_DB_PATH) -> None:
    ctx = PokerAppContext(db_path=db_path)
    server = ThreadingHTTPServer((host, port), make_handler(ctx))
    print(f"Poker DB Studio running at http://{host}:{port} (DB: {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Poker DB Studio...")
    finally:
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Poker DB Studio Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)
