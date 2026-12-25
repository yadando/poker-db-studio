-- ============================================================================
-- Poker DB Studio — 関係データベース スキーマ定義 (SQLite3)
-- テーブル数: 15テーブル (第3正規形: 3NF)
-- ビュー数: 5ビュー / トリガー: 1個 / インデックス: 10個
-- ============================================================================

PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------------------
-- 1. AIプレイスタイルマスタ (ai_styles)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_styles (
    ai_style_id INTEGER PRIMARY KEY AUTOINCREMENT,
    style_code  TEXT NOT NULL UNIQUE,
    style_name  TEXT NOT NULL,
    tightness   REAL NOT NULL CHECK (tightness >= 0.0 AND tightness <= 1.0),
    aggression  REAL NOT NULL CHECK (aggression >= 0.0 AND aggression <= 1.0),
    bluff_rate  REAL NOT NULL CHECK (bluff_rate >= 0.0 AND bluff_rate <= 1.0),
    description TEXT NOT NULL
);

-- ----------------------------------------------------------------------------
-- 2. プレイヤーマスタ (players)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS players (
    player_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    username     TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    player_type  TEXT NOT NULL CHECK (player_type IN ('HUMAN', 'AI')),
    ai_style_id  INTEGER REFERENCES ai_styles(ai_style_id) ON DELETE SET NULL,
    avatar_color TEXT NOT NULL DEFAULT '#2b6cb0',
    bankroll     INTEGER NOT NULL DEFAULT 10000 CHECK (bankroll >= 0),
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (
        (player_type = 'HUMAN' AND ai_style_id IS NULL) OR
        (player_type = 'AI' AND ai_style_id IS NOT NULL)
    )
);

-- ----------------------------------------------------------------------------
-- 3. ゲームルール・テーブル設定マスタ (game_variants)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS game_variants (
    variant_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    variant_code TEXT NOT NULL UNIQUE,
    variant_name TEXT NOT NULL UNIQUE,
    small_blind  INTEGER NOT NULL CHECK (small_blind > 0),
    big_blind    INTEGER NOT NULL CHECK (big_blind > small_blind),
    buy_in       INTEGER NOT NULL CHECK (buy_in >= big_blind * 10),
    max_seats    INTEGER NOT NULL DEFAULT 6 CHECK (max_seats BETWEEN 2 AND 9),
    description  TEXT NOT NULL
);

-- ----------------------------------------------------------------------------
-- 4. トランプカードマスタ (cards) — 52枚
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cards (
    card_id INTEGER PRIMARY KEY,
    suit    TEXT NOT NULL CHECK (suit IN ('S', 'H', 'D', 'C')),
    rank    INTEGER NOT NULL CHECK (rank BETWEEN 2 AND 14),
    code    TEXT NOT NULL UNIQUE,
    label   TEXT NOT NULL,
    UNIQUE (suit, rank)
);

-- ----------------------------------------------------------------------------
-- 5. ポーカー役マスタ (hand_ranks) — 10種類
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hand_ranks (
    hand_rank_id INTEGER PRIMARY KEY,
    rank_order   INTEGER NOT NULL UNIQUE CHECK (rank_order BETWEEN 1 AND 10),
    rank_code    TEXT NOT NULL UNIQUE,
    rank_name_ja TEXT NOT NULL UNIQUE,
    rank_name_en TEXT NOT NULL,
    description  TEXT NOT NULL
);

-- ----------------------------------------------------------------------------
-- 6. ポジションマスタ (positions) — 6ポジション
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS positions (
    position_id      INTEGER PRIMARY KEY,
    position_code    TEXT NOT NULL UNIQUE,
    position_name_ja TEXT NOT NULL,
    seat_order       INTEGER NOT NULL UNIQUE CHECK (seat_order BETWEEN 1 AND 9),
    description      TEXT NOT NULL
);

-- ----------------------------------------------------------------------------
-- 7. プレイセッション (sessions)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    session_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    variant_id     INTEGER NOT NULL REFERENCES game_variants(variant_id) ON DELETE RESTRICT,
    host_player_id INTEGER NOT NULL REFERENCES players(player_id) ON DELETE RESTRICT,
    started_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ended_at       TEXT,
    status         TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'COMPLETED')),
    hands_played   INTEGER NOT NULL DEFAULT 0 CHECK (hands_played >= 0)
);

