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

from app import api, config, db, starters, workflow_media


def _png_bytes(size: tuple[int, int] = (640, 480), color: tuple[int, int, int] = (90, 120, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _logo_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (120, 60), (255, 220, 90, 230)).save(buf, format="PNG")
    return buf.getvalue()


class WorkflowMediaTests(unittest.TestCase):
    def test_banner_overlay_themes_and_logo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "base.png"
            logo = root / "logo.png"
            src.write_bytes(_png_bytes((800, 800)))
            logo.write_bytes(_logo_png_bytes())

            for theme in ("dark", "light", "promo", "luxury"):
                data = workflow_media.render_banner_overlay(
                    src,
                    headline="Ưu đãi đặc biệt mùa hè",
                    subtext="Chính hãng · Miễn phí vận chuyển",
                    badge="GIẢM 30%",
                    cta="MUA NGAY",
                    brand="@wiseai.vn",
                    position="bottom",
                    theme=theme,
                    logo_path=logo,
                )
                with Image.open(io.BytesIO(data)) as out:
                    self.assertEqual(out.size, (800, 800))

    def test_resize_variant_cover_and_contain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "wide.png"
            src.write_bytes(_png_bytes((1000, 500)))
            for ratio, expected in [("1:1", (1080, 1080)), ("9:16", (1080, 1920)), ("4:5", (1080, 1350)), ("16:9", (1920, 1080))]:
                cover_bytes, cw, ch = workflow_media.render_resize_variant(src, ratio=ratio, fit="cover")
                self.assertEqual((cw, ch), expected)
                with Image.open(io.BytesIO(cover_bytes)) as img:
                    self.assertEqual(img.size, expected)
            contain_bytes, bw, bh = workflow_media.render_resize_variant(src, ratio="9:16", fit="contain")
            self.assertEqual((bw, bh), (1080, 1920))
            with Image.open(io.BytesIO(contain_bytes)) as img:
                self.assertEqual(img.size, (1080, 1920))


class CommercialWorkflowApiTests(unittest.TestCase):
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
        self.client = TestClient(app)

    def tearDown(self) -> None:
        config.APP_DIR = self.orig_app_dir
        config.DB_PATH = self.orig_db_path
        config.UPLOADS_DIR = self.orig_uploads_dir
        config.VIDEO_JOBS_DIR = self.orig_video_jobs_dir
        config.DEFAULT_FOLDER = self.orig_default_folder
        config.ALLOWED_ROOTS = self.orig_roots
        self.tmp.cleanup()

    def _wait_run(self, run_id: str) -> dict:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            res = self.client.get(f"/api/runs/{run_id}")
            self.assertEqual(res.status_code, 200)
            body = res.json()
            if body["status"] in ("done", "failed", "canceled"):
                return body
            time.sleep(0.05)
        self.fail(f"Run {run_id} did not finish in time")

    def test_all_starters_build_valid_shapes(self) -> None:
        for key in starters.STARTERS:
            name, graph = starters.build(key)
            self.assertTrue(name)
            self.assertIsInstance(graph.get("nodes"), list)
            self.assertIsInstance(graph.get("edges"), list)
            res = self.client.post("/api/workflows", json={"starter": key})
            self.assertEqual(res.status_code, 200, f"starter {key} failed: {res.text}")
            wf_id = res.json()["id"]
            deleted = self.client.delete(f"/api/workflows/{wf_id}")
            self.assertIn(deleted.status_code, (200, 204))

    def test_ecommerce_banner_resize_social_copy_and_partial_rerun(self) -> None:
        with TestClient(self.client.app) as client:
            up = client.post("/api/assets/upload", files={"files": ("product.png", _png_bytes((600, 600)), "image/png")})
            self.assertEqual(up.status_code, 200)
            asset_id = up.json()[0]["id"]

            graph = {
                "nodes": [
                    {"id": "i1", "type": "image", "position": {"x": 0, "y": 0}, "data": {"asset": asset_id}},
                    {
                        "id": "g1",
                        "type": "generate",
                        "position": {"x": 300, "y": 0},
                        "data": {"prompt": "Hero studio shot", "inputs": ["i1"], "aspect": "1:1", "count": 1},
                    },
                    {
                        "id": "b1",
                        "type": "bannerOverlay",
                        "position": {"x": 600, "y": 0},
                        "data": {
                            "headline": "Serum dưỡng ẩm",
                            "subtext": "Da căng mịn sau 7 ngày",
                            "badge": "-20%",
                            "cta": "MUA NGAY",
                            "brand": "@wiseai",
                            "position": "bottom",
                            "theme": "promo",
                            "inputs": ["g1"],
                            "folder": None,
                        },
                    },
                    {
                        "id": "r1",
                        "type": "resizeCrop",
                        "position": {"x": 900, "y": 0},
                        "data": {"ratios": ["1:1", "4:5", "16:9"], "fit": "cover", "inputs": ["b1"], "folder": None},
                    },
                    {
                        "id": "sc1",
                        "type": "socialCopy",
                        "position": {"x": 900, "y": 240},
                        "data": {"platform": "shopee", "tone": "sales", "brief": "Freeship 0đ", "inputs": ["g1"]},
                    },
                ],
                "edges": [
                    {"id": "e1", "source": "i1", "target": "g1"},
                    {"id": "e2", "source": "g1", "target": "b1"},
                    {"id": "e3", "source": "b1", "target": "r1"},
                    {"id": "e4", "source": "g1", "target": "sc1"},
                ],
            }
            wf = client.post("/api/workflows", json={"name": "Ecom Pro", "graph": graph}).json()
            mock_gen = AsyncMock(return_value=[_png_bytes((512, 512), (200, 140, 100))])
            mock_enhance = AsyncMock(
                return_value=json.dumps(
                    {
                        "hooks": ["Da khô căng rát? Thử ngay!"],
                        "caption": "Serum dưỡng ẩm dịu nhẹ mỗi ngày.",
                        "cta": "Đặt ngay hôm nay",
                        "hashtags": ["skincare", "#serum"],
                    }
                )
            )
            with (
                patch("app.executor.provider_client.generate", new=mock_gen),
                patch("app.executor.provider_client.enhance", new=mock_enhance),
            ):
                run_id = client.post(f"/api/workflows/{wf['id']}/run").json()["runId"]
                done = self._wait_run(run_id)

            self.assertEqual(done["status"], "done", done.get("error"))
            self.assertEqual(mock_gen.await_count, 1)
            self.assertEqual(mock_enhance.await_count, 1)
            self.assertEqual(len(done["nodes"]["b1"]["outputs"]), 1)
            self.assertEqual(len(done["nodes"]["r1"]["outputs"]), 3)
            copy_payload = json.loads(done["nodes"]["sc1"]["result"])
            self.assertEqual(copy_payload["hashtags"], ["#skincare", "#serum"])

            # Re-run from b1 -> g1 and sc1 MUST be reused (0 extra generate/enhance calls!)
            mock_gen.reset_mock()
            mock_enhance.reset_mock()
            with (
                patch("app.executor.provider_client.generate", new=mock_gen),
                patch("app.executor.provider_client.enhance", new=mock_enhance),
            ):
                run2 = client.post(
                    f"/api/workflows/{wf['id']}/run",
                    json={"fromNodeId": "b1", "reuseFromRunId": run_id},
                ).json()["runId"]
                done2 = self._wait_run(run2)

            self.assertEqual(done2["status"], "done", done2.get("error"))
            mock_gen.assert_not_awaited()
            mock_enhance.assert_not_awaited()
            self.assertEqual(len(done2["nodes"]["r1"]["outputs"]), 3)

    def test_video_extract_frame_and_stitch_pipeline(self) -> None:
        async def _fake_download(_url: str, dest: Path, **_kw) -> Path:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"mp4-fake")
            return dest

        def _fake_extract(_src: Path, dest: Path, *, position: str = "last") -> bool:
            self.assertEqual(position, "last")
            dest.write_bytes(_png_bytes((360, 640)))
            return True

        def _fake_stitch(paths: list[Path], out: Path, *, ratio: str = "9:16", fps: int = 30) -> Path:
            self.assertEqual(len(paths), 2)
            self.assertEqual(ratio, "9:16")
            self.assertEqual(fps, 30)
            out.write_bytes(b"stitched-16s")
            return out

        mock_submit = AsyncMock(
            side_effect=[
                {
                    "remoteJobId": "vjob_1",
                    "status": "succeeded",
                    "remoteStatus": "succeeded",
                    "progress": 1.0,
                    "model": "darlack13/Veo-3.1-Lite-720p-8s",
                    "providerBase": "https://api.xah.io/v2",
                    "videoUrl": "https://cdn.example.com/1.mp4",
                    "error": None,
                },
                {
                    "remoteJobId": "vjob_2",
                    "status": "succeeded",
                    "remoteStatus": "succeeded",
                    "progress": 1.0,
                    "model": "darlack13/Veo-3.1-Lite-720p-8s",
                    "providerBase": "https://api.xah.io/v2",
                    "videoUrl": "https://cdn.example.com/2.mp4",
                    "error": None,
                },
            ]
        )
        graph = {
            "nodes": [
                {
                    "id": "v1",
                    "type": "video",
                    "position": {"x": 0, "y": 0},
                    "data": {"prompt": "Scene 1", "mode": "text", "aspect": "9:16", "duration": 8, "inputs": [], "folder": None},
                },
                {
                    "id": "ef1",
                    "type": "extractFrame",
                    "position": {"x": 300, "y": 0},
                    "data": {"position": "last", "inputs": ["v1"], "folder": None},
                },
                {
                    "id": "v2",
                    "type": "video",
                    "position": {"x": 600, "y": 0},
                    "data": {"prompt": "Scene 2", "mode": "frames", "aspect": "9:16", "duration": 8, "inputs": ["ef1"], "folder": None},
                },
                {
                    "id": "sv1",
                    "type": "stitchVideo",
                    "position": {"x": 900, "y": 0},
                    "data": {"ratio": "9:16", "fps": 30, "inputs": ["v1", "v2"], "folder": None},
                },
            ],
            "edges": [
                {"id": "e1", "source": "v1", "target": "ef1"},
                {"id": "e2", "source": "ef1", "target": "v2"},
                {"id": "e3", "source": "v1", "target": "sv1"},
                {"id": "e4", "source": "v2", "target": "sv1"},
            ],
        }
        with TestClient(self.client.app) as client:
            wf = client.post("/api/workflows", json={"name": "Story 16s", "graph": graph}).json()
            with (
                patch("app.executor.provider_client.submit_video_generation", new=mock_submit),
                patch("app.executor.provider_client.download_video_to_path", new=_fake_download),
                patch("app.video_media.is_ffmpeg_available", return_value=True),
                patch("app.video_media.extract_thumbnail", return_value=False),
                patch("app.video_media.extract_frame", side_effect=_fake_extract),
                patch("app.video_media.stitch_clips", side_effect=_fake_stitch),
            ):
                run_id = client.post(f"/api/workflows/{wf['id']}/run").json()["runId"]
                done = self._wait_run(run_id)

        self.assertEqual(done["status"], "done", done.get("error"))
        self.assertEqual(mock_submit.await_count, 2)
        self.assertEqual(len(done["nodes"]["ef1"]["outputs"]), 1)
        self.assertEqual(len(done["nodes"]["sv1"]["outputs"]), 1)
        stitched = json.loads(done["nodes"]["sv1"]["result"])
        self.assertEqual(stitched["clipCount"], 2)


if __name__ == "__main__":
    unittest.main()
