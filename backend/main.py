import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from backend.youcam import YouCamClient
from backend.recommendation import recommend_hairstyles, recommend_hair_colors, summarize_face

BASE_DIR = Path(__file__).parent.parent
load_dotenv(BASE_DIR / ".env")

app = FastAPI()

HTML_PATH = BASE_DIR / "frontend" / "index.html"

client: YouCamClient | None = None
cached_templates: list[dict] = []


def get_client() -> YouCamClient:
    global client
    if client is None:
        client = YouCamClient()
    return client


async def ensure_templates():
    global cached_templates
    if not cached_templates:
        cached_templates = get_client().fetch_hair_templates()
    return cached_templates


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(content=HTML_PATH.read_text(encoding="utf-8"))


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    tmp_path = None
    try:
        suffix = Path(file.filename).suffix if file.filename else ".jpg"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        c = get_client()
        skin_result = None
        face_result = None
        errors: list[str] = []

        with ThreadPoolExecutor(max_workers=2) as pool:
            face_future = pool.submit(c.analyze_face, tmp_path)
            skin_future = pool.submit(c.analyze_skin_tone, tmp_path)

            try:
                skin_result = skin_future.result()
            except Exception as e:
                errors.append(str(e))

            try:
                face_result = face_future.result()
            except Exception as e:
                errors.append(str(e))

        if not face_result and not skin_result:
            combined = " ".join(errors)
            if "not_forward_facing" in combined or "angle" in combined:
                msg = "顔の角度が検出できませんでした。横を向かず、正面をまっすぐ向いた写真をお試しください。"
            else:
                msg = "顔を検出できませんでした。正面を向いた明るい写真をお試しください。"
            return JSONResponse({"error": msg}, status_code=422)

        if face_result:
            face_summary = summarize_face(face_result)
        else:
            skin = skin_result.get("color", {}) if skin_result else {}
            angle = (skin_result.get("face_quality", {}) if skin_result else {}).get("faceangle", "")
            angle_jp = {
                "leftward": "顔が左を向いています。",
                "rightward": "顔が右を向いています。",
                "upward": "顔が上を向いています。",
                "downward": "顔が下を向いています。",
            }.get(angle, "")
            face_summary = {
                "face_shape": "検出できず",
                "face_shape_desc": f"{angle_jp}顔型・年齢・性別は正面写真でのみ分析できます（髪色・肌色は分析済み）。",
                "age": "?",
                "gender": "unknown",
                "hair_color": skin.get("hair_color_name", "Unknown"),
                "eye_color": skin.get("eye_color_name", "Unknown"),
                "eye_shape": "?",
                "h_third": [],
                "v_fifth": [],
                "face_ratio": [],
                "face_quality": {},
            }

        templates_list = await ensure_templates()
        source_for_styles = face_result if face_result else {"faceshape": None, "agegender": {"age": 25, "gender": "unknown"}, "color": skin_result.get("color", {}) if skin_result else {}}
        styles = recommend_hairstyles(source_for_styles, templates_list)
        colors = recommend_hair_colors(face_summary["hair_color"], skin_result)

        return JSONResponse({
            "face": face_summary,
            "recommended_styles": [
                {"id": s["id"], "title": s.get("title", "Style"), "thumb": s.get("thumb", ""), "category": s.get("category_name", "")}
                for s in styles
            ],
            "recommended_colors": colors,
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


@app.post("/api/try-hairstyle")
async def try_hairstyle(file: UploadFile = File(...), template_id: str = Form("")):
    tmp_path = None
    try:
        suffix = Path(file.filename).suffix if file.filename else ".jpg"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        result_url = get_client().apply_hairstyle(tmp_path, template_id)
        return JSONResponse({"result_url": result_url})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def resize_for_haircolor(path: str) -> str:
    img = Image.open(path)
    w, h = img.size
    if max(w, h) <= 1900:
        img.close()
        return path
    scale = 1900 / max(w, h)
    img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    out = path + "_r.jpg"
    img.save(out, "JPEG", quality=90)
    img.close()
    return out


@app.post("/api/try-haircolor")
async def try_hair_color(
    preset: str = Form(""),
    image_url: str = Form(""),
    file: UploadFile | None = File(default=None),
):
    tmp_path = None
    try:
        if image_url:
            r = requests.get(image_url, timeout=30)
            r.raise_for_status()
            suffix = ".jpg"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(r.content)
                tmp_path = tmp.name
        elif file and file.filename:
            suffix = Path(file.filename).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(await file.read())
                tmp_path = tmp.name
        else:
            return JSONResponse({"error": "No file or image_url provided"}, status_code=400)

        rpath = resize_for_haircolor(tmp_path)
        result_url = get_client().apply_hair_color(rpath, preset)
        return JSONResponse({"result_url": result_url})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        rp = (tmp_path + "_r.jpg") if tmp_path else None
        if rp and rp != tmp_path and os.path.exists(rp):
            os.unlink(rp)