-- ----------------------------------------------------------------------------
-- 8. セッション着席情報 (session_seats) — sessions × players の関連テーブル
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS session_seats (
    session_seat_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    player_id       INTEGER NOT NULL REFERENCES players(player_id) ON DELETE RESTRICT,
    seat_no         INTEGER NOT NULL CHECK (seat_no BETWEEN 1 AND 9),
    initial_stack   INTEGER NOT NULL CHECK (initial_stack >= 0),
    current_stack   INTEGER NOT NULL CHECK (current_stack >= 0),
    total_rebuy     INTEGER NOT NULL DEFAULT 0 CHECK (total_rebuy >= 0),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (session_id, seat_no),
    UNIQUE (session_id, player_id)
);

-- ----------------------------------------------------------------------------
-- 9. ハンド (hands) — 1局ごとの基本情報
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hands (
    hand_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     INTEGER NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    hand_number    INTEGER NOT NULL CHECK (hand_number > 0),
    dealer_seat_no INTEGER NOT NULL CHECK (dealer_seat_no BETWEEN 1 AND 9),
    small_blind    INTEGER NOT NULL CHECK (small_blind > 0),
    big_blind      INTEGER NOT NULL CHECK (big_blind > small_blind),
    pot_total      INTEGER NOT NULL DEFAULT 0 CHECK (pot_total >= 0),
    final_street   TEXT NOT NULL DEFAULT 'PREFLOP'
                   CHECK (final_street IN ('PREFLOP', 'FLOP', 'TURN', 'RIVER', 'SHOWDOWN')),
    status         TEXT NOT NULL DEFAULT 'IN_PROGRESS'
                   CHECK (status IN ('IN_PROGRESS', 'COMPLETED')),
    started_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ended_at       TEXT,
    UNIQUE (session_id, hand_number)
);

-- ----------------------------------------------------------------------------
-- 10. ハンド参加プレイヤー戦績 (hand_players)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hand_players (
    hand_player_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    hand_id            INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
    player_id          INTEGER NOT NULL REFERENCES players(player_id) ON DELETE RESTRICT,
    seat_no            INTEGER NOT NULL CHECK (seat_no BETWEEN 1 AND 9),
    position_id        INTEGER NOT NULL REFERENCES positions(position_id) ON DELETE RESTRICT,
    hole_card_1_id     INTEGER NOT NULL REFERENCES cards(card_id) ON DELETE RESTRICT,
    hole_card_2_id     INTEGER NOT NULL REFERENCES cards(card_id) ON DELETE RESTRICT,
    starting_stack     INTEGER NOT NULL CHECK (starting_stack >= 0),
    total_bet          INTEGER NOT NULL DEFAULT 0 CHECK (total_bet >= 0),
    chips_won          INTEGER NOT NULL DEFAULT 0 CHECK (chips_won >= 0),
    net_profit         INTEGER NOT NULL DEFAULT 0,
    final_hand_rank_id INTEGER REFERENCES hand_ranks(hand_rank_id) ON DELETE RESTRICT,
    best_hand_label    TEXT,
    went_to_showdown   INTEGER NOT NULL DEFAULT 0 CHECK (went_to_showdown IN (0, 1)),
    is_winner          INTEGER NOT NULL DEFAULT 0 CHECK (is_winner IN (0, 1)),
    vpip               INTEGER NOT NULL DEFAULT 0 CHECK (vpip IN (0, 1)),
    pfr                INTEGER NOT NULL DEFAULT 0 CHECK (pfr IN (0, 1)),
    folded_street      TEXT CHECK (folded_street IS NULL OR folded_street IN ('PREFLOP', 'FLOP', 'TURN', 'RIVER')),
    UNIQUE (hand_id, player_id),
    CHECK (hole_card_1_id <> hole_card_2_id)
);

