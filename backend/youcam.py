import os
import time
import requests


BASE_URL = "https://yce-api-01.makeupar.com"


class YouCamClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ["YOUCAM_API_KEY"]
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        })

    def _upload_file(self, file_path: str, endpoint: str) -> dict:
        file_name = os.path.basename(file_path)
        file_size = os.path.getsize(file_path)
        ext = file_name.rsplit(".", 1)[-1].lower()
        content_type = f"image/{ext}" if ext != "jpg" else "image/jpeg"

        resp = self.session.post(f"{BASE_URL}{endpoint}", json={
            "files": [{
                "content_type": content_type,
                "file_name": file_name,
                "file_size": file_size,
            }]
        })
        if resp.status_code != 200:
            raise RuntimeError(f"File upload init failed: {resp.status_code} {resp.text}")
        data = resp.json()

        file_info = data["data"]["files"][0]
        upload_url = file_info["requests"][0]["url"]
        upload_headers = file_info["requests"][0].get("headers", {})

        with open(file_path, "rb") as f:
            put_resp = requests.put(upload_url, data=f, headers=upload_headers)
        if put_resp.status_code not in (200, 204, 201):
            raise RuntimeError(f"File upload PUT failed: {put_resp.status_code} {put_resp.text[:200]}")

        return file_info

    def _poll_task(self, endpoint: str, task_id: str, max_wait: int = 120) -> dict:
        deadline = time.time() + max_wait
        while time.time() < deadline:
            resp = self.session.get(f"{BASE_URL}{endpoint}/{task_id}")
            resp.raise_for_status()
            result = resp.json()
            status = result["data"]["task_status"]
            if status == "success":
                return result["data"]
            if status == "error":
                raise RuntimeError(f"Task failed: {result['data'].get('error')}")
            time.sleep(2)
        raise TimeoutError(f"Task {task_id} timed out")

    def analyze_face(self, file_path: str) -> dict:
        file_info = self._upload_file(file_path, "/s2s/v2.0/file/face-attr-analysis")
        file_id = file_info["file_id"]

        task_resp = self.session.post(f"{BASE_URL}/s2s/v2.0/task/face-attr-analysis", json={
            "request_id": int(time.time()) % 1000000,
            "src_file_id": file_id,
            "features": [
                "faceShape", "age", "gender",
                "hairColor", "eyeColor", "lipColor",
                "eyeShape", "eyeSize",
            ],
            "face_angle_strictness_level": "flexible",
        })
        if task_resp.status_code != 200:
            raise RuntimeError(f"Face analysis create failed: {task_resp.status_code} {task_resp.text}")
        task_id = task_resp.json()["data"]["task_id"]

        result = self._poll_task("/s2s/v2.0/task/face-attr-analysis", task_id)
        return result["results"]

    def analyze_skin_tone(self, file_path: str) -> dict:
        file_info = self._upload_file(file_path, "/s2s/v2.0/file/skin-tone-analysis")
        file_id = file_info["file_id"]

        task_resp = self.session.post(f"{BASE_URL}/s2s/v2.0/task/skin-tone-analysis", json={
            "src_file_id": file_id,
            "face_angle_strictness_level": "flexible",
        })
        if task_resp.status_code != 200:
            raise RuntimeError(f"Skin tone create failed: {task_resp.status_code} {task_resp.text}")
        task_id = task_resp.json()["data"]["task_id"]

        result = self._poll_task("/s2s/v2.0/task/skin-tone-analysis", task_id)
        return result["results"]

    def fetch_hair_templates(self) -> list[dict]:
        all_templates = []
        next_token: str | None = None
        while True:
            params: dict = {"page_size": 20}
            if next_token:
                params["starting_token"] = next_token
            resp = self.session.get(
                f"{BASE_URL}/s2s/v2.1/task/template/hair-transfer",
                params=params,
            )
            resp.raise_for_status()
            data = resp.json()
            items = data.get("data", {}).get("templates", [])
            all_templates.extend(items)
            next_token = data.get("data", {}).get("next_token") or None
            if not next_token or not items:
                break
        return all_templates

    def apply_hairstyle(self, file_path: str, template_id: str, keep_color: bool = True) -> str:
        file_info = self._upload_file(file_path, "/s2s/v2.1/file/hair-transfer")
        file_id = file_info["file_id"]

        task_resp = self.session.post(f"{BASE_URL}/s2s/v2.1/task/hair-transfer", json={
            "src_file_id": file_id,
            "template_id": template_id,
        })
        task_resp.raise_for_status()
        task_id = task_resp.json()["data"]["task_id"]

        result = self._poll_task("/s2s/v2.1/task/hair-transfer", task_id)
        return result["results"]["url"]

    def apply_hair_color(self, file_path: str, preset: str) -> str:
        file_info = self._upload_file(file_path, "/s2s/v2.0/file/hair-color")
        file_id = file_info["file_id"]

        task_resp = self.session.post(f"{BASE_URL}/s2s/v2.0/task/hair-color", json={
            "src_file_id": file_id,
            "preset": preset,
        })
        task_resp.raise_for_status()
        task_id = task_resp.json()["data"]["task_id"]

        result = self._poll_task("/s2s/v2.0/task/hair-color", task_id)
        return result["results"]["url"]
