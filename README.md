# AI ヘアスタイルアドバイザー

顔写真をアップロードすると、YouCam API で顔型・髪色を分析し、ルールベースで似合うヘアスタイル・ヘアカラーを推薦して、試着画像まで生成する Web アプリです。LLM は使わず、顔分析の結果を決定論的なルールエンジンで処理します。

> 解説記事: https://zenn.dev/arufian/articles/3a39ddce549f82

## 構成

- **Backend**: FastAPI（`backend/`） — YouCam API クライアントと推薦エンジン
- **Frontend**: 単一の `frontend/index.html`（依存ライブラリなし）
- **推薦ロジック**: `backend/recommendation.py` — 顔型ルール × テンプレートのキーワードマッチング

使用する YouCam API:

| API | 役割 |
|---|---|
| AI Face Attributes & Ratio Analyzer | 顔型・年齢・髪色・目の形などを解析 |
| AI Hair Style Virtual Try-On | テンプレート取得・ヘアスタイル試着 |
| AI Hair Color Virtual Try-On | ヘアカラー試着（プリセット） |

## セットアップ

```bash
# 1. 依存パッケージをインストール
pip install -r backend/requirements.txt

# 2. APIキーを設定（.env.example をコピー）
cp .env.example .env
# .env を編集して YOUCAM_API_KEY を設定

# 3. サーバー起動
python -m uvicorn backend.main:app --reload
```

ブラウザで http://localhost:8000 を開きます。

YouCam API の無料ユニットは [PerfectCorp](https://yce.perfectcorp.com/) から取得できます。

## テスト

テストには**自分で用意した正面顔写真**をリポジトリ直下に `sample.jpg` として置いてください（顔写真はコミットしないよう `.gitignore` 済み）。

```bash
# API疎通テスト（顔分析→テンプレート→試着）
python e2e_test.py

# E2Eテスト（Playwright）
npm install
npx playwright test
```

> **注意**: 顔分析API（顔型・年齢・性別）は**正面を向いた顔写真**を前提とします。横・上・下を向いた写真だと顔型が検出できません。明るく正面から撮影した写真を使ってください。

## ライセンス

[MIT](LICENSE)