-- ----------------------------------------------------------------------------
-- 11. コミュニティカード (community_cards) — 場の共通カード最大5枚
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS community_cards (
    community_card_id INTEGER PRIMARY KEY AUTOINCREMENT,
    hand_id           INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
    card_id           INTEGER NOT NULL REFERENCES cards(card_id) ON DELETE RESTRICT,
    street            TEXT NOT NULL CHECK (street IN ('FLOP', 'TURN', 'RIVER')),
    deal_order        INTEGER NOT NULL CHECK (deal_order BETWEEN 1 AND 5),
    UNIQUE (hand_id, deal_order),
    UNIQUE (hand_id, card_id)
);

-- ----------------------------------------------------------------------------
-- 12. ハンド内アクション履歴 (hand_actions)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hand_actions (
    action_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    hand_id      INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
    player_id    INTEGER NOT NULL REFERENCES players(player_id) ON DELETE RESTRICT,
    street       TEXT NOT NULL CHECK (street IN ('PREFLOP', 'FLOP', 'TURN', 'RIVER')),
    action_order INTEGER NOT NULL CHECK (action_order > 0),
    action_type  TEXT NOT NULL CHECK (
        action_type IN ('POST_SB', 'POST_BB', 'FOLD', 'CHECK', 'CALL', 'BET', 'RAISE', 'ALL_IN')
    ),
    amount       INTEGER NOT NULL DEFAULT 0 CHECK (amount >= 0),
    pot_after    INTEGER NOT NULL DEFAULT 0 CHECK (pot_after >= 0),
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (hand_id, action_order)
);

