# データベース課題制作レポート：Poker DB Studio

## 1. 課題概要と制作目的

本課題では、関係データベース（RDBMS）の設計・正規化・トランザクション管理・SQL集計を実践的に活用したアプリケーションとして、**テキサスホールデムポーカー対戦およびトータル戦績分析 Web アプリケーション「Poker DB Studio」** を制作した。

- **使用 DBMS**: SQLite 3（`PRAGMA foreign_keys = ON` により外部キー制約を厳格適用）
- **使用言語・技術**: Python 3（標準ライブラリ `sqlite3`・`http.server` のみで動作、外部パッケージ依存なし）／ HTML5・CSS3・Vanilla JavaScript
- **アプリ形式**: Web アプリケーション（ローカル HTTP サーバー経由でブラウザから利用）
- **データベース規模**: **15テーブル**（第3正規形: 3NF）・**5ビュー**・**2トリガー**・**10インデックス**

---

## 2. システム構成

```
poker-db-app/
├── schema.sql               # 15テーブル・10インデックス・2トリガー・5ビューのDDL
├── seed.sql                 # マスタ初期データ（52枚のカード、10種類の役、AIスタイル等）
├── poker_engine.py          # テキサスホールデム進行エンジン・7枚役判定・サイドポット計算・AI思考
├── db.py                    # SQLite3永続化層・ACIDトランザクション・戦績集計クエリ・参照専用SQL実行
├── server.py                # REST API & 静的ファイル配信サーバー（外部依存ゼロ）
├── static/
│   ├── index.html           # 4画面構成UI（対戦テーブル / トータル戦績 / 履歴リプレイ / DB・SQL）
│   ├── style.css            # カジノテーブル & 分析UIデザイン
│   └── app.js               # フロントエンド描画・SVG収支グラフ・リプレイ・SQL実行
├── tests/
│   └── test_poker_and_db.py # 役判定・サイドポット・15テーブル整合性・SQL安全性テスト
└── REPORT.md                # 本レポート
```

---

## 3. ER図（Entity-Relationship Diagram）

```mermaid
erDiagram
    ai_styles ||--o{ players : "defines style"
    game_variants ||--o{ sessions : "configures"
    players ||--o{ sessions : "hosts"
    sessions ||--o{ session_seats : "has seats"
    players ||--o{ session_seats : "sits at"
    sessions ||--o{ hands : "contains"
    hands ||--o{ hand_players : "participates"
    players ||--o{ hand_players : "plays"
    positions ||--o{ hand_players : "assigned"
    cards ||--o{ hand_players : "hole_card_1 / hole_card_2"
    hand_ranks ||--o{ hand_players : "evaluates to"
    hands ||--o{ community_cards : "deals board"
    cards ||--o{ community_cards : "is card"
    hands ||--o{ hand_actions : "logs action"
    players ||--o{ hand_actions : "acts"
    players ||--o{ chip_transactions : "owns ledger"
    sessions ||--o{ chip_transactions : "relates to"
    hands ||--o{ chip_transactions : "relates to"
    players ||--o{ player_achievements : "earns"
    achievements ||--o{ player_achievements : "catalog"
    hands ||--o{ player_achievements : "unlocked in"
```

---

## 4. テーブル設計一覧（全15テーブル）

マスタデータ（6テーブル）、エンティティ・セッション管理（3テーブル）、ゲームプレイ・トランザクション記録（5テーブル）、多対多交差テーブル（1テーブル）の計15テーブルで構成し、すべて**第3正規形（3NF）**を満たすよう設計した。

