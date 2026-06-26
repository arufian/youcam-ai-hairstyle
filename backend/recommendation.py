import hashlib
import json

FACE_SHAPE_RULES: dict[str, dict] = {
    "Oval": {
        "description": "最もバランスの取れた万能な顔型です。ほとんどの髪型が似合います。",
        "keywords": ["long", "bob", "pixie", "wavy", "curly", "layered", "straight"],
        "avoid": [],
    },
    "Round": {
        "description": "縦のラインを強調して顔を長く見せるスタイルがおすすめです。",
        "keywords": ["long", "layered", "side", "asymmetrical", "volume", "wavy"],
        "avoid": ["chin", "blunt", "round"],
    },
    "Square": {
        "description": "あごのラインを和らげる柔らかいスタイルがおすすめです。",
        "keywords": ["wavy", "long", "layered", "side", "curly", "soft"],
        "avoid": ["blunt", "straight", "sharp"],
    },
    "Heart": {
        "description": "幅広のおでこをカバーし、あご周りにボリュームを出すスタイルがおすすめです。",
        "keywords": ["side", "bangs", "bob", "wavy", "chin", "curtain"],
        "avoid": ["volume"],
    },
    "Oblong": {
        "description": "横幅を強調して縦の長さを抑えるスタイルがおすすめです。",
        "keywords": ["bangs", "curtain", "bob", "volume", "wavy", "mid", "shoulder"],
        "avoid": ["long", "straight", "center"],
    },
    "Diamond": {
        "description": "頬骨を和らげ、おでことあご周りにボリュームを出すスタイルがおすすめです。",
        "keywords": ["shoulder", "side", "bangs", "wavy", "layered", "bob"],
        "avoid": ["center", "sleek"],
    },
    "Triangle": {
        "description": "トップにボリュームを持たせてバランスを取るスタイルがおすすめです。",
        "keywords": ["volume", "layered", "side", "bangs", "wavy", "bob"],
        "avoid": ["chin", "blunt"],
    },
    "InvTriangle": {
        "description": "あご周りにボリュームを出すスタイルがおすすめです。",
        "keywords": ["bob", "wavy", "layered", "curly", "side"],
        "avoid": ["volume", "high"],
    },
}

HAIR_COLOR_SUGGESTIONS: dict[str, list[dict]] = {
    "Blonde": [
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "カッパーレッド", "preset": "Copper Red"},
        {"label": "ハニーブロンド", "preset": "Honey Blonde"},
    ],
    "Brown": [
        {"label": "ジェットブラック", "preset": "Jet Black"},
        {"label": "バーガンディ", "preset": "Burgundy"},
        {"label": "アッシュグレー", "preset": "Ash Gray"},
    ],
    "Black": [
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "バーガンディ", "preset": "Burgundy"},
        {"label": "プラチナブロンド", "preset": "Platinum Blonde"},
    ],
    "Red": [
        {"label": "ジェットブラック", "preset": "Jet Black"},
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "カッパーレッド", "preset": "Copper Red"},
    ],
    "Auburn": [
        {"label": "バーガンディ", "preset": "Burgundy"},
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "ローズゴールド", "preset": "Rose Gold"},
    ],
    "Grey/White": [
        {"label": "プラチナブロンド", "preset": "Platinum Blonde"},
        {"label": "アッシュグレー", "preset": "Ash Gray"},
        {"label": "ハニーブロンド", "preset": "Honey Blonde"},
    ],
}


def recommend_hairstyles(
    face_attrs: dict,
    templates: list[dict],
) -> list[dict]:
    face_shape = face_attrs.get("faceshape") or None
    gender = (face_attrs.get("agegender") or {}).get("gender", "unknown")
    age = (face_attrs.get("agegender") or {}).get("age", 25)
    hair_color = (face_attrs.get("color") or {}).get("hair_color_name", "Unknown")

    if face_shape and face_shape in FACE_SHAPE_RULES:
        rule = FACE_SHAPE_RULES[face_shape]
    else:
        shapes = list(FACE_SHAPE_RULES.keys())
        idx = (age % len(shapes) + len(hair_color) * 7) % len(shapes)
        rule = FACE_SHAPE_RULES[shapes[idx]]

    scored: list[dict] = []
    for t in templates:
        name = (t.get("title") or "").lower()
        category = (t.get("category_name") or "").lower()
        combined = f"{name} {category}"

        score = 0
        # Check "female" first: "male" is a substring of "female",
        # so a plain `"male" in category` test would mis-tag female templates.
        cat_is_female = "female" in category
        cat_is_male = "male" in category and not cat_is_female
        if gender == "male":
            if cat_is_male:
                score += 5
            elif cat_is_female:
                score -= 10
        elif gender == "female":
            if cat_is_female:
                score += 5
            elif cat_is_male:
                score -= 10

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


def recommend_hair_colors(current_hair_color: str, skin_tone: dict | None = None) -> list[dict]:
    base = HAIR_COLOR_SUGGESTIONS.get(current_hair_color, [
        {"label": "チョコレートブラウン", "preset": "Chocolate Brown"},
        {"label": "アッシュグレー", "preset": "Ash Gray"},
        {"label": "ハニーブロンド", "preset": "Honey Blonde"},
    ])

    if skin_tone:
        skin_hex = (skin_tone.get("color") or {}).get("skin_color", "")
        if skin_hex:
            r = int(skin_hex[1:3], 16)
            b = int(skin_hex[5:7], 16)
            if r > b + 15:
                extra = {"label": "ローズゴールド", "preset": "Rose Gold"}
            elif b > r + 15:
                extra = {"label": "プラチナブロンド", "preset": "Platinum Blonde"}
            else:
                extra = {"label": "カッパーレッド", "preset": "Copper Red"}
            return [extra] + base[:2]

    return base


def summarize_face(face_attrs: dict) -> dict:
    raw_shape = face_attrs.get("faceshape")
    if raw_shape and raw_shape in FACE_SHAPE_RULES:
        face_shape = raw_shape
        face_desc = FACE_SHAPE_RULES[raw_shape]["description"]
    else:
        face_shape = "検出できず"
        face_desc = "顔型が検出できませんでした。正面を向いた明るい写真をお試しください。"

    return {
        "face_shape": face_shape,
        "face_shape_desc": face_desc,
        "face_quality": face_attrs.get("face_quality", {}),
        "age": (face_attrs.get("agegender") or {}).get("age", "?"),
        "gender": (face_attrs.get("agegender") or {}).get("gender", "unknown"),
        "hair_color": (face_attrs.get("color") or {}).get("hair_color_name", "Unknown"),
        "eye_color": (face_attrs.get("color") or {}).get("eye_color_name", "Unknown"),
        "eye_shape": (face_attrs.get("eyelid") or {}).get("left_shape", "?"),
        "h_third": (face_attrs.get("facialratio") or {}).get("horizontal_third", []),
        "v_fifth": (face_attrs.get("facialratio") or {}).get("vertical_fifth", []),
        "face_ratio": (face_attrs.get("facialratio") or {}).get("face_aspect_ratio", []),
    }
