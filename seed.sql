-- ============================================================================
-- Poker DB Studio — マスタ初期データ (seed.sql)
-- ============================================================================

PRAGMA foreign_keys = ON;

-- 1. AIプレイスタイルマスタ (5種類)
INSERT OR IGNORE INTO ai_styles (ai_style_id, style_code, style_name, tightness, aggression, bluff_rate, description) VALUES
(1, 'TAG', 'タイト・アグレッシブ', 0.72, 0.78, 0.16, '厳選した強いハンドで積極的にレイズを仕掛ける王道スタイル。'),
(2, 'LAG', 'ルース・アグレッシブ', 0.35, 0.85, 0.30, '広いハンドレンジで参加し、ブラフを交えて主導権を握る攻撃型。'),
(3, 'NIT', '堅実派（ニット）',       0.86, 0.45, 0.05, 'プレミアムハンド以外ではほぼ降りる超慎重派。'),
(4, 'CALLING', 'コーリングステーション', 0.30, 0.28, 0.06, 'フォールドが少なく、ドローや中位ペアでもコールしやすい粘り型。'),
(5, 'BALANCED', 'バランス型',         0.58, 0.62, 0.18, 'ポジションとポットオッズをバランス良く判断する万能型。');

-- 2. プレイヤーマスタ (人間1名 + AI 5名)
INSERT OR IGNORE INTO players (player_id, username, display_name, player_type, ai_style_id, avatar_color, bankroll) VALUES
(1, 'player1', 'あなた (Player1)', 'HUMAN', NULL, '#c9a24b', 10000),
(2, 'ai_kenji', 'ケンジ',           'AI',    1,    '#2b6cb0', 25000),
(3, 'ai_reina', 'レイナ',           'AI',    2,    '#b83254', 25000),
(4, 'ai_takumi', 'タクミ',          'AI',    3,    '#2f855a', 25000),
(5, 'ai_mio', 'ミオ',               'AI',    4,    '#b7791f', 25000),
(6, 'ai_sora', 'ソラ',              'AI',    5,    '#4c51bf', 25000);

-- 3. ゲームルール・テーブル設定マスタ (3種類)
INSERT OR IGNORE INTO game_variants (variant_id, variant_code, variant_name, small_blind, big_blind, buy_in, max_seats, description) VALUES
(1, 'CASUAL',   'カジュアル (SB 10 / BB 20)',    10,  20,  1000, 6, '初心者向け。低レートで気軽にテキサスホールデムをプレイ。'),
(2, 'STANDARD', 'スタンダード (SB 25 / BB 50)',  25,  50,  2500, 6, '標準的な50BBスタックでの本格的なキャッシュゲーム。'),
(3, 'HIGH',     'ハイローラー (SB 100 / BB 200)', 100, 200, 5000, 6, 'ハイステークス卓。大胆なベットとスリリングなオールイン勝負。');

-- 4. トランプカードマスタ (52枚: S=♠, H=♥, D=♦, C=♣ / rank 2..14)
INSERT OR IGNORE INTO cards (card_id, suit, rank, code, label) VALUES
-- Spades (1..13)
(1,  'S', 2,  '2S', '2♠'), (2,  'S', 3,  '3S', '3♠'), (3,  'S', 4,  '4S', '4♠'),
(4,  'S', 5,  '5S', '5♠'), (5,  'S', 6,  '6S', '6♠'), (6,  'S', 7,  '7S', '7♠'),
(7,  'S', 8,  '8S', '8♠'), (8,  'S', 9,  '9S', '9♠'), (9,  'S', 10, 'TS', '10♠'),
(10, 'S', 11, 'JS', 'J♠'), (11, 'S', 12, 'QS', 'Q♠'), (12, 'S', 13, 'KS', 'K♠'),
(13, 'S', 14, 'AS', 'A♠'),
-- Hearts (14..26)
(14, 'H', 2,  '2H', '2♥'), (15, 'H', 3,  '3H', '3♥'), (16, 'H', 4,  '4H', '4♥'),
(17, 'H', 5,  '5H', '5♥'), (18, 'H', 6,  '6H', '6♥'), (19, 'H', 7,  '7H', '7♥'),
(20, 'H', 8,  '8H', '8♥'), (21, 'H', 9,  '9H', '9♥'), (22, 'H', 10, 'TH', '10♥'),
(23, 'H', 11, 'JH', 'J♥'), (24, 'H', 12, 'QH', 'Q♥'), (25, 'H', 13, 'KH', 'K♥'),
(26, 'H', 14, 'AH', 'A♥'),
-- Diamonds (27..39)
(27, 'D', 2,  '2D', '2♦'), (28, 'D', 3,  '3D', '3♦'), (29, 'D', 4,  '4D', '4♦'),
(30, 'D', 5,  '5D', '5♦'), (31, 'D', 6,  '6D', '6♦'), (32, 'D', 7,  '7D', '7♦'),
(33, 'D', 8,  '8D', '8♦'), (34, 'D', 9,  '9D', '9♦'), (35, 'D', 10, 'TD', '10♦'),
(36, 'D', 11, 'JD', 'J♦'), (37, 'D', 12, 'QD', 'Q♦'), (38, 'D', 13, 'KD', 'K♦'),
(39, 'D', 14, 'AD', 'A♦'),
-- Clubs (40..52)
(40, 'C', 2,  '2C', '2♣'), (41, 'C', 3,  '3C', '3♣'), (42, 'C', 4,  '4C', '4♣'),
(43, 'C', 5,  '5C', '5♣'), (44, 'C', 6,  '6C', '6♣'), (45, 'C', 7,  '7C', '7♣'),
(46, 'C', 8,  '8C', '8♣'), (47, 'C', 9,  '9C', '9♣'), (48, 'C', 10, 'TC', '10♣'),
(49, 'C', 11, 'JC', 'J♣'), (50, 'C', 12, 'QC', 'Q♣'), (51, 'C', 13, 'KC', 'K♣'),
(52, 'C', 14, 'AC', 'A♣');