| # | テーブル名 | 分類 | 役割 | 主な主キー / 外部キー / 制約 |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `ai_styles` | マスタ | AIプレイスタイル定義（タイト度・アグレッション・ブラフ率） | PK: `ai_style_id`, UNIQUE: `style_code`, CHECK(0.0〜1.0) |
| 2 | `players` | エンティティ | 人間・AIプレイヤー情報およびバンクロール残高 | PK: `player_id`, FK: `ai_style_id`→`ai_styles`, CHECK(HUMAN時はNULL/AI時は必須) |
| 3 | `game_variants` | マスタ | テーブルルール設定（SB/BB・バイイン・最大人数） | PK: `variant_id`, CHECK(`big_blind > small_blind`) |
| 4 | `cards` | マスタ | トランプ52枚マスタ（スート・ランク・表示コード） | PK: `card_id`, UNIQUE(`suit`, `rank`), CHECK(`rank BETWEEN 2 AND 14`) |
| 5 | `hand_ranks` | マスタ | ポーカー役10種マスタ（ハイカード〜ロイヤルフラッシュ） | PK: `hand_rank_id`, UNIQUE: `rank_order`, `rank_code` |
| 6 | `positions` | マスタ | ポジション6種マスタ（BTN, SB, BB, UTG, HJ, CO） | PK: `position_id`, UNIQUE: `position_code`, `seat_order` |
| 7 | `sessions` | セッション | 1回の着席〜キャッシュアウト単位の対戦セッション | PK: `session_id`, FK: `variant_id`, `host_player_id` |
| 8 | `session_seats` | 関連 | セッション×プレイヤーの着席席番号・初期/現在スタック | PK: `session_seat_id`, FK: `session_id`, `player_id`, UNIQUE(`session_id`, `seat_no`) |
| 9 | `hands` | 取引・履歴 | 1局ごとの基本情報（ポット総額・ディーラー席・終了ストリート） | PK: `hand_id`, FK: `session_id`, UNIQUE(`session_id`, `hand_number`) |
| 10 | `hand_players` | 取引・履歴 | 各局・各プレイヤーの手札2枚・ポジション・収支・最終役・VPIP/PFR | PK: `hand_player_id`, FK: `hand_id`, `player_id`, `position_id`, `cards`×2, `hand_ranks`, CHECK(`hole_card_1_id <> hole_card_2_id`) |
| 11 | `community_cards` | 取引・履歴 | 場の共通カード最大5枚（フロップ3・ターン1・リバー1） | PK: `community_card_id`, FK: `hand_id`, `card_id`, UNIQUE(`hand_id`, `deal_order`), UNIQUE(`hand_id`, `card_id`) |
| 12 | `hand_actions` | 取引・履歴 | ストリート別の全ベッティング行動ログ（時系列） | PK: `action_id`, FK: `hand_id`, `player_id`, UNIQUE(`hand_id`, `action_order`) |
| 13 | `chip_transactions` | 台帳 | バイイン・リバイ・ハンド収支・キャッシュアウトの入出金履歴 | PK: `transaction_id`, FK: `player_id`, `session_id`, `hand_id` |
| 14 | `achievements` | マスタ | 実績マスタ（初勝利、10ハンド達成、ストレート勝利など10種） | PK: `achievement_id`, UNIQUE: `code` |
| 15 | `player_achievements` | 交差 | プレイヤー×実績の獲得記録（達成ハンドID・日時を保持） | PK: `player_achievement_id`, FK: `player_id`, `achievement_id`, `hand_id`, UNIQUE(`player_id`, `achievement_id`) |

### 正規化に関する設計判断

1. **第1正規形（1NF）**: 1ハンドのコミュニティカード（最大5枚）やアクション列をカンマ区切り文字列にせず、それぞれ `community_cards`・`hand_actions` テーブルに行単位で分解した。
2. **第2正規形（2NF）**: セッション×プレイヤー間の属性（着席番号・リバイ総額・スタック）を `session_seats` に、ハンド×プレイヤー間の属性（手札・VPIP・PFR・収支）を `hand_players` に分離し、部分関数従属を排除した。
3. **第3正規形（3NF）**: AIの性格パラメータ（`tightness`, `aggression`, `bluff_rate`）を `players` から `ai_styles` へ、役名やスート・ランク文字列を `hand_ranks`・`cards`・`positions` マスタへ分離し、推移的関数従属を完全に排除した。

---

## 5. ビュー・トリガー・インデックス・トランザクション設計

### 5.1 ビュー（5ビュー）
複雑な集計・結合クエリを再利用可能なビューとして定義し、戦績画面とSQLエクスプローラから直接参照している。
- `v_player_total_stats`: 総ハンド数・勝利数・勝率・総収支・平均収支・最大勝利/損失・VPIP・PFR・WTSD・W$SD・最高成立役
- `v_player_hand_rank_stats`: プレイヤー別・役別の成立回数・勝率・累計収支
- `v_player_position_stats`: プレイヤー別・ポジション別の参加率・勝率・収支
- `v_session_summary`: セッション単位のルール名・ハンド数・キャッシュアウト後収支
- `v_hand_history_detail`: 手札・ボード・最終役・収支を結合したハンド履歴一覧

