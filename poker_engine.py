"""
Texas Hold'em Poker Engine for Poker DB Studio.
Implements exact 5/6/7-card hand evaluation, full No-Limit Texas Hold'em betting
rounds, side-pot & split-pot calculation, and style-driven AI opponents.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


RANK_NAMES = {
    2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8",
    9: "9", 10: "10", 11: "J", 12: "Q", 13: "K", 14: "A",
}

HAND_RANK_NAMES_JA = {
    1: "ハイカード",
    2: "ワンペア",
    3: "ツーペア",
    4: "スリーカード",
    5: "ストレート",
    6: "フラッシュ",
    7: "フルハウス",
    8: "フォーカード",
    9: "ストレートフラッシュ",
    10: "ロイヤルフラッシュ",
}

SUIT_SYMBOLS = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}


@dataclass(frozen=True)
class Card:
    card_id: int
    suit: str   # 'S', 'H', 'D', 'C'
    rank: int   # 2..14 (14 = Ace)
    code: str   # e.g., 'AS', 'TD'
    label: str  # e.g., 'A♠', '10♦'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "card_id": self.card_id,
            "suit": self.suit,
            "rank": self.rank,
            "code": self.code,
            "label": self.label,
        }


def build_standard_deck() -> List[Card]:
    """Build the 52-card deck matching card_id 1..52 in seed.sql."""
    deck: List[Card] = []
    cid = 1
    rank_codes = {10: "T", 11: "J", 12: "Q", 13: "K", 14: "A"}
    for suit in ("S", "H", "D", "C"):
        for rank in range(2, 15):
            r_code = rank_codes.get(rank, str(rank))
            r_lbl = RANK_NAMES[rank]
            deck.append(Card(
                card_id=cid,
                suit=suit,
                rank=rank,
                code=f"{r_code}{suit}",
                label=f"{r_lbl}{SUIT_SYMBOLS[suit]}",
            ))
            cid += 1
    return deck


def _evaluate_five(cards: Tuple[Card, ...]) -> Tuple[int, Tuple[int, ...]]:
    """
    Evaluate exactly 5 cards.
    Returns (hand_rank_id [1..10], score_tuple).
    Higher score_tuple wins in Python tuple comparison.
    """
    ranks = sorted((c.rank for c in cards), reverse=True)
    suits = [c.suit for c in cards]
    is_flush = len(set(suits)) == 1

    # Check straight (including A-5-4-3-2 wheel)
    unique_ranks = sorted(set(ranks), reverse=True)
    is_straight = False
    straight_high = 0
    if len(unique_ranks) == 5:
        if unique_ranks[0] - unique_ranks[4] == 4:
            is_straight = True
            straight_high = unique_ranks[0]
        elif unique_ranks == [14, 5, 4, 3, 2]:
            is_straight = True
            straight_high = 5

    # Count frequencies
    counts: Dict[int, int] = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    # Sort groups by (count desc, rank desc)
    groups = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)

    if is_straight and is_flush:
        if straight_high == 14:
            return 10, (10, 14)
        return 9, (9, straight_high)

    if groups[0][1] == 4:
        return 8, (8, groups[0][0], groups[1][0])

    if groups[0][1] == 3 and groups[1][1] == 2:
        return 7, (7, groups[0][0], groups[1][0])

    if is_flush:
        return 6, (6, *ranks)

    if is_straight:
        return 5, (5, straight_high)

    if groups[0][1] == 3:
        kickers = [g[0] for g in groups[1:]]
        return 4, (4, groups[0][0], *kickers)

    if groups[0][1] == 2 and groups[1][1] == 2:
        pair_hi = max(groups[0][0], groups[1][0])
        pair_lo = min(groups[0][0], groups[1][0])
        kicker = groups[2][0]
        return 3, (3, pair_hi, pair_lo, kicker)

    if groups[0][1] == 2:
        kickers = [g[0] for g in groups[1:]]
        return 2, (2, groups[0][0], *kickers)

    return 1, (1, *ranks)


def format_hand_label(hand_rank_id: int, score: Tuple[int, ...]) -> str:
    """Create a descriptive Japanese label like 'ワンペア (A)' or 'フルハウス (K-9)'."""
    base = HAND_RANK_NAMES_JA[hand_rank_id]
    if hand_rank_id == 10:
        return base
    if hand_rank_id in (9, 5):
        return f"{base} ({RANK_NAMES[score[1]]}ハイ)"
    if hand_rank_id == 8:
        return f"{base} ({RANK_NAMES[score[1]]})"
    if hand_rank_id == 7:
        return f"{base} ({RANK_NAMES[score[1]]}-{RANK_NAMES[score[2]]})"
    if hand_rank_id == 6:
        return f"{base} ({RANK_NAMES[score[1]]}ハイ)"
    if hand_rank_id == 4:
        return f"{base} ({RANK_NAMES[score[1]]})"
    if hand_rank_id == 3:
        return f"{base} ({RANK_NAMES[score[1]]} & {RANK_NAMES[score[2]]})"
    if hand_rank_id == 2:
        return f"{base} ({RANK_NAMES[score[1]]})"
    return f"{base} ({RANK_NAMES[score[1]]})"


def evaluate_best_hand(cards: List[Card]) -> Tuple[int, Tuple[int, ...], List[Card], str]:
    """
    Evaluate the best 5-card hand from 5..7 cards.
    Returns (hand_rank_id, score_tuple, best_5_cards, ja_label).
    """
    if len(cards) < 5:
        raise ValueError(f"Need at least 5 cards to evaluate, got {len(cards)}")

    best_rank_id = 0
    best_score: Tuple[int, ...] = ()
    best_combo: Tuple[Card, ...] = ()

    for combo in itertools.combinations(cards, 5):
        rank_id, score = _evaluate_five(combo)
        if score > best_score:
            best_score = score
            best_rank_id = rank_id
            best_combo = combo

    return best_rank_id, best_score, list(best_combo), format_hand_label(best_rank_id, best_score)


def preflop_hand_strength(c1: Card, c2: Card) -> float:
    """
    Return normalized preflop strength in [0.0, 1.0] (inspired by Chen formula).
    """
    hi = max(c1.rank, c2.rank)
    lo = min(c1.rank, c2.rank)
    suited = c1.suit == c2.suit
    pair = hi == lo

    base_map = {14: 10.0, 13: 8.0, 12: 7.0, 11: 6.0}
    score = base_map.get(hi, hi / 2.0)

    if pair:
        score = max(5.0, score * 2.0)
    else:
        if suited:
            score += 2.0
        gap = hi - lo - 1
        if gap == 0:
            score += 0.5
        elif gap == 1:
            score -= 1.0
        elif gap == 2:
            score -= 2.0
        elif gap == 3:
            score -= 4.0
        else:
            score -= 5.0
        if gap <= 1 and hi < 12:
            score += 1.0

    # Normalize roughly from [-1, 20] -> [0.05, 1.0]
    norm = (score + 1.0) / 21.0
    return max(0.05, min(1.0, norm))


def postflop_hand_strength(hole: List[Card], board: List[Card]) -> float:
    """Estimate normalized postflop strength [0.0, 1.0] combining made hand + draw potential."""
    all_cards = hole + board
    rank_id, score, _, _ = evaluate_best_hand(all_cards)

    # Base score by made hand rank
    rank_base = {
        1: 0.16,
        2: 0.42,
        3: 0.68,
        4: 0.78,
        5: 0.85,
        6: 0.89,
        7: 0.94,
        8: 0.98,
        9: 0.99,
        10: 1.00,
    }[rank_id]

    # Refine One Pair using pair rank relative to board
    if rank_id == 2:
        pair_rank = score[1]
        board_ranks = [c.rank for c in board]
        max_board = max(board_ranks) if board_ranks else 14
        # Check if pair uses hole cards (vs board pair)
        hole_ranks = {c.rank for c in hole}
        if pair_rank in hole_ranks:
            if pair_rank >= max_board:
                rank_base = 0.58 + (pair_rank - 2) / 120.0
            else:
                rank_base = 0.42 + (pair_rank - 2) / 140.0
        else:
            rank_base = 0.28 + max(hole_ranks) / 140.0
    elif rank_id == 1:
        rank_base = 0.12 + max(c.rank for c in hole) / 120.0

    # Draw bonus on flop / turn
    if len(board) in (3, 4) and rank_id <= 2:
        suit_counts: Dict[str, int] = {}
        for c in all_cards:
            suit_counts[c.suit] = suit_counts.get(c.suit, 0) + 1
        if max(suit_counts.values()) == 4:
            rank_base += 0.14  # Flush draw
        uniq = sorted(set(c.rank for c in all_cards))
        if 14 in uniq:
            uniq = [1] + uniq
        for i in range(len(uniq) - 3):
            if uniq[i + 3] - uniq[i] <= 4:
                rank_base += 0.10  # Straight draw
                break

    return max(0.05, min(1.0, rank_base))


@dataclass
class SeatPlayer:
    player_id: int
    seat_no: int
    display_name: str
    player_type: str  # 'HUMAN' or 'AI'
    avatar_color: str
    stack: int
    ai_style: Optional[Dict[str, Any]] = None
    # Hand-scoped state
    position_id: int = 1
    position_code: str = "BTN"
    hole_cards: List[Card] = field(default_factory=list)
    starting_stack: int = 0
    street_bet: int = 0
    total_bet: int = 0
    chips_won: int = 0
    folded: bool = False
    folded_street: Optional[str] = None
    all_in: bool = False
    has_acted: bool = False
    vpip: bool = False
    pfr: bool = False
    final_hand_rank_id: Optional[int] = None
    best_hand_label: Optional[str] = None
    best_score: Optional[Tuple[int, ...]] = None
    is_winner: bool = False
    went_to_showdown: bool = False
    last_action_text: str = ""

    def reset_for_hand(self) -> None:
        self.hole_cards = []
        self.starting_stack = self.stack
        self.street_bet = 0
        self.total_bet = 0
        self.chips_won = 0
        self.folded = False
        self.folded_street = None
        self.all_in = False
        self.has_acted = False
        self.vpip = False
        self.pfr = False
        self.final_hand_rank_id = None
        self.best_hand_label = None
        self.best_score = None
        self.is_winner = False
        self.went_to_showdown = False
        self.last_action_text = ""


@dataclass
class HandActionRecord:
    player_id: int
    display_name: str
    street: str
    action_order: int
    action_type: str
    amount: int
    pot_after: int
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "player_id": self.player_id,
            "display_name": self.display_name,
            "street": self.street,
            "action_order": self.action_order,
            "action_type": self.action_type,
            "amount": self.amount,
            "pot_after": self.pot_after,
            "created_at": self.created_at,
        }


# Position mappings by active player count (ordered clockwise starting from BTN)
# Matches position_id in seed.sql: 1=BTN, 2=SB, 3=BB, 4=UTG, 5=HJ, 6=CO
POSITION_MAPS: Dict[int, List[Tuple[int, str]]] = {
    2: [(1, "BTN"), (3, "BB")],  # In heads-up, BTN posts SB
    3: [(1, "BTN"), (2, "SB"), (3, "BB")],
    4: [(1, "BTN"), (2, "SB"), (3, "BB"), (4, "UTG")],
    5: [(1, "BTN"), (2, "SB"), (3, "BB"), (4, "UTG"), (6, "CO")],
    6: [(1, "BTN"), (2, "SB"), (3, "BB"), (4, "UTG"), (5, "HJ"), (6, "CO")],
}


def distribute_pots(
    seats: List[SeatPlayer],
    dealer_seat_no: int,
) -> Dict[int, int]:
    """
    Calculate main pot and all side pots accurately, returning {player_id: chips_won}.
    Requires best_score populated for all non-folded players (unless only 1 player remains).
    """
    contribs = {s.player_id: s.total_bet for s in seats if s.total_bet > 0}
    if not contribs:
        return {}

    active = [s for s in seats if not s.folded]
    payouts: Dict[int, int] = {s.player_id: 0 for s in seats}

    # If everyone else folded, sole remaining player wins entire pot
    if len(active) == 1:
        payouts[active[0].player_id] = sum(contribs.values())
        return payouts

    levels = sorted(set(contribs.values()))
    prev_level = 0

    # Clockwise order from left of dealer for odd chip rule
    sorted_seats = sorted(seats, key=lambda s: s.seat_no)
    seat_order_ids = [
        s.player_id for s in sorted_seats if s.seat_no > dealer_seat_no
    ] + [
        s.player_id for s in sorted_seats if s.seat_no <= dealer_seat_no
    ]

    for lvl in levels:
        slice_size = lvl - prev_level
        pot_chunk = sum(
            min(c, lvl) - min(c, prev_level)
            for c in contribs.values()
            if c > prev_level
        )
        prev_level = lvl
        if pot_chunk <= 0:
            continue

        eligible = [s for s in active if s.total_bet >= lvl]
        if not eligible:
            # Should not happen unless an all-in player folded (impossible), fallback to active
            eligible = active

        best_score = max(s.best_score for s in eligible if s.best_score is not None)
        winners = [s for s in eligible if s.best_score == best_score]
        share = pot_chunk // len(winners)
        remainder = pot_chunk % len(winners)

        for w in winners:
            payouts[w.player_id] += share

        if remainder > 0:
            winner_ids = {w.player_id for w in winners}
            for pid in seat_order_ids:
                if pid in winner_ids and remainder > 0:
                    payouts[pid] += 1
                    remainder -= 1

    return payouts


class PokerTable:
    """Manages an active Texas Hold'em session and current hand state."""

    def __init__(
        self,
        session_id: int,
        variant: Dict[str, Any],
        seats: List[SeatPlayer],
        rng: Optional[random.Random] = None,
    ) -> None:
        self.session_id = session_id
        self.variant = variant
        self.small_blind: int = int(variant["small_blind"])
        self.big_blind: int = int(variant["big_blind"])
        self.buy_in: int = int(variant["buy_in"])
        self.seats: List[SeatPlayer] = sorted(seats, key=lambda s: s.seat_no)
        self.rng = rng or random.Random()

        self.hand_number: int = 0
        self.dealer_idx: int = -1
        self.hand_active: bool = False
        self.hand_completed: bool = False
        self.hand_saved: bool = False
        self.street: str = "PREFLOP"
        self.final_street: str = "PREFLOP"
        self.deck: List[Card] = []
        self.community_cards: List[Tuple[str, int, Card]] = []  # (street, deal_order, Card)
        self.actions: List[HandActionRecord] = []
        self.pot: int = 0
        self.current_bet: int = 0
        self.last_raise_size: int = self.big_blind
        self.turn_idx: Optional[int] = None
        self.hand_started_at: str = ""
        self.hand_ended_at: str = ""
        self.dealer_seat_no: int = 1
        self.showdown_summary: str = ""
        self.unlocked_achievements: List[Dict[str, Any]] = []
        self.last_saved_hand_id: Optional[int] = None

    def _now(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _active_seat_indices(self) -> List[int]:
        """Indices of seats with chips > 0 at start of hand."""
        return [i for i, s in enumerate(self.seats) if s.stack > 0]

    def _in_hand_indices(self) -> List[int]:
        return [i for i, s in enumerate(self.seats) if s.hole_cards and not s.folded]

    def _can_act_indices(self) -> List[int]:
        return [
            i for i, s in enumerate(self.seats)
            if s.hole_cards and not s.folded and not s.all_in
        ]

    def _next_idx_in(self, start_idx: int, allowed: List[int]) -> int:
        n = len(self.seats)
        for offset in range(1, n + 1):
            cand = (start_idx + offset) % n
            if cand in allowed:
                return cand
        return allowed[0]

    def refill_busted_ai(self) -> None:
        """Auto-rebuy busted AI players so the table stays lively."""
        for s in self.seats:
            if s.player_type == "AI" and s.stack < self.big_blind * 2:
                s.stack = self.buy_in

    def start_new_hand(self) -> Dict[str, Any]:
        """Deal a fresh hand, post blinds, and advance AI turns until human turn or end."""
        self.refill_busted_ai()

        active_indices = self._active_seat_indices()
        if len(active_indices) < 2:
            raise ValueError("プレイ続行には2名以上のチップ所持プレイヤーが必要です（リバイしてください）。")

        human_seats = [s for s in self.seats if s.player_type == "HUMAN"]
        if human_seats and human_seats[0].stack <= 0:
            raise ValueError("チップが0になりました。リバイ（チップ補充）を行ってください。")

        self.hand_number += 1
        self.hand_active = True
        self.hand_completed = False
        self.hand_saved = False
        self.street = "PREFLOP"
        self.final_street = "PREFLOP"
        self.community_cards = []
        self.actions = []
        self.pot = 0
        self.current_bet = 0
        self.last_raise_size = self.big_blind
        self.hand_started_at = self._now()
        self.hand_ended_at = ""
        self.showdown_summary = ""
        self.unlocked_achievements = []
        self.last_saved_hand_id = None

        for s in self.seats:
            s.reset_for_hand()

        # Rotate dealer button among active seats
        if self.dealer_idx == -1:
            self.dealer_idx = active_indices[0]
        else:
            self.dealer_idx = self._next_idx_in(self.dealer_idx, active_indices)
        self.dealer_seat_no = self.seats[self.dealer_idx].seat_no

        # Order active seats clockwise starting at dealer
        ordered_active: List[int] = [self.dealer_idx]
        cur = self.dealer_idx
        while len(ordered_active) < len(active_indices):
            cur = self._next_idx_in(cur, active_indices)
            ordered_active.append(cur)

        # Assign positions
        pos_list = POSITION_MAPS[len(ordered_active)]
        for seat_i, (pos_id, pos_code) in zip(ordered_active, pos_list):
            self.seats[seat_i].position_id = pos_id
            self.seats[seat_i].position_code = pos_code

        # Shuffle deck & deal 2 hole cards to each active seat
        self.deck = build_standard_deck()
        self.rng.shuffle(self.deck)
        for seat_i in ordered_active:
            self.seats[seat_i].hole_cards = [self.deck.pop(), self.deck.pop()]

        # Determine SB and BB indices
        if len(ordered_active) == 2:
            sb_idx = ordered_active[0]  # BTN posts SB in heads-up
            bb_idx = ordered_active[1]
            first_to_act = sb_idx
        else:
            sb_idx = ordered_active[1]
            bb_idx = ordered_active[2]
            first_to_act = ordered_active[3 % len(ordered_active)]

        # Post SB and BB
        self._post_blind(sb_idx, self.small_blind, "POST_SB")
        self._post_blind(bb_idx, self.big_blind, "POST_BB")
        self.current_bet = max(self.seats[sb_idx].street_bet, self.seats[bb_idx].street_bet)
        self.last_raise_size = self.big_blind

        # Set first actor
        can_act = self._can_act_indices()
        if len(can_act) <= 1:
            self.turn_idx = None
            self._run_out_board_and_finish()
        else:
            if first_to_act in can_act:
                self.turn_idx = first_to_act
            else:
                self.turn_idx = self._next_idx_in(first_to_act, can_act)
            self._advance_ai_turns()

        return self.get_state()

    def _record_action(self, seat: SeatPlayer, action_type: str, amount: int) -> None:
        self.actions.append(HandActionRecord(
            player_id=seat.player_id,
            display_name=seat.display_name,
            street=self.street,
            action_order=len(self.actions) + 1,
            action_type=action_type,
            amount=amount,
            pot_after=self.pot,
            created_at=self._now(),
        ))

    def _post_blind(self, idx: int, blind_amount: int, action_type: str) -> None:
        seat = self.seats[idx]
        paid = min(seat.stack, blind_amount)
        seat.stack -= paid
        seat.street_bet += paid
        seat.total_bet += paid
        self.pot += paid
        if seat.stack == 0:
            seat.all_in = True
        seat.last_action_text = f"{'SB' if action_type == 'POST_SB' else 'BB'} {paid}"
        self._record_action(seat, action_type, paid)

    def get_legal_actions(self, seat_idx: int) -> Dict[str, Any]:
        """Compute legal actions and bet bounds for the given seat."""
        seat = self.seats[seat_idx]
        to_call = max(0, self.current_bet - seat.street_bet)
        can_check = to_call == 0
        can_call = to_call > 0 and seat.stack > 0
        call_amount = min(to_call, seat.stack)

        min_raise_to = max(self.current_bet + self.last_raise_size, self.big_blind)
        max_raise_to = seat.street_bet + seat.stack
        can_raise = seat.stack > to_call and max_raise_to > self.current_bet

        if can_raise and min_raise_to > max_raise_to:
            min_raise_to = max_raise_to

        return {
            "can_fold": True,
            "can_check": can_check,
            "can_call": can_call,
            "call_amount": call_amount,
            "can_raise": can_raise,
            "raise_label": "BET" if self.current_bet == 0 else "RAISE",
            "min_raise_to": min_raise_to,
            "max_raise_to": max_raise_to,
            "can_all_in": seat.stack > 0,
            "all_in_to": max_raise_to,
            "pot": self.pot,
        }

    def apply_human_action(self, action_type: str, target_amount: Optional[int] = None) -> Dict[str, Any]:
        """Apply an action from the human player and advance AI / streets."""
        if not self.hand_active or self.turn_idx is None:
            raise ValueError("現在アクション可能なターンではありません。")

        seat = self.seats[self.turn_idx]
        if seat.player_type != "HUMAN":
            raise ValueError("現在はあなたのターンではありません。")

        self._apply_action(self.turn_idx, action_type.upper(), target_amount)
        if self.hand_active:
            self._advance_ai_turns()
        return self.get_state()

    def _apply_action(self, idx: int, action_type: str, target_amount: Optional[int] = None) -> None:
        seat = self.seats[idx]
        legal = self.get_legal_actions(idx)
        to_call = max(0, self.current_bet - seat.street_bet)

        if action_type == "FOLD":
            seat.folded = True
            seat.folded_street = self.street
            seat.has_acted = True
            seat.last_action_text = "フォールド"
            self._record_action(seat, "FOLD", 0)

        elif action_type == "CHECK":
            if not legal["can_check"]:
                raise ValueError("チェックできません（コールが必要です）。")
            seat.has_acted = True
            seat.last_action_text = "チェック"
            self._record_action(seat, "CHECK", 0)

        elif action_type == "CALL":
            if not legal["can_call"]:
                if legal["can_check"]:
                    self._apply_action(idx, "CHECK", 0)
                    return
                raise ValueError("コールできません。")
            paid = min(to_call, seat.stack)
            seat.stack -= paid
            seat.street_bet += paid
            seat.total_bet += paid
            self.pot += paid
            seat.has_acted = True
            if self.street == "PREFLOP":
                seat.vpip = True
            if seat.stack == 0:
                seat.all_in = True
                seat.last_action_text = f"オールイン ({seat.street_bet})"
                self._record_action(seat, "ALL_IN", paid)
            else:
                seat.last_action_text = f"コール ({paid})"
                self._record_action(seat, "CALL", paid)

        elif action_type in ("BET", "RAISE", "ALL_IN"):
            if action_type == "ALL_IN":
                raise_to = seat.street_bet + seat.stack
            else:
                if not legal["can_raise"]:
                    raise ValueError("ベット/レイズできません。")
                if target_amount is None:
                    raise_to = legal["min_raise_to"]
                else:
                    raise_to = int(target_amount)
                    raise_to = max(legal["min_raise_to"], min(legal["max_raise_to"], raise_to))

            paid = max(0, raise_to - seat.street_bet)
            paid = min(paid, seat.stack)
            prev_current = self.current_bet
            seat.stack -= paid
            seat.street_bet += paid
            seat.total_bet += paid
            self.pot += paid

            is_full_raise = (seat.street_bet - prev_current) >= self.last_raise_size
            if seat.street_bet > self.current_bet:
                if is_full_raise or prev_current == 0:
                    self.last_raise_size = max(self.big_blind, seat.street_bet - prev_current)
                self.current_bet = seat.street_bet
                # Re-open action for other active non-all-in players
                for other_i, other in enumerate(self.seats):
                    if other_i != idx and other.hole_cards and not other.folded and not other.all_in:
                        other.has_acted = False

            seat.has_acted = True
            if self.street == "PREFLOP":
                seat.vpip = True
                seat.pfr = True

            if seat.stack == 0:
                seat.all_in = True
                seat.last_action_text = f"オールイン ({seat.street_bet})"
                self._record_action(seat, "ALL_IN", paid)
            elif prev_current == 0:
                seat.last_action_text = f"ベット ({seat.street_bet})"
                self._record_action(seat, "BET", paid)
            else:
                seat.last_action_text = f"レイズ ({seat.street_bet})"
                self._record_action(seat, "RAISE", paid)
        else:
            raise ValueError(f"不正なアクションです: {action_type}")

        # Advance turn or street
        self._post_action_transition(idx)

    def _post_action_transition(self, last_actor_idx: int) -> None:
        in_hand = self._in_hand_indices()
        if len(in_hand) == 1:
            # Everyone else folded!
            self._finish_hand(showdown=False)
            return

        can_act = self._can_act_indices()
        # Check if betting round is complete
        round_done = all(
            self.seats[i].has_acted and self.seats[i].street_bet == self.current_bet
            for i in can_act
        )

        if round_done or len(can_act) == 0:
            # If fewer than 2 players can still make bets (others are all-in), run out the board!
            if len(can_act) <= 1 and self.street != "RIVER":
                self._run_out_board_and_finish()
            else:
                self._advance_street()
        else:
            # Move to next player who can act
            next_idx = self._next_idx_in(last_actor_idx, can_act)
            self.turn_idx = next_idx

    def _advance_street(self) -> None:
        if self.street == "PREFLOP":
            self.street = "FLOP"
            self.deck.pop()  # burn
            for order in (1, 2, 3):
                self.community_cards.append(("FLOP", order, self.deck.pop()))
        elif self.street == "FLOP":
            self.street = "TURN"
            self.deck.pop()  # burn
            self.community_cards.append(("TURN", 4, self.deck.pop()))
        elif self.street == "TURN":
            self.street = "RIVER"
            self.deck.pop()  # burn
            self.community_cards.append(("RIVER", 5, self.deck.pop()))
        elif self.street == "RIVER":
            self._finish_hand(showdown=True)
            return

        # Reset street bets & acted flags
        self.current_bet = 0
        self.last_raise_size = self.big_blind
        for s in self.seats:
            s.street_bet = 0
            s.has_acted = False
            if not s.folded and not s.all_in:
                s.last_action_text = ""

        can_act = self._can_act_indices()
        if len(can_act) <= 1:
            self._run_out_board_and_finish()
            return

        # First to act postflop is first active player clockwise from dealer
        self.turn_idx = self._next_idx_in(self.dealer_idx, can_act)

    def _run_out_board_and_finish(self) -> None:
        while len(self.community_cards) < 5:
            if len(self.community_cards) == 0:
                self.street = "FLOP"
                self.deck.pop()
                for order in (1, 2, 3):
                    self.community_cards.append(("FLOP", order, self.deck.pop()))
            elif len(self.community_cards) == 3:
                self.street = "TURN"
                self.deck.pop()
                self.community_cards.append(("TURN", 4, self.deck.pop()))
            elif len(self.community_cards) == 4:
                self.street = "RIVER"
                self.deck.pop()
                self.community_cards.append(("RIVER", 5, self.deck.pop()))
        self._finish_hand(showdown=True)

    def _finish_hand(self, showdown: bool) -> None:
        self.hand_active = False
        self.hand_completed = True
        self.turn_idx = None
        self.hand_ended_at = self._now()
        self.final_street = "SHOWDOWN" if showdown else self.street

        board = [c for _, _, c in self.community_cards]
        in_hand = [s for s in self.seats if s.hole_cards and not s.folded]

        # Evaluate hands only for players who stayed in until flop/showdown without folding
        for s in self.seats:
            if not s.hole_cards:
                continue
            if showdown and not s.folded:
                s.went_to_showdown = True
            if len(board) >= 3 and not s.folded:
                rank_id, score, _, label = evaluate_best_hand(s.hole_cards + board)
                s.final_hand_rank_id = rank_id
                s.best_score = score
                s.best_hand_label = label

        payouts = distribute_pots([s for s in self.seats if s.hole_cards], self.dealer_seat_no)

        winner_names: List[str] = []
        for s in self.seats:
            if not s.hole_cards:
                continue
            won = payouts.get(s.player_id, 0)
            s.chips_won = won
            s.stack += won
            if won > 0:
                s.is_winner = True
                if showdown and s.best_hand_label:
                    winner_names.append(f"{s.display_name}（{s.best_hand_label} / +{won}）")
                else:
                    winner_names.append(f"{s.display_name}（+{won}）")

        if showdown:
            self.showdown_summary = "ショーダウン勝者: " + "・".join(winner_names)
        else:
            self.showdown_summary = "全員フォールドにより勝利: " + "・".join(winner_names)

    def _advance_ai_turns(self) -> None:
        safety = 0
        while self.hand_active and self.turn_idx is not None and safety < 80:
            safety += 1
            seat = self.seats[self.turn_idx]
            if seat.player_type == "HUMAN":
                break
            action_type, amount = self._choose_ai_action(self.turn_idx)
            self._apply_action(self.turn_idx, action_type, amount)

    def _choose_ai_action(self, idx: int) -> Tuple[str, Optional[int]]:
        """Style-driven AI decision making using ai_styles parameters."""
        seat = self.seats[idx]
        style = seat.ai_style or {"tightness": 0.55, "aggression": 0.55, "bluff_rate": 0.15}
        tightness = float(style["tightness"])
        aggression = float(style["aggression"])
        bluff_rate = float(style["bluff_rate"])

        legal = self.get_legal_actions(idx)
        to_call = legal["call_amount"]
        pot_odds = to_call / (self.pot + to_call) if (self.pot + to_call) > 0 else 0.0

        board = [c for _, _, c in self.community_cards]
        if self.street == "PREFLOP":
            strength = preflop_hand_strength(seat.hole_cards[0], seat.hole_cards[1])
            # Position bonus for BTN / CO
            if seat.position_code in ("BTN", "CO"):
                strength = min(1.0, strength + 0.06)
        else:
            strength = postflop_hand_strength(seat.hole_cards, board)

        # Add slight noise so AI isn't robotic
        effective = strength + self.rng.uniform(-0.07, 0.07)
        play_threshold = 0.18 + tightness * 0.34  # 0.28 (loose) .. 0.48 (nit)
        raise_threshold = 0.56 + (1.0 - aggression) * 0.22
        is_bluffing = self.rng.random() < (bluff_rate * 0.55)

        # Avoid infinite re-raise loops
        street_raises = sum(
            1 for a in self.actions
            if a.street == self.street and a.action_type in ("BET", "RAISE", "ALL_IN")
        )

        # Facing no bet (can check)
        if legal["can_check"]:
            if legal["can_raise"] and street_raises < 2 and (effective >= raise_threshold or is_bluffing):
                bet_mult = self.rng.choice([0.5, 0.66, 0.75, 1.0])
                target = max(
                    legal["min_raise_to"],
                    int(self.pot * bet_mult) if self.pot > 0 else self.big_blind * 2,
                )
                # Round to multiple of SB
                target = max(legal["min_raise_to"], (target // self.small_blind) * self.small_blind)
                target = min(legal["max_raise_to"], target)
                return ("BET" if self.current_bet == 0 else "RAISE"), target
            return "CHECK", 0

        # Facing a bet
        # Huge raise/all-in check
        call_ratio = to_call / max(1, seat.stack)

        # Strong hand -> raise or call
        if effective >= raise_threshold and legal["can_raise"] and street_raises < 2 and self.rng.random() < aggression:
            raise_to = max(
                legal["min_raise_to"],
                self.current_bet + max(self.last_raise_size, int(self.pot * 0.6)),
            )
            raise_to = min(legal["max_raise_to"], (raise_to // self.small_blind) * self.small_blind)
            raise_to = max(legal["min_raise_to"], raise_to)
            return "RAISE", raise_to

        # Occasional bluff-raise
        if is_bluffing and legal["can_raise"] and street_raises < 1 and call_ratio < 0.25:
            return "RAISE", legal["min_raise_to"]

        # Decide call vs fold using hand strength, tightness, and pot odds
        required = max(play_threshold, pot_odds + tightness * 0.18)
        if call_ratio > 0.6 and effective < 0.62:
            return "FOLD", 0

        if effective >= required or (to_call <= self.big_blind and effective >= play_threshold - 0.12):
            return "CALL", to_call

        return "FOLD", 0

    def get_state(self, reveal_all: bool = False) -> Dict[str, Any]:
        """Serialize current table state for the frontend."""
        show_all = reveal_all or self.hand_completed
        human_turn = (
            self.hand_active
            and self.turn_idx is not None
            and self.seats[self.turn_idx].player_type == "HUMAN"
        )
        legal = self.get_legal_actions(self.turn_idx) if human_turn and self.turn_idx is not None else None

        seats_data = []
        for idx, s in enumerate(self.seats):
            can_see_cards = (
                s.player_type == "HUMAN"
                or (show_all and not s.folded)
                or reveal_all
            )
            hole_serialized = (
                [c.to_dict() for c in s.hole_cards]
                if (s.hole_cards and can_see_cards)
                else ([{"hidden": True}, {"hidden": True}] if s.hole_cards else [])
            )
            seats_data.append({
                "player_id": s.player_id,
                "seat_no": s.seat_no,
                "display_name": s.display_name,
                "player_type": s.player_type,
                "avatar_color": s.avatar_color,
                "ai_style_name": s.ai_style["style_name"] if s.ai_style else None,
                "stack": s.stack,
                "position_code": s.position_code,
                "is_dealer": idx == self.dealer_idx,
                "is_turn": self.hand_active and idx == self.turn_idx,
                "hole_cards": hole_serialized,
                "street_bet": s.street_bet,
                "total_bet": s.total_bet,
                "chips_won": s.chips_won,
                "net_profit": s.chips_won - s.total_bet,
                "folded": s.folded,
                "all_in": s.all_in,
                "is_winner": s.is_winner,
                "best_hand_label": s.best_hand_label if (show_all or s.player_type == "HUMAN") else None,
                "last_action_text": s.last_action_text,
            })

        # Compute live current hand rank hint for human player if flop is out
        human_hand_hint = None
        board = [c for _, _, c in self.community_cards]
        for s in self.seats:
            if s.player_type == "HUMAN" and s.hole_cards and not s.folded and len(board) >= 3:
                _, _, _, lbl = evaluate_best_hand(s.hole_cards + board)
                human_hand_hint = lbl

        return {
            "session_id": self.session_id,
            "variant": self.variant,
            "hand_number": self.hand_number,
            "hand_id": self.last_saved_hand_id,
            "hand_active": self.hand_active,
            "hand_completed": self.hand_completed,
            "street": self.street,
            "final_street": self.final_street,
            "pot": self.pot,
            "current_bet": self.current_bet,
            "small_blind": self.small_blind,
            "big_blind": self.big_blind,
            "community_cards": [
                {"street": st, "deal_order": order, **c.to_dict()}
                for st, order, c in self.community_cards
            ],
            "seats": seats_data,
            "actions": [a.to_dict() for a in self.actions],
            "human_turn": human_turn,
            "legal_actions": legal,
            "human_hand_hint": human_hand_hint,
            "showdown_summary": self.showdown_summary,
            "unlocked_achievements": self.unlocked_achievements,
        }
