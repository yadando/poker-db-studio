"""
Relational Database Layer for Poker DB Studio (SQLite3).
Manages 15 normalized tables, 5 analytics views, triggers, ACID transactions,
historical sample seeding, and safe read-only SQL exploration.
"""

from __future__ import annotations

import os
import random
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from poker_engine import PokerTable, SeatPlayer

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "poker_studio.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
SEED_PATH = BASE_DIR / "seed.sql"


class PokerDatabase:
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def connect_readonly(self) -> sqlite3.Connection:
        uri = f"file:{self.db_path.resolve()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self, seed_sample_history: bool = True) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        seed_sql = SEED_PATH.read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(schema_sql)
            conn.executescript(seed_sql)
            # Ensure initial sample history exists if no sessions yet
            if seed_sample_history:
                cnt = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
                if cnt == 0:
                    self._seed_realistic_sample_sessions()

    def _seed_realistic_sample_sessions(self) -> None:
        """
        Generate 2 completed historical sessions (16 authentic hands) using the real
        PokerTable engine so every one of the 15 tables has consistent, verified data
        on initial launch.
        """
        rng = random.Random(20261225)
        now = datetime.now()

        sample_configs = [
            (1, 8, now - timedelta(days=2, hours=3)),  # Casual (10/20), 8 hands
            (2, 8, now - timedelta(days=1, hours=2)),  # Standard (25/50), 8 hands
        ]

        for variant_id, num_hands, base_time in sample_configs:
            session_id, table = self.create_session(
                host_player_id=1,
                variant_id=variant_id,
                ai_count=5,
                started_at=base_time.strftime("%Y-%m-%d %H:%M:%S"),
                rng=rng,
            )
            # Temporarily let Seat 1 act like a balanced player during sample simulation
            human_seat = next(s for s in table.seats if s.player_id == 1)
            human_seat.player_type = "AI"
            human_seat.ai_style = {
                "style_code": "TAG",
                "style_name": "タイト・アグレッシブ",
                "tightness": 0.60,
                "aggression": 0.72,
                "bluff_rate": 0.18,
            }

            for h_idx in range(num_hands):
                if human_seat.stack < table.big_blind * 2:
                    self.rebuy_player(session_id, 1, table.buy_in)
                    human_seat.stack += table.buy_in
                table.start_new_hand()
                # Stamp realistic past timestamps
                hand_start = base_time + timedelta(minutes=h_idx * 4)
                hand_end = hand_start + timedelta(minutes=2, seconds=30)
                table.hand_started_at = hand_start.strftime("%Y-%m-%d %H:%M:%S")
                table.hand_ended_at = hand_end.strftime("%Y-%m-%d %H:%M:%S")
                for a_i, act in enumerate(table.actions):
                    act.created_at = (hand_start + timedelta(seconds=a_i * 7)).strftime("%Y-%m-%d %H:%M:%S")
                self.save_completed_hand(table, human_player_id=1)

            human_seat.player_type = "HUMAN"
            human_seat.ai_style = None
            end_ts = (base_time + timedelta(minutes=num_hands * 4 + 5)).strftime("%Y-%m-%d %H:%M:%S")
            self.end_session(session_id, ended_at=end_ts)

    # -------------------------------------------------------------------------
    # Players & Variants
    # -------------------------------------------------------------------------
    def list_players(self, player_type: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if player_type:
                rows = conn.execute(
                    """
                    SELECT p.*, a.style_code, a.style_name, a.description AS style_description
                    FROM players p
                    LEFT JOIN ai_styles a ON a.ai_style_id = p.ai_style_id
                    WHERE p.player_type = ?
                    ORDER BY p.player_id
                    """,
                    (player_type,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT p.*, a.style_code, a.style_name, a.description AS style_description
                    FROM players p
                    LEFT JOIN ai_styles a ON a.ai_style_id = p.ai_style_id
                    ORDER BY p.player_id
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def create_human_player(self, display_name: str, initial_bankroll: int = 10000) -> Dict[str, Any]:
        display_name = display_name.strip()
        if not display_name:
            raise ValueError("プレイヤー名を入力してください。")
        if initial_bankroll < 1000 or initial_bankroll > 1000000:
            raise ValueError("初期チップは 1,000 〜 1,000,000 の範囲で指定してください。")

        slug = re.sub(r"[^a-zA-Z0-9_]", "", display_name.lower()) or "player"
        palette = ["#c9a24b", "#2b6cb0", "#2f855a", "#b83254", "#805ad5", "#dd6b20"]
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
            username = f"{slug}_{count + 1}"
            color = palette[count % len(palette)]
            cur = conn.execute(
                """
                INSERT INTO players (username, display_name, player_type, ai_style_id, avatar_color, bankroll)
                VALUES (?, ?, 'HUMAN', NULL, ?, ?)
                """,
                (username, display_name, color, initial_bankroll),
            )
            pid = cur.lastrowid
            conn.execute(
                """
                INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note)
                VALUES (?, NULL, NULL, 'INITIAL_GRANT', ?, ?, '新規プレイヤー登録ボーナス')
                """,
                (pid, initial_bankroll, initial_bankroll),
            )
            row = conn.execute("SELECT * FROM players WHERE player_id = ?", (pid,)).fetchone()
            return dict(row)

    def list_variants(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM game_variants ORDER BY variant_id").fetchall()
            return [dict(r) for r in rows]

    # -------------------------------------------------------------------------
    # Session & Hand Persistence (ACID Transactions)
    # -------------------------------------------------------------------------
    def create_session(
        self,
        host_player_id: int,
        variant_id: int,
        ai_count: int = 5,
        started_at: Optional[str] = None,
        rng: Optional[random.Random] = None,
    ) -> Tuple[int, PokerTable]:
        ai_count = max(1, min(5, int(ai_count)))
        ts = started_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with self.connect() as conn:
            variant_row = conn.execute(
                "SELECT * FROM game_variants WHERE variant_id = ?", (variant_id,)
            ).fetchone()
            if not variant_row:
                raise ValueError("指定されたゲームルールが存在しません。")
            variant = dict(variant_row)

            host_row = conn.execute(
                "SELECT * FROM players WHERE player_id = ? AND player_type = 'HUMAN'",
                (host_player_id,),
            ).fetchone()
            if not host_row:
                raise ValueError("指定されたプレイヤーが存在しません。")
            host = dict(host_row)

            buy_in = int(variant["buy_in"])
            # Auto top-up bankroll if player ran out so they are never stuck
            if host["bankroll"] < buy_in:
                grant = max(10000, buy_in * 2)
                new_bankroll = host["bankroll"] + grant
                conn.execute(
                    "UPDATE players SET bankroll = ? WHERE player_id = ?",
                    (new_bankroll, host_player_id),
                )
                conn.execute(
                    """
                    INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at)
                    VALUES (?, NULL, NULL, 'INITIAL_GRANT', ?, ?, 'バンクロール自動補充', ?)
                    """,
                    (host_player_id, grant, new_bankroll, ts),
                )
                host["bankroll"] = new_bankroll

            ai_rows = conn.execute(
                """
                SELECT p.*, a.style_code, a.style_name, a.tightness, a.aggression, a.bluff_rate
                FROM players p
                JOIN ai_styles a ON a.ai_style_id = p.ai_style_id
                WHERE p.player_type = 'AI'
                ORDER BY p.player_id
                LIMIT ?
                """,
                (ai_count,),
            ).fetchall()

            cur = conn.execute(
                """
                INSERT INTO sessions (variant_id, host_player_id, started_at, status, hands_played)
                VALUES (?, ?, ?, 'ACTIVE', 0)
                """,
                (variant_id, host_player_id, ts),
            )
            session_id = cur.lastrowid

            # Deduct buy-in from host bankroll
            new_host_bankroll = host["bankroll"] - buy_in
            conn.execute(
                "UPDATE players SET bankroll = ? WHERE player_id = ?",
                (new_host_bankroll, host_player_id),
            )
            conn.execute(
                """
                INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at)
                VALUES (?, ?, NULL, 'BUY_IN', ?, ?, ?, ?)
                """,
                (host_player_id, session_id, -buy_in, new_host_bankroll, f"{variant['variant_name']} バイイン", ts),
            )

            # Seat host at seat 1
            conn.execute(
                """
                INSERT INTO session_seats (session_id, player_id, seat_no, initial_stack, current_stack)
                VALUES (?, ?, 1, ?, ?)
                """,
                (session_id, host_player_id, buy_in, buy_in),
            )

            seats: List[SeatPlayer] = [
                SeatPlayer(
                    player_id=host["player_id"],
                    seat_no=1,
                    display_name=host["display_name"],
                    player_type="HUMAN",
                    avatar_color=host["avatar_color"],
                    stack=buy_in,
                    ai_style=None,
                )
            ]

            for idx, ai in enumerate(ai_rows, start=2):
                ai_d = dict(ai)
                conn.execute(
                    """
                    INSERT INTO session_seats (session_id, player_id, seat_no, initial_stack, current_stack)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (session_id, ai_d["player_id"], idx, buy_in, buy_in),
                )
                seats.append(
                    SeatPlayer(
                        player_id=ai_d["player_id"],
                        seat_no=idx,
                        display_name=ai_d["display_name"],
                        player_type="AI",
                        avatar_color=ai_d["avatar_color"],
                        stack=buy_in,
                        ai_style={
                            "style_code": ai_d["style_code"],
                            "style_name": ai_d["style_name"],
                            "tightness": ai_d["tightness"],
                            "aggression": ai_d["aggression"],
                            "bluff_rate": ai_d["bluff_rate"],
                        },
                    )
                )

        table = PokerTable(session_id=session_id, variant=variant, seats=seats, rng=rng)
        return session_id, table

    def rebuy_player(self, session_id: int, player_id: int, amount: int) -> Dict[str, Any]:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.connect() as conn:
            player = conn.execute(
                "SELECT * FROM players WHERE player_id = ?", (player_id,)
            ).fetchone()
            if not player:
                raise ValueError("プレイヤーが見つかりません。")

            bankroll = player["bankroll"]
            if bankroll < amount:
                # Top up bankroll so assignment demos never dead-end
                grant = max(10000, amount * 2)
                bankroll += grant
                conn.execute("UPDATE players SET bankroll = ? WHERE player_id = ?", (bankroll, player_id))
                conn.execute(
                    """
                    INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at)
                    VALUES (?, ?, NULL, 'INITIAL_GRANT', ?, ?, 'バンクロール自動補充', ?)
                    """,
                    (player_id, session_id, grant, bankroll, ts),
                )

            new_bankroll = bankroll - amount
            conn.execute("UPDATE players SET bankroll = ? WHERE player_id = ?", (new_bankroll, player_id))
            conn.execute(
                """
                UPDATE session_seats
                SET current_stack = current_stack + ?, total_rebuy = total_rebuy + ?
                WHERE session_id = ? AND player_id = ?
                """,
                (amount, amount, session_id, player_id),
            )
            conn.execute(
                """
                INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at)
                VALUES (?, ?, NULL, 'REBUY', ?, ?, 'テーブル内リバイ', ?)
                """,
                (player_id, session_id, -amount, new_bankroll, ts),
            )
            return {"bankroll": new_bankroll, "rebuy_amount": amount}

    def save_completed_hand(self, table: PokerTable, human_player_id: Optional[int] = None) -> int:
        """
        Atomically persist a completed hand across 7 relational tables:
        hands, community_cards, hand_players, hand_actions, session_seats,
        chip_transactions, and player_achievements.
        """
        if table.hand_saved:
            return table.last_saved_hand_id or 0

        if human_player_id is None:
            humans = [s.player_id for s in table.seats if s.player_type == "HUMAN"]
            human_player_id = humans[0] if humans else table.seats[0].player_id

        with self.connect() as conn:
            # 1. Insert hand (Trigger automatically updates sessions.hands_played!)
            cur = conn.execute(
                """
                INSERT INTO hands (
                    session_id, hand_number, dealer_seat_no, small_blind, big_blind,
                    pot_total, final_street, status, started_at, ended_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'COMPLETED', ?, ?)
                """,
                (
                    table.session_id,
                    table.hand_number,
                    table.dealer_seat_no,
                    table.small_blind,
                    table.big_blind,
                    table.pot,
                    table.final_street,
                    table.hand_started_at,
                    table.hand_ended_at,
                ),
            )
            hand_id = cur.lastrowid

            # 2. Insert community cards
            for street, deal_order, card in table.community_cards:
                conn.execute(
                    """
                    INSERT INTO community_cards (hand_id, card_id, street, deal_order)
                    VALUES (?, ?, ?, ?)
                    """,
                    (hand_id, card.card_id, street, deal_order),
                )

            # 3. Insert hand_players & update session_seats + chip_transactions
            for s in table.seats:
                if not s.hole_cards:
                    continue
                net_profit = s.chips_won - s.total_bet
                conn.execute(
                    """
                    INSERT INTO hand_players (
                        hand_id, player_id, seat_no, position_id,
                        hole_card_1_id, hole_card_2_id,
                        starting_stack, total_bet, chips_won, net_profit,
                        final_hand_rank_id, best_hand_label,
                        went_to_showdown, is_winner, vpip, pfr, folded_street
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        hand_id,
                        s.player_id,
                        s.seat_no,
                        s.position_id,
                        s.hole_cards[0].card_id,
                        s.hole_cards[1].card_id,
                        s.starting_stack,
                        s.total_bet,
                        s.chips_won,
                        net_profit,
                        s.final_hand_rank_id,
                        s.best_hand_label,
                        1 if s.went_to_showdown else 0,
                        1 if s.is_winner else 0,
                        1 if s.vpip else 0,
                        1 if s.pfr else 0,
                        s.folded_street,
                    ),
                )
                conn.execute(
                    """
                    UPDATE session_seats
                    SET current_stack = ?
                    WHERE session_id = ? AND player_id = ?
                    """,
                    (s.stack, table.session_id, s.player_id),
                )
                if s.player_id == human_player_id and net_profit != 0:
                    conn.execute(
                        """
                        INSERT INTO chip_transactions (
                            player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at
                        ) VALUES (?, ?, ?, 'HAND_NET', ?, ?, ?, ?)
                        """,
                        (
                            s.player_id,
                            table.session_id,
                            hand_id,
                            net_profit,
                            s.stack,
                            f"Hand #{table.hand_number} ({s.best_hand_label or ('フォールド' if s.folded else '勝利')})",
                            table.hand_ended_at,
                        ),
                    )

            # 4. Insert all hand_actions
            for act in table.actions:
                conn.execute(
                    """
                    INSERT INTO hand_actions (
                        hand_id, player_id, street, action_order, action_type, amount, pot_after, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        hand_id,
                        act.player_id,
                        act.street,
                        act.action_order,
                        act.action_type,
                        act.amount,
                        act.pot_after,
                        act.created_at,
                    ),
                )

            # 5. Evaluate & unlock achievements for human player
            unlocked = self._evaluate_achievements(conn, human_player_id, hand_id, table)

        table.hand_saved = True
        table.last_saved_hand_id = hand_id
        table.unlocked_achievements = unlocked
        return hand_id

    def _evaluate_achievements(
        self,
        conn: sqlite3.Connection,
        player_id: int,
        hand_id: int,
        table: PokerTable,
    ) -> List[Dict[str, Any]]:
        """Check achievement conditions against SQL stats and unlock newly earned ones."""
        existing = {
            r[0]
            for r in conn.execute(
                """
                SELECT a.code
                FROM player_achievements pa
                JOIN achievements a ON a.achievement_id = pa.achievement_id
                WHERE pa.player_id = ?
                """,
                (player_id,),
            ).fetchall()
        }

        stats = conn.execute(
            "SELECT * FROM v_player_total_stats WHERE player_id = ?", (player_id,)
        ).fetchone()
        if not stats:
            return []

        seat = next((s for s in table.seats if s.player_id == player_id), None)
        if not seat:
            return []

        to_unlock: List[str] = []

        if "FIRST_WIN" not in existing and stats["hands_won"] >= 1:
            to_unlock.append("FIRST_WIN")
        if "HANDS_10" not in existing and stats["total_hands"] >= 10:
            to_unlock.append("HANDS_10")
        if "HANDS_30" not in existing and stats["total_hands"] >= 30:
            to_unlock.append("HANDS_30")
        if "PROFIT_500" not in existing and stats["total_net_profit"] >= 500:
            to_unlock.append("PROFIT_500")
        if "BIG_POT_400" not in existing and seat.is_winner and seat.chips_won >= 400:
            to_unlock.append("BIG_POT_400")
        if "MAKE_STRAIGHT" not in existing and seat.is_winner and (seat.final_hand_rank_id or 0) >= 5:
            to_unlock.append("MAKE_STRAIGHT")
        if "MAKE_FLUSH" not in existing and seat.is_winner and (seat.final_hand_rank_id or 0) >= 6:
            to_unlock.append("MAKE_FLUSH")
        if "MAKE_FULL_HOUSE" not in existing and seat.is_winner and (seat.final_hand_rank_id or 0) >= 7:
            to_unlock.append("MAKE_FULL_HOUSE")
        if "ALL_IN_WIN" not in existing and seat.is_winner and any(
            a.player_id == player_id and a.action_type == "ALL_IN" for a in table.actions
        ):
            to_unlock.append("ALL_IN_WIN")
        if "NO_SHOWDOWN_WIN" not in existing and seat.is_winner and not seat.went_to_showdown:
            to_unlock.append("NO_SHOWDOWN_WIN")

        newly_unlocked: List[Dict[str, Any]] = []
        for code in to_unlock:
            ach = conn.execute("SELECT * FROM achievements WHERE code = ?", (code,)).fetchone()
            if ach:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO player_achievements (player_id, achievement_id, hand_id, unlocked_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (player_id, ach["achievement_id"], hand_id, table.hand_ended_at),
                )
                newly_unlocked.append(dict(ach))

        return newly_unlocked

    def end_session(self, session_id: int, ended_at: Optional[str] = None) -> Dict[str, Any]:
        """Cash out host player's remaining stack back to bankroll and close session."""
        ts = ended_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.connect() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if not session:
                raise ValueError("セッションが見つかりません。")
            if session["status"] == "COMPLETED":
                return dict(session)

            host_id = session["host_player_id"]
            seat = conn.execute(
                "SELECT * FROM session_seats WHERE session_id = ? AND player_id = ?",
                (session_id, host_id),
            ).fetchone()

            cash_out = seat["current_stack"] if seat else 0
            host_bankroll = conn.execute(
                "SELECT bankroll FROM players WHERE player_id = ?", (host_id,)
            ).fetchone()[0]
            new_bankroll = host_bankroll + cash_out

            conn.execute(
                "UPDATE players SET bankroll = ? WHERE player_id = ?",
                (new_bankroll, host_id),
            )
            conn.execute(
                """
                UPDATE sessions SET status = 'COMPLETED', ended_at = ?
                WHERE session_id = ?
                """,
                (ts, session_id),
            )
            conn.execute(
                "UPDATE session_seats SET is_active = 0 WHERE session_id = ?",
                (session_id,),
            )
            conn.execute(
                """
                INSERT INTO chip_transactions (
                    player_id, session_id, hand_id, tx_type, amount, balance_after, note, created_at
                ) VALUES (?, ?, NULL, 'CASH_OUT', ?, ?, 'セッション終了・キャッシュアウト', ?)
                """,
                (host_id, session_id, cash_out, new_bankroll, ts),
            )
            updated = conn.execute(
                "SELECT * FROM v_session_summary WHERE session_id = ?", (session_id,)
            ).fetchone()
            return dict(updated) if updated else {"session_id": session_id, "status": "COMPLETED"}

    # -------------------------------------------------------------------------
    # Analytics & Total Stats Queries (SQL Views + Multi-table JOINs)
    # -------------------------------------------------------------------------
    def get_player_analytics(self, player_id: int) -> Dict[str, Any]:
        with self.connect() as conn:
            # 1. Total summary from v_player_total_stats
            summary_row = conn.execute(
                "SELECT * FROM v_player_total_stats WHERE player_id = ?", (player_id,)
            ).fetchone()
            if not summary_row:
                raise ValueError("プレイヤーが存在しません。")
            summary = dict(summary_row)

            # Session count
            sess_stats = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_sessions,
                    COALESCE(SUM(CASE WHEN host_session_profit > 0 THEN 1 ELSE 0 END), 0) AS winning_sessions
                FROM v_session_summary
                WHERE host_player_id = ?
                """,
                (player_id,),
            ).fetchone()
            summary["total_sessions"] = sess_stats["total_sessions"]
            summary["winning_sessions"] = sess_stats["winning_sessions"]

            # 2. Cumulative profit curve (Window function SUM() OVER)
            profit_series = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        ROW_NUMBER() OVER (ORDER BY h.ended_at ASC, h.hand_id ASC) AS seq,
                        h.hand_id,
                        h.session_id,
                        h.hand_number,
                        h.ended_at,
                        hp.net_profit,
                        SUM(hp.net_profit) OVER (ORDER BY h.ended_at ASC, h.hand_id ASC) AS cumulative_profit,
                        hr.rank_name_ja AS hand_rank
                    FROM hand_players hp
                    JOIN hands h ON h.hand_id = hp.hand_id AND h.status = 'COMPLETED'
                    LEFT JOIN hand_ranks hr ON hr.hand_rank_id = hp.final_hand_rank_id
                    WHERE hp.player_id = ?
                    ORDER BY seq ASC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 3. Position stats (LEFT JOIN positions with v_player_position_stats)
            position_stats = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        pos.position_id,
                        pos.position_code,
                        pos.position_name_ja,
                        COALESCE(v.hands_played, 0) AS hands_played,
                        COALESCE(v.hands_won, 0) AS hands_won,
                        COALESCE(v.win_rate_pct, 0.0) AS win_rate_pct,
                        COALESCE(v.vpip_pct, 0.0) AS vpip_pct,
                        COALESCE(v.pfr_pct, 0.0) AS pfr_pct,
                        COALESCE(v.total_net_profit, 0) AS total_net_profit,
                        COALESCE(v.avg_net_profit, 0.0) AS avg_net_profit
                    FROM positions pos
                    LEFT JOIN v_player_position_stats v
                        ON v.position_id = pos.position_id AND v.player_id = ?
                    ORDER BY pos.seat_order ASC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 4. Hand rank distribution (LEFT JOIN hand_ranks with v_player_hand_rank_stats)
            hand_rank_stats = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        hr.hand_rank_id,
                        hr.rank_order,
                        hr.rank_name_ja,
                        hr.rank_name_en,
                        COALESCE(v.occurrences, 0) AS occurrences,
                        COALESCE(v.wins, 0) AS wins,
                        COALESCE(v.win_rate_pct, 0.0) AS win_rate_pct,
                        COALESCE(v.total_net_profit, 0) AS total_net_profit
                    FROM hand_ranks hr
                    LEFT JOIN v_player_hand_rank_stats v
                        ON v.hand_rank_id = hr.hand_rank_id AND v.player_id = ?
                    ORDER BY hr.rank_order DESC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 5. Head-to-head showdown / table stats against AI opponents
            rivals = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        opp_p.player_id AS opponent_id,
                        opp_p.display_name AS opponent_name,
                        opp_p.avatar_color,
                        a.style_name,
                        COUNT(*) AS shared_hands,
                        SUM(CASE WHEN me.is_winner = 1 THEN 1 ELSE 0 END) AS my_wins,
                        SUM(CASE WHEN opp.is_winner = 1 THEN 1 ELSE 0 END) AS opp_wins,
                        SUM(CASE WHEN me.went_to_showdown = 1 AND opp.went_to_showdown = 1 THEN 1 ELSE 0 END) AS shared_showdowns,
                        SUM(me.net_profit) AS my_net_in_shared_hands
                    FROM hand_players me
                    JOIN hand_players opp ON opp.hand_id = me.hand_id AND opp.player_id <> me.player_id
                    JOIN hands h ON h.hand_id = me.hand_id AND h.status = 'COMPLETED'
                    JOIN players opp_p ON opp_p.player_id = opp.player_id
                    LEFT JOIN ai_styles a ON a.ai_style_id = opp_p.ai_style_id
                    WHERE me.player_id = ?
                    GROUP BY opp_p.player_id
                    ORDER BY shared_hands DESC, opp_p.player_id ASC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 6. Action frequency breakdown
            action_breakdown = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        action_type,
                        COUNT(*) AS count,
                        COALESCE(SUM(amount), 0) AS total_chips
                    FROM hand_actions
                    WHERE player_id = ? AND action_type NOT IN ('POST_SB', 'POST_BB')
                    GROUP BY action_type
                    ORDER BY count DESC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 7. Achievements
            achievements = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        a.achievement_id,
                        a.code,
                        a.title,
                        a.description,
                        a.category,
                        CASE WHEN pa.player_achievement_id IS NOT NULL THEN 1 ELSE 0 END AS unlocked,
                        pa.unlocked_at,
                        pa.hand_id
                    FROM achievements a
                    LEFT JOIN player_achievements pa
                        ON pa.achievement_id = a.achievement_id AND pa.player_id = ?
                    ORDER BY unlocked DESC, a.achievement_id ASC
                    """,
                    (player_id,),
                ).fetchall()
            ]

            # 8. Recent chip transactions
            transactions = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT *
                    FROM chip_transactions
                    WHERE player_id = ?
                    ORDER BY transaction_id DESC
                    LIMIT 25
                    """,
                    (player_id,),
                ).fetchall()
            ]

            return {
                "summary": summary,
                "profit_series": profit_series,
                "position_stats": position_stats,
                "hand_rank_stats": hand_rank_stats,
                "rivals": rivals,
                "action_breakdown": action_breakdown,
                "achievements": achievements,
                "transactions": transactions,
            }

    def get_sessions(self, player_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM v_session_summary
                WHERE host_player_id = ?
                ORDER BY session_id DESC
                """,
                (player_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_hand_history(
        self,
        player_id: int,
        session_id: Optional[int] = None,
        limit: int = 60,
    ) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if session_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM v_hand_history_detail
                    WHERE player_id = ? AND session_id = ?
                    ORDER BY hand_id DESC
                    LIMIT ?
                    """,
                    (player_id, session_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM v_hand_history_detail
                    WHERE player_id = ?
                    ORDER BY hand_id DESC
                    LIMIT ?
                    """,
                    (player_id, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_hand_detail(self, hand_id: int) -> Dict[str, Any]:
        with self.connect() as conn:
            hand = conn.execute(
                """
                SELECT h.*, gv.variant_name
                FROM hands h
                JOIN sessions s ON s.session_id = h.session_id
                JOIN game_variants gv ON gv.variant_id = s.variant_id
                WHERE h.hand_id = ?
                """,
                (hand_id,),
            ).fetchone()
            if not hand:
                raise ValueError("指定されたハンドが見つかりません。")

            board = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT cc.street, cc.deal_order, c.card_id, c.suit, c.rank, c.code, c.label
                    FROM community_cards cc
                    JOIN cards c ON c.card_id = cc.card_id
                    WHERE cc.hand_id = ?
                    ORDER BY cc.deal_order ASC
                    """,
                    (hand_id,),
                ).fetchall()
            ]

            players = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        hp.*,
                        p.display_name,
                        p.player_type,
                        p.avatar_color,
                        pos.position_code,
                        pos.position_name_ja,
                        c1.code AS card1_code, c1.label AS card1_label, c1.suit AS card1_suit,
                        c2.code AS card2_code, c2.label AS card2_label, c2.suit AS card2_suit,
                        hr.rank_name_ja
                    FROM hand_players hp
                    JOIN players p ON p.player_id = hp.player_id
                    JOIN positions pos ON pos.position_id = hp.position_id
                    JOIN cards c1 ON c1.card_id = hp.hole_card_1_id
                    JOIN cards c2 ON c2.card_id = hp.hole_card_2_id
                    LEFT JOIN hand_ranks hr ON hr.hand_rank_id = hp.final_hand_rank_id
                    WHERE hp.hand_id = ?
                    ORDER BY hp.seat_no ASC
                    """,
                    (hand_id,),
                ).fetchall()
            ]

            actions = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT ha.*, p.display_name
                    FROM hand_actions ha
                    JOIN players p ON p.player_id = ha.player_id
                    WHERE ha.hand_id = ?
                    ORDER BY ha.action_order ASC
                    """,
                    (hand_id,),
                ).fetchall()
            ]

            return {
                "hand": dict(hand),
                "community_cards": board,
                "players": players,
                "actions": actions,
            }

    # -------------------------------------------------------------------------
    # DB Assignment Explorer (Schema Metadata + Table Browser + Safe SQL Runner)
    # -------------------------------------------------------------------------
    def get_schema_overview(self) -> Dict[str, Any]:
        with self.connect() as conn:
            table_rows = conn.execute(
                """
                SELECT name, sql FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()

            tables = []
            for tr in table_rows:
                tname = tr["name"]
                cnt = conn.execute(f'SELECT COUNT(*) FROM "{tname}"').fetchone()[0]
                cols = [dict(c) for c in conn.execute(f'PRAGMA table_info("{tname}")').fetchall()]
                fks = [dict(f) for f in conn.execute(f'PRAGMA foreign_key_list("{tname}")').fetchall()]
                tables.append({
                    "name": tname,
                    "row_count": cnt,
                    "columns": cols,
                    "foreign_keys": fks,
                    "ddl": tr["sql"],
                })

            views = [
                dict(r)
                for r in conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type = 'view' ORDER BY name"
                ).fetchall()
            ]
            triggers = [
                dict(r)
                for r in conn.execute(
                    "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
                ).fetchall()
            ]
            indexes = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT name, tbl_name, sql FROM sqlite_master
                    WHERE type = 'index' AND sql IS NOT NULL
                    ORDER BY tbl_name, name
                    """
                ).fetchall()
            ]

            return {
                "table_count": len(tables),
                "view_count": len(views),
                "trigger_count": len(triggers),
                "index_count": len(indexes),
                "tables": tables,
                "views": views,
                "triggers": triggers,
                "indexes": indexes,
            }

    def browse_table(self, table_name: str, limit: int = 50) -> Dict[str, Any]:
        limit = max(1, min(200, int(limit)))
        with self.connect_readonly() as conn:
            allowed = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            if table_name not in allowed:
                raise ValueError(f"テーブル/ビュー '{table_name}' は存在しません。")

            cur = conn.execute(f'SELECT * FROM "{table_name}" LIMIT ?', (limit,))
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = [list(r) for r in cur.fetchall()]
            total = conn.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
            return {
                "name": table_name,
                "columns": cols,
                "rows": rows,
                "total_rows": total,
            }

    def run_readonly_sql(self, sql: str) -> Dict[str, Any]:
        cleaned = sql.strip().rstrip(";").strip()
        if not cleaned:
            raise ValueError("SQLクエリを入力してください。")

        # Strip leading line/block comments before checking statement keyword
        no_comments = re.sub(r"^\s*(--[^\n]*\n|/\*.*?\*/\s*)+", "", cleaned, flags=re.DOTALL).strip()
        first_word = no_comments.split()[0].upper() if no_comments else ""
        if first_word not in ("SELECT", "WITH", "EXPLAIN", "PRAGMA"):
            raise ValueError("セキュリティ保護のため、SELECT / WITH / EXPLAIN / PRAGMA の参照クエリのみ実行可能です。")

        # Disallow multiple statements
        if ";" in no_comments:
            raise ValueError("1回につき1つのSQL文のみ実行できます。")

        with self.connect_readonly() as conn:
            cur = conn.execute(cleaned)
            cols = [d[0] for d in cur.description] if cur.description else []
            raw_rows = cur.fetchmany(201)
            truncated = len(raw_rows) > 200
            rows = [list(r) for r in raw_rows[:200]]
            return {
                "columns": cols,
                "rows": rows,
                "row_count": len(rows),
                "truncated": truncated,
            }