### 5.2 トリガー（2トリガー）
- `trg_hands_completed_increment` / `trg_hands_status_updated`: `hands` テーブルに `status = 'COMPLETED'` のレコードが挿入・更新された際、親テーブル `sessions.hands_played` を自動的に再計算して整合性を保つ。

### 5.3 ACID トランザクション制御
1ハンド終了時の `save_completed_hand()` では、単一の SQLite トランザクション内で以下7テーブルへの書き込みを一括コミットしている（途中でエラーが発生した場合は全体ロールバック）：
`hands` → `community_cards` → `hand_players` → `session_seats` → `chip_transactions` → `hand_actions` → `player_achievements`

---

## 6. 主な戦績集計 SQL クエリ例

### ① ウィンドウ関数によるハンド別累計収支推移
```sql
SELECT
    ROW_NUMBER() OVER (ORDER BY h.ended_at ASC, h.hand_id ASC) AS seq,
    h.hand_id,
    hp.net_profit,
    SUM(hp.net_profit) OVER (ORDER BY h.ended_at ASC, h.hand_id ASC) AS cumulative_profit,
    hr.rank_name_ja AS hand_rank
FROM hand_players hp
JOIN hands h ON h.hand_id = hp.hand_id AND h.status = 'COMPLETED'
LEFT JOIN hand_ranks hr ON hr.hand_rank_id = hp.final_hand_rank_id
WHERE hp.player_id = 1
ORDER BY seq ASC;
```

### ② 自己結合（Self-JOIN）による AI 対戦相手別戦績
```sql
SELECT
    opp_p.display_name AS opponent_name,
    a.style_name,
    COUNT(*) AS shared_hands,
    SUM(CASE WHEN me.is_winner = 1 THEN 1 ELSE 0 END) AS my_wins,
    SUM(CASE WHEN opp.is_winner = 1 THEN 1 ELSE 0 END) AS opp_wins,
    SUM(me.net_profit) AS my_net_in_shared_hands
FROM hand_players me
JOIN hand_players opp ON opp.hand_id = me.hand_id AND opp.player_id <> me.player_id
JOIN hands h ON h.hand_id = me.hand_id AND h.status = 'COMPLETED'
JOIN players opp_p ON opp_p.player_id = opp.player_id
LEFT JOIN ai_styles a ON a.ai_style_id = opp_p.ai_style_id
WHERE me.player_id = 1
GROUP BY opp_p.player_id
ORDER BY shared_hands DESC;
```

---

## 7. アプリケーション機能一覧と起動方法

### 主な機能
1. **対戦テーブル（テキサスホールデム）**: 3種類のレート選択、1〜5名の個性異なるAIとの対戦、プリフロップ〜ショーダウンの完全ルール（サイドポット・スプリットポット対応）、ライブ役ヒント表示、リバイ、キャッシュアウト。
2. **トータル戦績**: 6種のKPIカード、SVG累計収支グラフ、VPIP/PFR/WTSD/W$SD分析、ポジション別戦績、成立役別分布、AI対戦相手別戦績、獲得実績、チップ取引台帳。
3. **履歴・リプレイ**: セッション単位の絞り込み、ハンド一覧、個別ハンドのボード・全員の手札・ストリート別アクション履歴リプレイ。
4. **DB設計・SQLエクスプローラ**: 全15テーブル・5ビューの行数・主キー/外部キー構造・生データ閲覧、参照専用モード（SQLite `mode=ro`）による安全な任意 `SELECT` クエリ実行。

### 起動・テスト手順
```bash
# アプリケーション起動（標準ライブラリのみ、インストール不要）
cd poker-db-app
python3 server.py --port 8000
# ブラウザで http://localhost:8000 を開く

# 自動テスト実行（役判定・サイドポット・15テーブル検証・SQL安全性）
python3 -m unittest discover -s tests -v
```
