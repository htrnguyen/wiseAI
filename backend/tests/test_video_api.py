import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app import api, config, db
from app.provider import load_provider_config


def _tiny_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (120, 140, 160)).save(buf, format="PNG")
    return buf.getvalue()


class VideoApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_app_dir = config.APP_DIR
        self.orig_db_path = config.DB_PATH
        self.orig_uploads_dir = config.UPLOADS_DIR
        self.orig_video_jobs_dir = config.VIDEO_JOBS_DIR
        self.orig_default_folder = config.DEFAULT_FOLDER
        self.orig_roots = config.ALLOWED_ROOTS

        root = Path(self.tmp.name)
        config.APP_DIR = root / "app"
        config.DB_PATH = config.APP_DIR / "studio.db"
        config.UPLOADS_DIR = config.APP_DIR / "uploads"
        config.VIDEO_JOBS_DIR = config.APP_DIR / "video_jobs"
        config.DEFAULT_FOLDER = root / "outputs"
        config.DEFAULT_FOLDER.mkdir(parents=True, exist_ok=True)
        config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        config.ALLOWED_ROOTS = (root.resolve(),)
        db.init()
        db.set_setting("defaultFolder", str(config.DEFAULT_FOLDER.resolve()))

        app = FastAPI()
        app.include_router(api.router)
        self.app = app
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for task in list(api._video_job_tasks.values()):
            task.cancel()
        api._video_job_tasks.clear()
        config.APP_DIR = self.orig_app_dir
        config.DB_PATH = self.orig_db_path
        config.UPLOADS_DIR = self.orig_uploads_dir
        config.VIDEO_JOBS_DIR = self.orig_video_jobs_dir
        config.DEFAULT_FOLDER = self.orig_default_folder
        config.ALLOWED_ROOTS = self.orig_roots
        self.tmp.cleanup()

    def _mock_video_done(self, remote_id: str) -> AsyncMock:
        return AsyncMock(
            return_value={
                "remoteJobId": remote_id,
                "status": "succeeded",
                "remoteStatus": "succeeded",
                "progress": 1.0,
                "model": "darlack13/Veo-3.1-Lite-720p-8s",
                "providerBase": "https://api.xah.io/v2",
                "videoUrl": f"https://cdn.example.com/{remote_id}.mp4",
                "thumbUrl": None,
                "error": None,
            }
        )

    def test_legacy_video3d_route_returns_404(self) -> None:
        res = self.client.get("/api/video3d")
        self.assertEqual(res.status_code, 404)

    def test_settings_video_endpoint_and_safe_test(self) -> None:
        res = self.client.put(
            "/api/settings",
            json={
                "provider": {
                    "video": {
                        "providerMode": "custom_openai",
                        "apiBase": "https://api.xah.io/v2",
                        "apiKey": "sk-video-unit-test",
                        "model": "darlack13/Veo-3.1-Lite-720p-8s",
                    }
                }
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["provider"]["endpoints"]["video"]["configured"])
        self.assertNotIn("sk-video-unit-test", res.text)
        self.assertEqual(load_provider_config().video_api_base, "https://api.xah.io/v2")

        mock_list = AsyncMock(
            return_value={
                "total": 4,
                "videoModels": ["darlack13/Veo-3.1-Lite-720p-8s"],
                "imageModels": [],
                "textModels": [],
                "allModels": [],
            }
        )
        mock_submit = AsyncMock()
        with (
            patch.object(api.provider_client, "list_models", new=mock_list),
            patch.object(api.provider_client, "submit_video_generation", new=mock_submit),
        ):
            tres = self.client.post("/api/provider/test", json={"kind": "video"})
        self.assertEqual(tres.status_code, 200)
        self.assertEqual(tres.json()["kind"], "video")
        self.assertEqual(tres.json()["modelsCount"], 4)
        mock_submit.assert_not_awaited()

    def test_generate_poll_cancel_and_delete_video_job(self) -> None:
        async def _fake_download(_url: str, dest: Path, **_kw) -> Path:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"mp4data")
            return dest

        with (
            patch.object(
                api.provider_client,
                "submit_video_generation",
                new=AsyncMock(
                    return_value={
                        "remoteJobId": "rem_1",
                        "status": "queued",
                        "remoteStatus": "queued",
                        "progress": 0.1,
                        "model": "darlack13/Veo-3.1-Lite-720p-8s",
                        "providerBase": "https://api.xah.io/v2",
                        "videoUrl": None,
                        "thumbUrl": None,
                        "error": None,
                    }
                ),
            ),
            patch("app.api._VIDEO_POLL_INTERVAL_SECONDS", 60.0),
        ):
            created = self.client.post(
                "/api/videos/generate",
                json={"prompt": "Golden hour hillside selfie", "duration": 8, "ratio": "9:16"},
            )
        self.assertEqual(created.status_code, 201)
        job = created.json()
        job_id = job["id"]
        self.assertEqual(job["remoteJobId"], "rem_1")
        self.assertEqual(job["status"], "queued")

        listed = self.client.get("/api/videos")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)

        with (
            patch.object(api.provider_client, "query_video_generation", new=self._mock_video_done("rem_1")),
            patch.object(api.provider_client, "download_video_to_path", new=_fake_download),
            patch("app.video_media.extract_thumbnail", return_value=False),
        ):
            polled = self.client.post(f"/api/videos/{job_id}/poll")
        self.assertEqual(polled.status_code, 200)
        done = polled.json()
        self.assertEqual(done["status"], "done")
        self.assertTrue(done["videoUrl"])
        self.assertEqual(len(list(config.DEFAULT_FOLDER.glob("*.mp4"))), 1)

        # Create a second job and cancel it
        with (
            patch.object(
                api.provider_client,
                "submit_video_generation",
                new=AsyncMock(
                    return_value={
                        "remoteJobId": "rem_2",
                        "status": "running",
                        "remoteStatus": "processing",
                        "progress": 0.3,
                        "model": "darlack13/Veo-3.1-Lite-720p-8s",
                        "providerBase": "https://api.xah.io/v2",
                        "videoUrl": None,
                        "thumbUrl": None,
                        "error": None,
                    }
                ),
            ),
            patch("app.api._VIDEO_POLL_INTERVAL_SECONDS", 60.0),
        ):
            j2 = self.client.post("/api/videos/generate", json={"prompt": "Cancel me", "duration": 5, "ratio": "16:9"}).json()

        with patch.object(api.provider_client, "cancel_video_generation", new=AsyncMock(return_value=True)) as mock_cancel:
            cres = self.client.post(f"/api/videos/{j2['id']}/cancel")
        self.assertEqual(cres.status_code, 200)
        self.assertEqual(cres.json()["status"], "canceled")
        mock_cancel.assert_awaited_once()

        dres = self.client.delete(f"/api/videos/{job_id}?delete_video=true")
        self.assertEqual(dres.status_code, 204)
        self.assertEqual(len(list(config.DEFAULT_FOLDER.glob("*.mp4"))), 0)

    def test_video_projects_crud_export_enhance_and_frame_extract(self) -> None:
        # Create, read, patch project
        created = self.client.post("/api/videos/projects", json={"name": "Summer Reel", "ratio": "9:16"})
        self.assertEqual(created.status_code, 201)
        proj = created.json()
        pid = proj["id"]
        self.assertEqual(proj["name"], "Summer Reel")
        self.assertEqual(proj["timeline"], [])

        got = self.client.get(f"/api/videos/projects/{pid}")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(len(self.client.get("/api/videos/projects").json()), 1)

        # Upload a reference PNG
        up = self.client.post("/api/assets/upload", files={"files": ("frame.png", _tiny_png_bytes(), "image/png")})
        self.assertEqual(up.status_code, 200)
        asset_id = up.json()[0]["id"]

        # Enhance prompt via mocked LLM
        mock_enhance = AsyncMock(return_value="Slow dolly-in on a serum bottle in warm morning light.")
        with patch.object(api.provider_client, "enhance", new=mock_enhance):
            eres = self.client.post(
                "/api/videos/enhance-prompt",
                json={
                    "prompt": "serum bottle on stone",
                    "mode": "frames",
                    "cameraMotion": "dolly_in",
                    "ratio": "9:16",
                    "duration": 8,
                    "images": [asset_id],
                },
            )
        self.assertEqual(eres.status_code, 200)
        self.assertIn("dolly-in", eres.json()["prompt"])
        mock_enhance.assert_awaited_once()

        # Generate with mode="frames" + cameraMotion="dolly_in" -> cue sent upstream, raw prompt kept
        async def _fake_download(_url: str, dest: Path, **_kw) -> Path:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"mp4clip")
            return dest

        mock_submit = self._mock_video_done("rem_flow_1")
        with (
            patch.object(api.provider_client, "submit_video_generation", new=mock_submit),
            patch.object(api.provider_client, "download_video_to_path", new=_fake_download),
            patch("app.video_media.extract_thumbnail", return_value=False),
        ):
            gres = self.client.post(
                "/api/videos/generate",
                json={
                    "prompt": "Serum bottle on travertine stone",
                    "mode": "frames",
                    "cameraMotion": "dolly_in",
                    "duration": 8,
                    "ratio": "9:16",
                    "images": [asset_id],
                    "projectId": pid,
                },
            )
        self.assertEqual(gres.status_code, 201)
        job = gres.json()
        jid = job["id"]
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["prompt"], "Serum bottle on travertine stone")
        self.assertEqual(job["mode"], "frames")
        self.assertEqual(job["cameraMotion"], "dolly_in")
        self.assertEqual(job["projectId"], pid)
        assert mock_submit.await_args is not None
        self.assertIn("dolly-in", mock_submit.await_args.kwargs["prompt"])
        self.assertEqual(len(mock_submit.await_args.kwargs["image_paths"]), 1)

        # Toggle favorite
        fres = self.client.patch(f"/api/videos/{jid}", json={"favorite": True})
        self.assertEqual(fres.status_code, 200)
        self.assertTrue(fres.json()["favorite"])

        # Extract last frame (mocked FFmpeg writes a tiny PNG)
        def _fake_extract(_src: Path, dest: Path, *, position: str = "last") -> bool:
            self.assertEqual(position, "last")
            dest.write_bytes(_tiny_png_bytes())
            return True

        with (
            patch("app.video_media.is_ffmpeg_available", return_value=True),
            patch("app.video_media.extract_frame", side_effect=_fake_extract),
        ):
            xres = self.client.post(f"/api/videos/{jid}/extract-frame", json={"position": "last"})
        self.assertEqual(xres.status_code, 200)
        extracted = xres.json()
        self.assertTrue(extracted["id"])
        self.assertTrue(extracted["thumb"])
        self.assertEqual(extracted["width"], 64)
        self.assertEqual(extracted["height"], 64)

        # Add to timeline and export sequence
        pres = self.client.patch(f"/api/videos/projects/{pid}", json={"name": "Summer Reel v2", "timeline": [jid]})
        self.assertEqual(pres.status_code, 200)
        self.assertEqual(pres.json()["timeline"], [jid])

        def _fake_stitch(paths: list[Path], out: Path, *, ratio: str = "16:9", fps: int = 30) -> Path:
            self.assertEqual(len(paths), 1)
            self.assertEqual(ratio, "9:16")
            self.assertEqual(fps, 30)
            out.write_bytes(b"stitched-mp4")
            return out

        with (
            patch("app.video_media.is_ffmpeg_available", return_value=True),
            patch("app.video_media.stitch_clips", side_effect=_fake_stitch),
        ):
            exp = self.client.post(f"/api/videos/projects/{pid}/export")
        self.assertEqual(exp.status_code, 200)
        self.assertTrue(exp.json()["exportUrl"])
        self.assertEqual(len(list(config.DEFAULT_FOLDER.glob("*sequence*.mp4"))), 1)

        # Deleting a clip cleans it from project timelines
        self.assertEqual(self.client.delete(f"/api/videos/{jid}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/videos/projects/{pid}").json()["timeline"], [])

        # Delete project
        self.assertEqual(self.client.delete(f"/api/videos/projects/{pid}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/videos/projects/{pid}").status_code, 404)

    def test_video_reel_starter_and_executor_video_node(self) -> None:
        with TestClient(self.app, base_url="http://127.0.0.1:8989") as client:
            # Starter creates "video" node (never "video3d")
            sres = client.post("/api/workflows", json={"name": "Reel Starter", "starter": "video_reel"})
            self.assertEqual(sres.status_code, 200)
            node_types = [n["type"] for n in sres.json()["graph"]["nodes"]]
            self.assertIn("video", node_types)
            self.assertNotIn("video3d", node_types)

            # Minimal single video node execution via DAG executor
            minimal_graph = {
                "nodes": [
                    {
                        "id": "v1",
                        "type": "video",
                        "position": {"x": 100, "y": 100},
                        "data": {
                            "prompt": "Minimal coffee pour macro shot",
                            "mode": "text",
                            "aspect": "9:16",
                            "duration": 5,
                            "model": "",
                            "inputs": [],
                            "folder": None,
                        },
                    }
                ],
                "edges": [],
            }
            wf_res = client.post("/api/workflows", json={"name": "Video Node Run", "graph": minimal_graph})
            self.assertEqual(wf_res.status_code, 200)
            wf_id = wf_res.json()["id"]

            async def _fake_download(_url: str, dest: Path, **_kw) -> Path:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"wf-mp4")
                return dest

            with (
                patch("app.executor.provider_client.submit_video_generation", new=self._mock_video_done("rem_wf_1")),
                patch("app.executor.provider_client.download_video_to_path", new=_fake_download),
                patch("app.executor.video_media.extract_thumbnail", return_value=False),
            ):
                run_res = client.post(f"/api/workflows/{wf_id}/run")
                self.assertEqual(run_res.status_code, 200)
                run_id = run_res.json()["runId"]
                detail = {}
                for _ in range(80):
                    detail = client.get(f"/api/runs/{run_id}").json()
                    if detail["status"] in ("done", "failed"):
                        break
                    time.sleep(0.05)

        self.assertEqual(detail["status"], "done", msg=detail.get("error"))
        v1 = detail["nodes"]["v1"]
        self.assertEqual(v1["status"], "done")
        payload = json.loads(v1["result"])
        self.assertTrue(payload["jobId"])
        self.assertTrue(payload["videoUrl"])
        self.assertEqual(len(v1["outputs"]), 1)
        self.assertEqual(v1["outputs"][0]["kind"], "video")


if __name__ == "__main__":
    unittest.main()