-- 5. ポーカー役マスタ (10種類)
INSERT OR IGNORE INTO hand_ranks (hand_rank_id, rank_order, rank_code, rank_name_ja, rank_name_en, description) VALUES
(1,  1,  'HIGH_CARD',       'ハイカード',         'High Card',       '役が成立していない状態。最も高いカードで勝負。'),
(2,  2,  'ONE_PAIR',        'ワンペア',           'One Pair',        '同じ数字のカードが2枚揃った役。'),
(3,  3,  'TWO_PAIR',        'ツーペア',           'Two Pair',        '同じ数字のペアが2組揃った役。'),
(4,  4,  'THREE_OF_A_KIND', 'スリーカード',       'Three of a Kind', '同じ数字のカードが3枚揃った役。'),
(5,  5,  'STRAIGHT',        'ストレート',         'Straight',        'スートを問わず数字が5枚連続する役。'),
(6,  6,  'FLUSH',           'フラッシュ',         'Flush',           '同じスートのカードが5枚揃った役。'),
(7,  7,  'FULL_HOUSE',      'フルハウス',         'Full House',      'スリーカード1組とワンペア1組の組み合わせ。'),
(8,  8,  'FOUR_OF_A_KIND',  'フォーカード',       'Four of a Kind',  '同じ数字のカードが4枚揃った役。'),
(9,  9,  'STRAIGHT_FLUSH',  'ストレートフラッシュ', 'Straight Flush',  '同じスートで数字が5枚連続する強力な役。'),
(10, 10, 'ROYAL_FLUSH',     'ロイヤルフラッシュ', 'Royal Flush',     '同スートの10・J・Q・K・Aが揃う最強の役。');

-- 6. ポジションマスタ (6ポジション)
INSERT OR IGNORE INTO positions (position_id, position_code, position_name_ja, seat_order, description) VALUES
(1, 'BTN', 'ボタン (ディーラー)',   1, 'フロップ以降で最後にアクションできる最有利ポジション。'),
(2, 'SB',  'スモールブラインド',   2, '強制ベット(SB)を支払う。フロップ以降は最初にアクション。'),
(3, 'BB',  'ビッグブラインド',     3, '強制ベット(BB)を支払う。プリフロップ最後にアクション。'),
(4, 'UTG', 'アンダー・ザ・ガン',   4, 'プリフロップ最初にアクションするアーリーポジション。'),
(5, 'HJ',  'ハイジャック',         5, 'ミドル〜レイトポジション。攻撃的なレイズの起点。'),
(6, 'CO',  'カットオフ',           6, 'ボタンの1つ手前。BTNに次ぐ有利なポジション。');

-- 7. 実績マスタ (10種類)
INSERT OR IGNORE INTO achievements (achievement_id, code, title, description, category, threshold) VALUES
(1,  'FIRST_WIN',       '初勝利',             'ポーカーで初めてポットを獲得する',               'VOLUME',    1),
(2,  'HANDS_10',        'テーブル常連',       '累計10ハンド以上プレイする',                     'VOLUME',    10),
(3,  'HANDS_30',        'ベテランプレイヤー', '累計30ハンド以上プレイする',                     'VOLUME',    30),
(4,  'PROFIT_500',      'プラス収支の波',     '累計純利益が +500 チップに到達する',             'PROFIT',    500),
(5,  'BIG_POT_400',     'ビッグポット制覇',   '1ハンドで 400 チップ以上のポットを獲得する',     'PROFIT',    400),
(6,  'MAKE_STRAIGHT',   'ストレートマスター', 'ストレート以上の役で勝利する',                   'HAND_RANK', 5),
(7,  'MAKE_FLUSH',      'フラッシュハンター', 'フラッシュ以上の役で勝利する',                   'HAND_RANK', 6),
(8,  'MAKE_FULL_HOUSE', 'フルハウス達成',     'フルハウス以上の役で勝利する',                   'HAND_RANK', 7),
(9,  'ALL_IN_WIN',      'オールイン勝者',     'オールインを宣言したハンドで勝利する',           'STYLE',     1),
(10, 'NO_SHOWDOWN_WIN', '見事なプレッシャー', 'ショーダウン前に相手全員を降ろして勝利する',     'STYLE',     1);

-- 8. 初期バンクロール付与トランザクション (未登録の場合のみ)
INSERT INTO chip_transactions (player_id, session_id, hand_id, tx_type, amount, balance_after, note)
SELECT p.player_id, NULL, NULL, 'INITIAL_GRANT', p.bankroll, p.bankroll, '初期バンクロール付与'
FROM players p
WHERE NOT EXISTS (
    SELECT 1 FROM chip_transactions ct
    WHERE ct.player_id = p.player_id AND ct.tx_type = 'INITIAL_GRANT'
);
