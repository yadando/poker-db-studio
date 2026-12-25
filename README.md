# Poker DB Studio

データベース課題制作として開発した、**15テーブル構成（第3正規形: 3NF）の SQLite3 関係データベース**を用いたテキサスホールデムポーカー対戦＆トータル戦績分析 Web アプリケーションです。

## 主な特徴

- **外部パッケージ不要**: Python 3 標準ライブラリ（`sqlite3`・`http.server`）のみで起動可能
- **15テーブル + 5ビュー + 2トリガー + 10インデックス**: 外部キー制約（`PRAGMA foreign_keys = ON`）・CHECK制約・ACIDトランザクションを実装
- **4画面構成の Web UI**:
  1. **対戦テーブル**: テキサスホールデム（最大6人卓・3レート・スタイル別AI・サイドポット/スプリットポット対応）
  2. **トータル戦績**: 累計収支・勝率・VPIP/PFR/WTSD・SVG累計収支グラフ・ポジション別/役別/対戦相手別戦績・実績・チップ取引台帳
  3. **履歴・リプレイ**: セッション絞り込み、個別ハンドのボード・全員の手札・ストリート別アクション履歴
  4. **DB設計・SQL**: 全15テーブル/5ビューの構造・生データ閲覧、参照専用 `SELECT` クエリ実行

## 起動方法

```bash
git clone https://github.com/yadando/poker-db-studio.git
cd poker-db-studio
python3 server.py --port 8000
```

ブラウザで `http://localhost:8000` を開くとすぐにプレイ・戦績閲覧ができます（初回起動時に `poker_studio.db` が自動生成され、マスタデータとサンプル履歴が登録されます）。

## テスト実行

```bash
python3 -m unittest discover -s tests -v
```

## 課題レポート

ER図・全15テーブル定義・正規化の根拠・SQLクエリ解説は [REPORT.md](./REPORT.md) にまとめています。