-- ----------------------------------------------------------------------------
-- 13. チップ取引台帳 (chip_transactions)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chip_transactions (
    transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id      INTEGER NOT NULL REFERENCES players(player_id) ON DELETE RESTRICT,
    session_id     INTEGER REFERENCES sessions(session_id) ON DELETE SET NULL,
    hand_id        INTEGER REFERENCES hands(hand_id) ON DELETE SET NULL,
    tx_type        TEXT NOT NULL CHECK (
        tx_type IN ('INITIAL_GRANT', 'BUY_IN', 'REBUY', 'CASH_OUT', 'HAND_NET')
    ),
    amount         INTEGER NOT NULL,
    balance_after  INTEGER NOT NULL CHECK (balance_after >= 0),
    note           TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- ----------------------------------------------------------------------------
-- 14. 実績マスタ (achievements)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS achievements (
    achievement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT NOT NULL UNIQUE,
    title          TEXT NOT NULL,
    description    TEXT NOT NULL,
    category       TEXT NOT NULL CHECK (category IN ('VOLUME', 'PROFIT', 'HAND_RANK', 'STYLE')),
    threshold      INTEGER NOT NULL DEFAULT 1 CHECK (threshold >= 0)
);

-- ----------------------------------------------------------------------------
-- 15. プレイヤー獲得実績 (player_achievements) — players × achievements 交差テーブル
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS player_achievements (
    player_achievement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id             INTEGER NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    achievement_id        INTEGER NOT NULL REFERENCES achievements(achievement_id) ON DELETE CASCADE,
    hand_id               INTEGER REFERENCES hands(hand_id) ON DELETE SET NULL,
    unlocked_at           TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (player_id, achievement_id)
);

-- ============================================================================
-- インデックス定義 (検索・集計高速化)
-- ============================================================================
CREATE INDEX IF NOT EXISTS idx_sessions_host ON sessions(host_player_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_session_seats_session ON session_seats(session_id);
CREATE INDEX IF NOT EXISTS idx_hands_session ON hands(session_id, hand_number);
CREATE INDEX IF NOT EXISTS idx_hand_players_player ON hand_players(player_id, hand_id);
CREATE INDEX IF NOT EXISTS idx_hand_players_hand ON hand_players(hand_id);
CREATE INDEX IF NOT EXISTS idx_hand_players_rank ON hand_players(final_hand_rank_id);
CREATE INDEX IF NOT EXISTS idx_hand_players_pos ON hand_players(position_id);
CREATE INDEX IF NOT EXISTS idx_community_cards_hand ON community_cards(hand_id, deal_order);
CREATE INDEX IF NOT EXISTS idx_hand_actions_hand ON hand_actions(hand_id, action_order);
CREATE INDEX IF NOT EXISTS idx_chip_tx_player ON chip_transactions(player_id, created_at DESC);

-- ============================================================================
-- トリガー定義 (整合性維持)
-- ============================================================================
CREATE TRIGGER IF NOT EXISTS trg_hands_completed_increment
AFTER INSERT ON hands
WHEN NEW.status = 'COMPLETED'
BEGIN
    UPDATE sessions
    SET hands_played = (
        SELECT COUNT(*) FROM hands
        WHERE session_id = NEW.session_id AND status = 'COMPLETED'
    )
    WHERE session_id = NEW.session_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_hands_status_updated
AFTER UPDATE OF status ON hands
WHEN NEW.status = 'COMPLETED' AND OLD.status <> 'COMPLETED'
BEGIN
    UPDATE sessions
    SET hands_played = (
        SELECT COUNT(*) FROM hands
        WHERE session_id = NEW.session_id AND status = 'COMPLETED'
    )
    WHERE session_id = NEW.session_id;
END;

-- ============================================================================
-- ビュー定義 (戦績集計用 5ビュー)
-- ============================================================================

-- View 1: プレイヤー別トータル戦績
CREATE VIEW IF NOT EXISTS v_player_total_stats AS
SELECT
    p.player_id,
    p.username,
    p.display_name,
    p.player_type,
    p.bankroll,
    COALESCE(COUNT(hp.hand_player_id), 0) AS total_hands,
    COALESCE(SUM(hp.is_winner), 0) AS hands_won,
    CASE
        WHEN COUNT(hp.hand_player_id) > 0
        THEN ROUND(100.0 * SUM(hp.is_winner) / COUNT(hp.hand_player_id), 1)
        ELSE 0.0
    END AS win_rate_pct,
    COALESCE(SUM(hp.net_profit), 0) AS total_net_profit,
    COALESCE(ROUND(AVG(hp.net_profit), 1), 0.0) AS avg_profit_per_hand,
    COALESCE(MAX(hp.net_profit), 0) AS biggest_win,
    COALESCE(MIN(hp.net_profit), 0) AS biggest_loss,
    CASE
        WHEN COUNT(hp.hand_player_id) > 0
        THEN ROUND(100.0 * SUM(hp.vpip) / COUNT(hp.hand_player_id), 1)
        ELSE 0.0
    END AS vpip_pct,
    CASE
        WHEN COUNT(hp.hand_player_id) > 0
        THEN ROUND(100.0 * SUM(hp.pfr) / COUNT(hp.hand_player_id), 1)
        ELSE 0.0
    END AS pfr_pct,
    CASE
        WHEN COUNT(hp.hand_player_id) > 0
        THEN ROUND(100.0 * SUM(hp.went_to_showdown) / COUNT(hp.hand_player_id), 1)
        ELSE 0.0
    END AS wtsd_pct,
    CASE
        WHEN SUM(hp.went_to_showdown) > 0
        THEN ROUND(100.0 * SUM(CASE WHEN hp.went_to_showdown = 1 AND hp.is_winner = 1 THEN 1 ELSE 0 END) / SUM(hp.went_to_showdown), 1)
        ELSE 0.0
    END AS wsd_pct,
    (
        SELECT hr.rank_name_ja
        FROM hand_players hp2
        JOIN hand_ranks hr ON hr.hand_rank_id = hp2.final_hand_rank_id
        WHERE hp2.player_id = p.player_id
        ORDER BY hr.rank_order DESC
        LIMIT 1
    ) AS best_hand_rank
FROM players p
LEFT JOIN hand_players hp ON hp.player_id = p.player_id
LEFT JOIN hands h ON h.hand_id = hp.hand_id AND h.status = 'COMPLETED'
GROUP BY p.player_id;

-- View 2: プレイヤー別・役別戦績
CREATE VIEW IF NOT EXISTS v_player_hand_rank_stats AS
SELECT
    hp.player_id,
    hr.hand_rank_id,
    hr.rank_order,
    hr.rank_name_ja,
    hr.rank_name_en,
    COUNT(*) AS occurrences,
    SUM(hp.is_winner) AS wins,
    ROUND(100.0 * SUM(hp.is_winner) / COUNT(*), 1) AS win_rate_pct,
    SUM(hp.net_profit) AS total_net_profit
FROM hand_players hp
JOIN hands h ON h.hand_id = hp.hand_id AND h.status = 'COMPLETED'
JOIN hand_ranks hr ON hr.hand_rank_id = hp.final_hand_rank_id
GROUP BY hp.player_id, hr.hand_rank_id;

-- View 3: プレイヤー別・ポジション別戦績
CREATE VIEW IF NOT EXISTS v_player_position_stats AS
SELECT
    hp.player_id,
    pos.position_id,
    pos.position_code,
    pos.position_name_ja,
    pos.seat_order,
    COUNT(*) AS hands_played,
    SUM(hp.is_winner) AS hands_won,
    ROUND(100.0 * SUM(hp.is_winner) / COUNT(*), 1) AS win_rate_pct,
    ROUND(100.0 * SUM(hp.vpip) / COUNT(*), 1) AS vpip_pct,
    ROUND(100.0 * SUM(hp.pfr) / COUNT(*), 1) AS pfr_pct,
    SUM(hp.net_profit) AS total_net_profit,
    ROUND(AVG(hp.net_profit), 1) AS avg_net_profit
FROM hand_players hp
JOIN hands h ON h.hand_id = hp.hand_id AND h.status = 'COMPLETED'
JOIN positions pos ON pos.position_id = hp.position_id
GROUP BY hp.player_id, pos.position_id;

-- View 4: セッション別サマリ
CREATE VIEW IF NOT EXISTS v_session_summary AS
SELECT
    s.session_id,
    s.host_player_id,
    p.display_name AS host_name,
    gv.variant_name,
    gv.small_blind,
    gv.big_blind,
    s.started_at,
    s.ended_at,
    s.status,
    s.hands_played,
    ss.initial_stack AS host_initial_stack,
    ss.current_stack AS host_current_stack,
    ss.total_rebuy AS host_total_rebuy,
    (ss.current_stack - ss.initial_stack - ss.total_rebuy) AS host_session_profit,
    (SELECT COUNT(*) FROM session_seats ss2 WHERE ss2.session_id = s.session_id) AS seat_count
FROM sessions s
JOIN players p ON p.player_id = s.host_player_id
JOIN game_variants gv ON gv.variant_id = s.variant_id
LEFT JOIN session_seats ss ON ss.session_id = s.session_id AND ss.player_id = s.host_player_id;

-- View 5: ハンド履歴詳細ビュー
CREATE VIEW IF NOT EXISTS v_hand_history_detail AS
SELECT
    h.hand_id,
    h.session_id,
    h.hand_number,
    gv.variant_name,
    h.small_blind,
    h.big_blind,
    h.pot_total,
    h.final_street,
    h.started_at,
    h.ended_at,
    hp.player_id,
    p.display_name,
    pos.position_code,
    c1.code AS hole_card_1_code,
    c1.label AS hole_card_1_label,
    c2.code AS hole_card_2_code,
    c2.label AS hole_card_2_label,
    hp.total_bet,
    hp.chips_won,
    hp.net_profit,
    hp.is_winner,
    hp.went_to_showdown,
    hp.vpip,
    hp.pfr,
    hp.folded_street,
    hr.rank_name_ja AS final_hand_rank,
    hp.best_hand_label,
    (
        SELECT GROUP_CONCAT(cc_card.code, ' ')
        FROM (
            SELECT c.code
            FROM community_cards cc
            JOIN cards c ON c.card_id = cc.card_id
            WHERE cc.hand_id = h.hand_id
            ORDER BY cc.deal_order
        ) cc_card
    ) AS board_cards
FROM hands h
JOIN sessions s ON s.session_id = h.session_id
JOIN game_variants gv ON gv.variant_id = s.variant_id
JOIN hand_players hp ON hp.hand_id = h.hand_id
JOIN players p ON p.player_id = hp.player_id
JOIN positions pos ON pos.position_id = hp.position_id
JOIN cards c1 ON c1.card_id = hp.hole_card_1_id
JOIN cards c2 ON c2.card_id = hp.hole_card_2_id
LEFT JOIN hand_ranks hr ON hr.hand_rank_id = hp.final_hand_rank_id
WHERE h.status = 'COMPLETED';
