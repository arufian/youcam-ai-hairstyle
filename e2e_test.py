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

IMG = Path(__file__).parent / "sample.jpg"
if not IMG.exists():
    print(f"Missing {IMG}")
    sys.exit(1)


def upload(endpoint: str, path: str) -> str:
    name = os.path.basename(path)
    size = os.path.getsize(path)
    ext = name.rsplit(".", 1)[-1].lower()
    ct = f"image/{ext}" if ext != "jpg" else "image/jpeg"

    r = session.post(f"{BASE_URL}{endpoint}", json={
        "files": [{"content_type": ct, "file_name": name, "file_size": size}]
    })
    if r.status_code != 200:
        raise RuntimeError(f"Upload init failed: {r.text}")
    fid = r.json()["data"]["files"][0]["file_id"]
    url = r.json()["data"]["files"][0]["requests"][0]["url"]
    hdrs = r.json()["data"]["files"][0]["requests"][0].get("headers", {})

    r2 = requests.put(url, data=open(path, "rb").read(), headers=hdrs)
    if r2.status_code not in (200, 201, 204):
        raise RuntimeError(f"Upload PUT failed: {r2.status_code}")
    return fid


def poll(endpoint: str, task_id: str, timeout_sec: int = 180):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        r = session.get(f"{BASE_URL}{endpoint}/{task_id}")
        if r.status_code != 200:
            time.sleep(2)
            continue
        data = r.json()
        status = data["data"]["task_status"]
        print(f"  poll: {status}")
        if status == "success":
            return data["data"]
        if status == "error":
            raise RuntimeError(f"Error: {data['data'].get('error')}")
        time.sleep(2)
    raise TimeoutError(task_id)


# === 1. Face Analysis ===
print("\n=== Face Analysis ===")
fid = upload("/s2s/v2.0/file/face-attr-analysis", str(IMG))
r = session.post(f"{BASE_URL}/s2s/v2.0/task/face-attr-analysis", json={
    "request_id": int(time.time()) % 1000000,
    "src_file_id": fid,
    "features": ["faceShape", "age", "gender", "hairColor", "eyeColor", "lipColor",
                 "eyeShape", "eyeSize", "faceAspectRatio"],
})
task_id = r.json()["data"]["task_id"]
result = poll("/s2s/v2.0/task/face-attr-analysis", task_id)
res = result["results"]
print(f"  face_shape: {res.get('faceshape', 'N/A')}")
print(f"  age: {res.get('agegender', {}).get('age', 'N/A')}")
print(f"  gender: {res.get('agegender', {}).get('gender', 'N/A')}")
print(f"  hair_color: {res.get('color', {}).get('hair_color_name', 'N/A')}")

# === 2. Hair Style Templates ===
print("\n=== Hair Style Templates (v2.1) ===")
r = session.get(f"{BASE_URL}/s2s/v2.1/task/template/hair-transfer", params={"page_size": 5})
templates = r.json().get("data", {}).get("templates", [])
for t in templates[:5]:
    print(f"  [{t.get('category_name','')}] {t.get('title','?')}  (id={t['id']})")

# === 3. Hair Style VTO ===
if templates:
    print("\n=== Hair Style VTO ===")
    fid = upload("/s2s/v2.1/file/hair-transfer", str(IMG))
    r = session.post(f"{BASE_URL}/s2s/v2.1/task/hair-transfer", json={
        "src_file_id": fid,
        "template_id": templates[0]["id"],
    })
    task_id = r.json()["data"]["task_id"]
    result = poll("/s2s/v2.1/task/hair-transfer", task_id)
    print(f"  result_url: {result['results']['url'][:80]}...")

# === 4. Hair Color VTO ===
print("\n=== Hair Color VTO ===")
fid = upload("/s2s/v2.0/file/hair-color", str(IMG))
r = session.post(f"{BASE_URL}/s2s/v2.0/task/hair-color", json={
    "src_file_id": fid,
    "preset": "Ash Gray",
})
task_id = r.json()["data"]["task_id"]
result = poll("/s2s/v2.0/task/hair-color", task_id)
print(f"  result_url: {result['results']['url'][:80]}...")

print("\n=== ALL PASSED ===")
