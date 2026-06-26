import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

BASE_URL = "https://yce-api-01.makeupar.com"
API_KEY = os.environ.get("YOUCAM_API_KEY", "")
if not API_KEY:
    print("Set YOUCAM_API_KEY in .env")
    sys.exit(1)

session = requests.Session()
session.headers.update({"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"})

IMG = Path(__file__).parent / sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "sample.jpg"
if not IMG.exists():
    print(f"Missing {IMG}")
    sys.exit(1)

name = os.path.basename(IMG)
size = os.path.getsize(IMG)
ext = name.rsplit(".", 1)[-1].lower()
ct = f"image/{ext}" if ext != "jpg" else "image/jpeg"

r = session.post(f"{BASE_URL}/s2s/v2.0/file/face-attr-analysis", json={
    "files": [{"content_type": ct, "file_name": name, "file_size": size}]
})
if r.status_code != 200:
    print(f"Upload init failed: {r.text}")
    sys.exit(1)
fid = r.json()["data"]["files"][0]["file_id"]
url = r.json()["data"]["files"][0]["requests"][0]["url"]
hdrs = r.json()["data"]["files"][0]["requests"][0].get("headers", {})
r2 = requests.put(url, data=open(IMG, "rb").read(), headers=hdrs)
if r2.status_code not in (200, 201, 204):
    print(f"Upload PUT failed: {r2.status_code}")
    sys.exit(1)
print(f"Uploaded. file_id={fid[:30]}...")

def poll(endpoint, task_id):
    deadline = time.time() + 120
    while time.time() < deadline:
        r = session.get(f"{BASE_URL}{endpoint}/{task_id}")
        if r.status_code != 200:
            time.sleep(2)
            continue
        data = r.json()
        status = data["data"]["task_status"]
        if status == "success":
            return data["data"]
        if status == "error":
            return data["data"]
        time.sleep(2)
    return {"task_status": "timeout"}

# Test different body formats
formats = [
    ("features + strictness_flat", {
        "request_id": 1,
        "src_file_id": fid,
        "features": ["faceShape", "age", "gender", "hairColor"],
        "face_angle_strictness_level": "flexible",
    }),
    ("features_only", {
        "request_id": 2,
        "src_file_id": fid,
        "features": ["faceShape", "age", "gender", "hairColor"],
    }),
    ("features + params_nested", {
        "request_id": 3,
        "src_file_id": fid,
        "features": ["faceShape", "age", "gender", "hairColor"],
        "params": {"face_angle_strictness_level": "flexible"},
    }),
    ("dst_actions + strictness", {
        "request_id": 4,
        "src_file_id": fid,
        "dst_actions": ["faceShape", "age", "gender", "hairColor"],
        "face_angle_strictness_level": "flexible",
    }),
    ("payload format with params", {
        "request_id": 5,
        "payload": {
            "file_sets": {"src_ids": [fid]},
            "actions": [{
                "id": 0,
                "params": {"face_angle_strictness_level": "flexible"},
                "dst_actions": ["faceShape", "age", "gender", "hairColor"],
            }],
        },
    }),
]

for label, body in formats:
    r = session.post(f"{BASE_URL}/s2s/v2.0/task/face-attr-analysis", json=body)
    status = r.status_code
    if status == 200:
        task_id = r.json()["data"]["task_id"]
        result = poll("/s2s/v2.0/task/face-attr-analysis", task_id)
        ts = result.get("task_status", "?")
        err = result.get("error", "")
        if ts == "success":
            age = result.get("results", {}).get("agegender", {}).get("age", "?")
            shape = result.get("results", {}).get("faceshape", "N/A")
            hair = result.get("results", {}).get("color", {}).get("hair_color_name", "?")
            print(f"[{label}] SUCCESS age={age} shape={shape} hair={hair}")
        else:
            print(f"[{label}] TASK_ERROR: {ts} err={err}")
    else:
        print(f"[{label}] HTTP_{status}: {r.text[:150]}")
