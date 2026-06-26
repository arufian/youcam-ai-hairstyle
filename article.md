---
title: "YouCam APIだけで作るAIヘアスタイルアドバイザー 〜顔分析→推薦→試着まで完全自動化〜"
emoji: 💇
type: tech
topics:
  - youcam
  - api
  - python
  - fastapi
  - webapi
published: false
---

:::message
この記事は [Zenn Fes Spring 2026 - YouCam APIコンテスト](https://zenn.dev/contests/zennfes-spring-2026-perfect) への参加記事です。
:::

## はじめに

新しい髪型にしたい。でも、自分に似合うか分からない。

美容院で「おまかせ」するのも不安ですし、かといって毎回同じ髪型ではつまらない。理想は「自分の顔型に合うスタイルをAIが提案してくれて、試着まで自動でやってくれる」ことです。

YouCam API には顔分析・ヘアスタイル試着・ヘアカラー試着の3つのAPIがあります。これらを組み合わせれば、LLMに頼らずとも**完全ルールベースで動くヘアスタイルアドバイザー**が作れます。

この記事では、顔写真をアップロードするだけで「顔型を分析 → 似合うスタイルを推薦 → 試着画像を生成」までを自動で行うWebアプリの作り方を紹介します。YouCam API の使い方はもちろん、LLMに頼らないルールベース推薦の設計や、実際に触って初めて分かったハマりどころまで、コードと一緒に共有していきます。

こんな人に読んでほしいです。

- YouCam API を触ってみたいけど、何から始めればいいか分からない人
- 顔分析やバーチャル試着を使ったアプリを作りたい人
- LLMを使わず、決定論的に動く推薦ロジックの作り方に興味がある人

## 作ったもの

![Webアプリのデモ](/images/youcam/demo.gif)

写真をアップロードすると、次の3ステップが自動で実行されます。

1. **顔分析**: YouCam Face Attributes API が顔型・年齢・目の形・髪色などを解析
2. **スタイル推薦**: 解析結果からルールエンジンが似合うヘアスタイルとヘアカラーを選定
3. **試着生成**: Hair Style VTO API / Hair Color VTO API が選択スタイルを試着画像として出力

技術的に面白いのは、推薦エンジン部分です。LLMで「おすすめの髪型は？」と生成するのではなく、**顔型とヘアスタイルテンプレートをキーワードマッチングで紐づける**ことで、決定論的に動作する仕組みにしています。

## なぜLLMを使わないのか

LLMは便利ですが、今回のユースケースではいくつかの課題があります。

- **応答時間**: 顔分析後にLLMへ問い合わせると、さらに数秒のレイテンシが乗る
- **再現性**: 同じ顔写真でも推薦結果が揺れる可能性がある
- **コスト**: YouCam APIのユニット消費に加えてLLMのAPIコストも発生する
- **依存性**: シンプルな3ステップのパイプラインにLLMを入れるのはオーバーキル

そこで、顔分析の結果（顔型・髪色）をそのままルールベースで処理する設計にしました。

## システム構成

```mermaid
flowchart TD
    B[ブラウザ] -->|写真アップロード| S[FastAPI サーバー]

    S --> F[顔分析API<br/>Face Attributes]
    S --> T[テンプレートAPI<br/>Hair Style]
    S --> V[試着API<br/>Hair Style / Hair Color]

    F --> FR[顔型・髪色]
    T --> TR[テンプレート一覧]
    V --> VR[試着画像URL]

    FR --> E[推薦エンジン<br/>ルールベース]
    TR --> E
    E --> R[推薦結果]
    R -->|JSONで返却| B
    VR -->|試着結果| B
```

使用するAPIは次の3つです。

| API | バージョン | 役割 |
|---|---|---|
| AI Face Attributes & Ratio Analyzer | v2.0 | 顔型・年齢・髪色・目の形などを解析 |
| AI Hair Style Virtual Try-On | v2.1 | テンプレート一覧の取得・ヘアスタイル試着 |
| AI Hair Color Virtual Try-On | v1.0 | ヘアカラー試着（プリセット使用） |

## YouCam API の基礎知識

実装に入る前に、YouCam API全般に共通する非同期タスクの流れを説明します。このワークフローは全APIで共通です。

### ファイルアップロードの流れ

```bash
# 1. File API でアップロード先URLと file_id を取得
POST /s2s/v2.1/file/hair-transfer
→ { file_id: "abc123", requests: [{ url: "https://s3...", headers: {...} }] }

# 2. 取得したURLに実際の画像バイナリを PUT
PUT https://s3...  (Content-Type: image/jpeg, data: バイナリ)

# 3. file_id を使って AI タスクを作成
POST /s2s/v2.1/task/hair-transfer { src_file_id: "abc123", template_id: "..." }
→ { task_id: "xyz789" }
```

重要なポイント：**File API の呼び出しだけではファイルはアップロードされません**。レスポンスに含まれる署名付きURLに対して、実際の画像バイナリを PUT する必要があります。ここを忘れると `500 unknown_internal_error` になります。

### ポーリングによる結果取得

AIタスクは非同期です。`task_id` を取得したら、ステータスが `success` または `error` になるまで定期的にポーリングします。

```python
def _poll_task(self, endpoint: str, task_id: str, max_wait: int = 120) -> dict:
    deadline = time.time() + max_wait
    while time.time() < deadline:
        resp = self.session.get(f"{BASE_URL}{endpoint}/{task_id}")
        result = resp.json()
        status = result["data"]["task_status"]
        if status == "success":
            return result["data"]
        if status == "error":
            raise RuntimeError(f"Task failed: {result['data'].get('error')}")
        time.sleep(2)
    raise TimeoutError(f"Task {task_id} timed out")
```

処理時間はAPIの種類や画像サイズによって変動しますが、通常5〜15秒程度です。

## 実装の詳細

### 1. 顔分析APIの呼び出し

Face Attributes API は、顔写真から50種類以上の属性を解析します。

```python
def analyze_face(self, file_path: str) -> dict:
    file_info = self._upload_file(file_path, "/s2s/v2.0/file/face-attr-analysis")
    file_id = file_info["file_id"]

    task_resp = self.session.post(f"{BASE_URL}/s2s/v2.0/task/face-attr-analysis", json={
        "request_id": int(time.time() * 1000),
        "payload": {
            "file_sets": {"src_ids": [file_id]},
            "actions": [{
                "id": 0,
                "params": {},
                "dst_actions": [
                    "faceShape", "age", "gender",
                    "hairColor", "eyeColor", "lipColor",
                    "eyeShape", "eyeSize", "eyeAngle",
                    "eyebrowShape", "eyebrowThickness",
                    "lipShape", "noseWidth", "noseLength",
                    "faceAspectRatio", "horizontalThird", "verticalFifth",
                ],
            }],
        },
    })
    task_id = task_resp.json()["data"]["task_id"]
    result = self._poll_task("/s2s/v2.0/task/face-attr-analysis", task_id)
    return result["results"]
```

`dst_actions` に分析したい項目を列挙します。今回は推薦に必要な「顔型（faceShape）」「髪色（hairColor）」「年齢・性別（age/gender）」を必須とし、UI表示用に目の形や顔の比率も取得しています。

顔分析の結果からは、次のようなデータが得られます。

```json
{
  "faceshape": "Oval",
  "agegender": { "age": 28, "gender": "female" },
  "color": { "hair_color_name": "Black", "eye_color_name": "Brown" },
  "eyelid": { "left_shape": "Almond" }
}
```

### 2. ヘアスタイルテンプレートの取得

Hair Style VTO (v2.1) では、事前定義されたテンプレートを使って試着を行います。利用可能なテンプレート一覧は専用APIで取得します。

```python
def fetch_hair_templates(self) -> list[dict]:
    all_templates = []
    next_token = None
    while True:
        params = {"page_size": 20}
        if next_token:
            params["starting_token"] = next_token
        resp = self.session.get(
            f"{BASE_URL}/s2s/v2.1/task/template/hair-transfer",
            params=params,
        )
        data = resp.json()
        items = data.get("data", {}).get("templates", [])
        all_templates.extend(items)
        next_token = data.get("data", {}).get("next_token") or None
        if not next_token or not items:
            break
    return all_templates
```

各テンプレートには `id`、`title`（スタイル名）、`thumb`（サムネイル画像URL）、`category_name`（カテゴリ名）が含まれます。ページネーションは `next_token` ベースで、全ページを取得しています。

### 3. 推薦ロジック — ここが肝

推薦エンジンの中核は、顔型とテンプレート名の**キーワードマッチング**です。

```python
FACE_SHAPE_RULES = {
    "Oval": {
        "description": "最もバランスの取れた万能な顔型です。",
        "keywords": ["long", "bob", "pixie", "wavy", "curly", "layered"],
        "avoid": [],
    },
    "Round": {
        "description": "縦のラインを強調して顔を長く見せるスタイルがおすすめです。",
        "keywords": ["long", "layered", "side", "volume", "wavy"],
        "avoid": ["chin", "blunt", "round"],
    },
    "Square": {
        "description": "あごのラインを和らげる柔らかいスタイルがおすすめです。",
        "keywords": ["wavy", "long", "layered", "side", "curly", "soft"],
        "avoid": ["blunt", "straight", "sharp"],
    },
    # Heart, Oblong, Diamond, Triangle, InvTriangle ...
}
```

顔型ごとに「おすすめキーワード」と「避けるべきキーワード」を定義し、テンプレート名に含まれるキーワードでスコアリングします。

```python
def recommend_hairstyles(face_attrs, templates) -> list[dict]:
    face_shape = face_attrs.get("faceshape", "Oval")
    rule = FACE_SHAPE_RULES.get(face_shape, FACE_SHAPE_RULES["Oval"])

    scored = []
    for t in templates:
        name = (t.get("title") or "").lower()
        category = (t.get("category_name") or "").lower()
        combined = f"{name} {category}"
        score = 0
        for kw in rule["keywords"]:
            if kw in combined:
                score += 2
        for akw in rule["avoid"]:
            if akw in combined:
                score -= 3
        if score > 0:
            scored.append({**t, "score": score})

    scored.sort(key=lambda x: -x["score"])
    return scored[:3]
```

スコアリングの設計意図：
- **キーワード一致で +2**: 推奨キーワードがテンプレート名に含まれていれば加点
- **回避キーワードで -3**: 避けるべきキーワードはより強く減点（避けるほうが重要）
- **スコア > 0 のみ採用**: 無関係なテンプレートは除外
- **上位3件を推薦**: 選択肢を絞りすぎず広げすぎない

ヘアカラーも同様に、現在の髪色からおすすめのプリセットカラーを選びます。YouCam APIのフルカラーモードで利用可能なプリセット（Jet Black / Chocolate Brown / Burgundy など10種類）から選択します。

```python
HAIR_COLOR_SUGGESTIONS = {
    "Black": [
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "バーガンディ",      "preset": "Burgundy"},
        {"label": "プラチナブロンド",  "preset": "Platinum Blonde"},
    ],
    "Brown": [
        {"label": "ジェットブラック", "preset": "Jet Black"},
        {"label": "バーガンディ",     "preset": "Burgundy"},
        {"label": "アッシュグレー",   "preset": "Ash Gray"},
    ],
    # Blonde, Red, Auburn, Grey/White ...
}
```

### 4. 試着APIの呼び出し

推薦されたテンプレートIDまたはカラープリセットを使って、実際の試着画像を生成します。

```python
def apply_hairstyle(self, file_path: str, template_id: str) -> str:
    file_info = self._upload_file(file_path, "/s2s/v2.1/file/hair-transfer")
    file_id = file_info["file_id"]

    task_resp = self.session.post(f"{BASE_URL}/s2s/v2.1/task/hair-transfer", json={
        "src_file_id": file_id,
        "template_id": template_id,
    })
    task_id = task_resp.json()["data"]["task_id"]
    result = self._poll_task("/s2s/v2.1/task/hair-transfer", task_id)
    return result["results"]["url"]
```

Hair Color VTO も同様の構造で、`template_id` の代わりに `preset` パラメータを指定します。

```python
def apply_hair_color(self, file_path: str, preset: str) -> str:
    file_info = self._upload_file(file_path, "/s2s/v2.0/file/hair-color")
    file_id = file_info["file_id"]

    task_resp = self.session.post(f"{BASE_URL}/s2s/v2.0/task/hair-color", json={
        "src_file_id": file_id,
        "preset": preset,
    })
    task_id = task_resp.json()["data"]["task_id"]
    result = self._poll_task("/s2s/v2.0/task/hair-color", task_id)
    return result["results"]["url"]
```

### 5. FastAPI バックエンド

サーバー側は FastAPI で実装しました。エンドポイントは3つだけのシンプルな構成です。

```python
@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    # 顔分析 → テンプレート取得 → 推薦 → 結果返却

@app.post("/api/try-hairstyle")
async def try_hairstyle(file: UploadFile = File(...), template_id: str = Form("")):
    # 選択されたテンプレートでヘアスタイル試着

@app.post("/api/try-haircolor")
async def try_hair_color(file: UploadFile = File(...), preset: str = Form("")):
    # 選択されたプリセットでヘアカラー試着
```

フロントエンドは単一のHTMLファイルで、ファイルのドラッグ＆ドロップ、顔分析結果の表示、スタイル・カラーの選択、試着結果の表示までを行います。

## ハマりどころ

YouCam API を初めて触る中でつまずいたポイントを共有します。

### 1. ファイルアップロードの2段階構造

File API で `file_id` が返ってきても、まだファイルはアップロードされていません。`requests.url` に実際のバイナリを PUT するのを忘れると、タスク作成時に `500 unknown_internal_error` になります。最初はこのエラーの原因が分からず戸惑いました。

```python
# File API のレスポンスからアップロードURLを取得
upload_url = file_info["requests"][0]["url"]

# このPUTを忘れると500エラー
with open(file_path, "rb") as f:
    self.session.put(upload_url, data=f, headers=upload_headers)
```

### 2. APIのバージョン違いによるエンドポイントの変化

Hair Style VTO は v1.0 / v2.0 / v2.1 と3世代あります。
- v1.0: `/s2s/v2.0/file/hair-style` + `/s2s/v2.0/task/hair-style`
- v2.0: `/s2s/v2.0/file/hair-transfer` + `/s2s/v2.0/task/hair-transfer`
- v2.1: `/s2s/v2.1/file/hair-transfer` + `/s2s/v2.1/task/hair-transfer`

v2.1が最新でテンプレート機能が充実しているため、今回は v2.1 を使用しました。ドキュメントを読む際は、自分の使っているバージョンのセクションを確認する必要があります。

### 3. ヘアカラーのプリセット名は完全一致

プリセット名（`"Chocolate Brown"` など）は大文字小文字・スペースまで完全一致が必要です。`"chocolate brown"` や `"chocolate_brown"` だと `InvalidParameters` エラーになります。

利用可能なフルカラーモードのプリセット：
- `Jet Black`, `Chocolate Brown`, `Honey Blonde`, `Platinum Blonde`, `Ash Gray`
- `Rose Gold`, `Burgundy`, `Copper Red`, `Lavender`, `Teal Blue`

### 4. 顔分析APIの `hair_color_name` とヘアカラーAPIのプリセットは別物

顔分析APIが返す `hair_color_name` は "Black", "Brown", "Blonde" などカテゴリ名です。一方、ヘアカラーAPIの `preset` は "Jet Black", "Chocolate Brown" などの具体的な色名です。この2つをそのまま突合できないため、今回の実装では辞書によるマッピングを行いました。

### 5. 顔分析は「正面写真」がほぼ必須

これが一番ハマったポイントです。顔分析API（Face Attributes）は、**顔型・年齢・性別の分析に正面を向いた顔を要求します**。少しでも横・上・下を向いていると、`face_angle_strictness_level` を一番ゆるい `"flexible"` にしても次のどちらかになります。

- タスクが `error_face_not_forward_facing` で失敗する
- タスクは成功するけど `faceshape` が `null` で返ってくる

しかも同じ写真でもリクエストごとに結果が揺れます。顔がわずかに傾いた写真を何回か投げると、成功したり失敗したりするんです。リトライしても角度自体は変わらないので、根本的な解決にはならないです。

おもしろいのは、肌色・髪色の分析（Skin Tone API）は角度にわりと寛容なことです。顔型はダメでも髪色だけは返ってくる、みたいなことが起きます。なので実装では「顔型が取れなかったら、取れた情報（髪色・肌色）だけで推薦する」フォールバックを入れてます。

```python
if face_result:
    face_summary = summarize_face(face_result)
else:
    # 顔型は取れなかったが、肌色・髪色だけで続行
    skin = skin_result.get("color", {}) if skin_result else {}
    angle = (skin_result.get("face_quality", {}) if skin_result else {}).get("faceangle", "")
    # angle（leftward/rightward など）をユーザーに伝えて再撮影を促す
```

結論として、**このアプリは正面・明るい・顔がはっきり写った写真で使うのが前提**です。証明写真みたいな真正面ショットが一番安定します。横顔や見切れた写真は顔型分析が通らないので、UI側でも「正面写真を使ってください」と明示するのが親切だと思います。

## 動かし方

ソースコード一式は GitHub で公開しています。

https://github.com/arufian/youcam-ai-hairstyle

```bash
# 1. リポジトリをクローン
git clone https://github.com/arufian/youcam-ai-hairstyle.git
cd youcam-ai-hairstyle

# 2. 依存パッケージをインストール
pip install -r backend/requirements.txt

# 3. APIキーを設定（.env.example をコピーして編集）
cp .env.example .env
# .env を開いて YOUCAM_API_KEY を設定

# 4. サーバー起動
python -m uvicorn backend.main:app --reload
```

ブラウザで `http://localhost:8000` を開くと、アップロード画面が表示されます。

なお、リポジトリには顔写真を含めていません（他人の顔写真をコミットしないため `.gitignore` 済みです）。テストするときは、自分で用意した正面顔写真をリポジトリ直下に `sample.jpg` として置いてください。

YouCam API の無料ユニット（1,000ユニット）は [こちら](https://yce.perfectcorp.com/ja?affiliate=zennfes_spring_2026) から取得できます。

## まとめ

- YouCam API 3種（顔分析・ヘアスタイル試着・ヘアカラー試着）を組み合わせて、**LLMなし**で完全自動のヘアスタイルアドバイザーを構築しました
- 推薦エンジンは**ルールベースのキーワードマッチング**で実装。顔型→似合うスタイルのマッピングをコード化することで、決定論的かつ高速な推薦を実現しました
- YouCam API の非同期タスクフロー（File API → タスク作成 → ポーリング）は全API共通のパターンです。一度理解すれば、他のAPIにも応用できます
- ヘアカラーのプリセット名は完全一致が必要、APIバージョンでエンドポイントが異なる、など細かな注意点がありました

YouCam API は美容・ファッション分野のAI機能を豊富に提供しており、APIさえ押さえれば驚くほど少ないコードでリッチな機能を実装できます。みなさんもぜひ、自分だけの組み合わせを試してみてください。
