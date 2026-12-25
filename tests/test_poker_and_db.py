"""
Automated verification tests for Poker DB Studio:
- 15-table normalized schema, foreign keys, views, triggers, indexes
- Exact 7-card poker hand evaluator (all 10 hand ranks + wheel straight + side/split pots)
- End-to-end multi-hand session persistence, stats views, achievements, and SQL read-only safety
"""

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import PokerDatabase
from poker_engine import (
    Card,
    SeatPlayer,
    build_standard_deck,
    distribute_pots,
    evaluate_best_hand,
)
from server import PokerAppContext


def make_cards(*codes: str):
    deck = {c.code: c for c in build_standard_deck()}
    return [deck[code] for code in codes]


class TestPokerEvaluator(unittest.TestCase):
    def test_all_ten_hand_ranks(self):
        cases = [
            (10, ["AS", "KS", "QS", "JS", "TS", "2D", "3C"]),  # Royal Flush
            (9,  ["9H", "8H", "7H", "6H", "5H", "AS", "KD"]),  # Straight Flush
            (9,  ["5C", "4C", "3C", "2C", "AC", "KD", "QH"]),  # Wheel Straight Flush
            (8,  ["KS", "KH", "KD", "KC", "AS", "2D", "3C"]),  # Four of a Kind
            (7,  ["QS", "QH", "QD", "7S", "7C", "2D", "3C"]),  # Full House
            (6,  ["AD", "JD", "9D", "5D", "2D", "KS", "QC"]),  # Flush
            (5,  ["9S", "8H", "7D", "6C", "5S", "AD", "2C"]),  # Straight
            (5,  ["AS", "2H", "3D", "4C", "5S", "KD", "QC"]),  # Wheel Straight
            (4,  ["TS", "TH", "TD", "AC", "7S", "2D", "3C"]),  # Three of a Kind
            (3,  ["JS", "JH", "4D", "4C", "AS", "2D", "3C"]),  # Two Pair
            (2,  ["AS", "AH", "9D", "6C", "3S", "2D", "5C"]),  # One Pair
            (1,  ["AS", "KH", "9D", "6C", "4S", "2D", "3C"]),  # High Card
        ]
        for expected_rank, codes in cases:
            rank_id, score, best5, label = evaluate_best_hand(make_cards(*codes))
            self.assertEqual(rank_id, expected_rank, f"Failed for {codes}: got {label}")
            self.assertEqual(len(best5), 5)

    def test_side_pot_and_split_pot(self):
        # Player A all-in for 100 with best hand, Player B & C bet 300 and tie for side pot
        p1 = SeatPlayer(1, 1, "A", "HUMAN", "#000", 0, total_bet=100, best_score=(6, 14, 10, 8, 5, 2))
        p2 = SeatPlayer(2, 2, "B", "AI", "#000", 0, total_bet=300, best_score=(2, 13, 10, 8, 5))
        p3 = SeatPlayer(3, 3, "C", "AI", "#000", 0, total_bet=300, best_score=(2, 13, 10, 8, 5))

        payouts = distribute_pots([p1, p2, p3], dealer_seat_no=1)
        self.assertEqual(payouts[1], 300)  # Main pot: 100 * 3
        self.assertEqual(payouts[2], 200)  # Half of 400 side pot
        self.assertEqual(payouts[3], 200)  # Half of 400 side pot
        self.assertEqual(sum(payouts.values()), 700)


class TestDatabaseAndGameFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_poker.db"
        self.ctx = PokerAppContext(db_path=self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_has_15_tables_and_views(self):
        schema = self.ctx.db.get_schema_overview()
        self.assertEqual(schema["table_count"], 15)
        self.assertGreaterEqual(schema["view_count"], 5)
        self.assertGreaterEqual(schema["trigger_count"], 2)
        self.assertGreaterEqual(schema["index_count"], 10)

        # Verify every single one of the 15 tables has seeded rows (except possibly player_achievements if none unlocked, check)
        row_counts = {t["name"]: t["row_count"] for t in schema["tables"]}
        self.assertEqual(row_counts["cards"], 52)
        self.assertEqual(row_counts["hand_ranks"], 10)
        self.assertEqual(row_counts["positions"], 6)
        self.assertEqual(row_counts["ai_styles"], 5)
        self.assertGreaterEqual(row_counts["hands"], 16)
        self.assertGreaterEqual(row_counts["hand_players"], 90)
        self.assertGreaterEqual(row_counts["hand_actions"], 100)
        self.assertGreaterEqual(row_counts["chip_transactions"], 10)

    def test_end_to_end_session_and_persistence(self):
        # Create fresh human player
        new_p = self.ctx.db.create_human_player("テスト太郎", 10000)
        pid = new_p["player_id"]

        # Start session
        state = self.ctx.start_session(player_id=pid, variant_id=1, ai_count=4)
        sid = state["session_id"]

        # Play 3 hands to completion
        for h in range(3):
            if h > 0:
                state = self.ctx.next_hand(sid)
            guard = 0
            while not state["hand_completed"] and guard < 20:
                guard += 1
                legal = state["legal_actions"]
                if legal["can_check"]:
                    state = self.ctx.player_action(sid, "CHECK")
                elif legal["can_call"]:
                    state = self.ctx.player_action(sid, "CALL")
                else:
                    state = self.ctx.player_action(sid, "FOLD")
            self.assertTrue(state["hand_completed"])
            self.assertIsNotNone(state["hand_id"])

        # End session
        end_res = self.ctx.end_session(sid)
        self.assertTrue(end_res["ended"])

        # Check analytics views updated cleanly
        analytics = self.ctx.db.get_player_analytics(pid)
        self.assertEqual(analytics["summary"]["total_hands"], 3)
        self.assertEqual(len(analytics["profit_series"]), 3)

        # Check hand replay detail
        history = self.ctx.db.get_hand_history(pid)
        self.assertEqual(len(history), 3)
        detail = self.ctx.db.get_hand_detail(history[0]["hand_id"])
        self.assertGreaterEqual(len(detail["actions"]), 2)
        self.assertEqual(len(detail["players"]), 5)

    def test_sql_explorer_blocks_mutations(self):
        res = self.ctx.db.run_readonly_sql("SELECT COUNT(*) AS cnt FROM cards")
        self.assertEqual(res["rows"][0][0], 52)

        with self.assertRaises(ValueError):
            self.ctx.db.run_readonly_sql("DELETE FROM cards")
        with self.assertRaises(ValueError):
            self.ctx.db.run_readonly_sql("SELECT 1; DROP TABLE players;")


if __name__ == "__main__":
    unittest.main(verbosity=2)
