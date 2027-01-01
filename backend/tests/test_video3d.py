"""Tests for the pure-code 3D Studio Motion video engine, SFX mixer, API routes, and workflow node."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app import config, db, executor, korva_worker, main, starters, tts, video3d


class Video3DEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._orig = (config.APP_DIR, config.DB_PATH, config.VIDEO3D_DIR, config.DEFAULT_FOLDER)
        config.APP_DIR = root / "app"
        config.DB_PATH = config.APP_DIR / "studio.db"
        config.VIDEO3D_DIR = config.APP_DIR / "video3d"
        config.DEFAULT_FOLDER = root / "outputs"
        config.DEFAULT_FOLDER.mkdir(parents=True, exist_ok=True)
        db.init()

    def tearDown(self) -> None:
        config.APP_DIR, config.DB_PATH, config.VIDEO3D_DIR, config.DEFAULT_FOLDER = self._orig
        self.tmp.cleanup()

    def _make_png(self, name: str = "sample.png", size: tuple[int, int] = (200, 100)) -> Path:
        path = Path(self.tmp.name) / name
        Image.new("RGB", size, (30, 120, 220)).save(path, "PNG")
        return path

    def test_generate_script_normalizes_scenes(self) -> None:
        mock_reply = json.dumps(
            {
                "scenes": [
                    {"title": "Intro", "start": 0, "end": 3, "camera": "Board", "visual": "Hook", "caption": "×37"},
                    {"title": "Example", "start": 3, "end": 6, "camera": "Board", "visual": "Card", "caption": "Habit"},
                    {"title": "Proof", "start": 6, "end": 12, "camera": "Board", "visual": "Steps", "caption": "Done"},
                ]
            }
        )
        with patch.object(video3d.provider_client, "enhance", new=AsyncMock(return_value=mock_reply)):
            scenes = asyncio.run(
                video3d.generate_script(idea="1% rule", style="stickman_light", aspect="9:16", duration=8.0, image_paths=[])
            )
        self.assertEqual(len(scenes), 3)
        self.assertEqual(scenes[0]["start"], 0.0)
        self.assertEqual(scenes[-1]["end"], 8.0)

    def test_normalize_style_maps_legacy_and_hybrid(self) -> None:
        self.assertEqual(video3d.DEFAULT_STYLE, "editorial")
        self.assertEqual(video3d.normalize_style("photo_motion"), "photo_motion")
        self.assertEqual(video3d.normalize_style("stickman_light"), "editorial")
        self.assertEqual(video3d.normalize_style("unknown"), "editorial")
        self.assertEqual(video3d.normalize_style(None), "editorial")
        self.assertEqual(video3d.normalize_style("hybrid"), "editorial")

    def test_six_aspect_dimensions_are_even_and_positive(self) -> None:
        expected = {"9:16", "3:4", "4:5", "1:1", "4:3", "16:9"}
        self.assertEqual(set(video3d.ASPECT_DIMENSIONS.keys()), expected)
        for aspect, (w, h) in video3d.ASPECT_DIMENSIONS.items():
            self.assertGreater(w, 0, msg=aspect)
            self.assertGreater(h, 0, msg=aspect)
            self.assertEqual(w % 2, 0, msg=aspect)
            self.assertEqual(h % 2, 0, msg=aspect)

    def test_write_photo_motion_workspace_with_scene_assets(self) -> None:
        img = self._make_png("hero.png", (360, 480))
        ws = video3d.workspace_dir("pm1")
        video3d.write_scene_workspace(
            ws,
            settings={"width": 720, "height": 960, "fps": 30, "frames": 120, "style": "photo_motion", "hud": True},
            scenes=[
                {
                    "index": 1,
                    "sceneRole": "hook",
                    "title": "Mở đầu",
                    "start": 0,
                    "end": 4,
                    "caption": "Gọn nhẹ từng đường nét",
                    "cameraMotion": "parallax",
                    "transition": "fade",
                    "ctaText": "Xem ngay",
                    "imageAssetId": "asset_hero_1",
                }
            ],
            asset_paths=[img],
            scene_asset_map={"asset_hero_1": img},
        )
        html = (ws / "case" / "index.html").read_text(encoding="utf-8")
        host_js = (ws / "case" / "host.js").read_text(encoding="utf-8")
        self.assertEqual(html.count("<canvas"), 1)
        self.assertIn("assetsReady", host_js)
        self.assertIn('"id": "asset_hero_1"', host_js)
        self.assertTrue((ws / "assets" / "scene_asset_hero_1.png").is_file())

    def test_write_scene_workspace_copies_assets_and_manifest(self) -> None:
        img = self._make_png("product.png", (300, 150))
        ws = video3d.workspace_dir("proj1")
        video3d.write_scene_workspace(
            ws,
            settings={"width": 720, "height": 1280, "fps": 30, "frames": 120, "style": "editorial"},
            scenes=[{"index": 1, "title": "Intro", "layout": "hook", "start": 0, "end": 4}],
            asset_paths=[img],
        )
        self.assertTrue((ws / "case" / "index.html").is_file())
        self.assertTrue((ws / "case" / "host.js").is_file())
        self.assertFalse((ws / "case" / "scene.js").exists())
        self.assertTrue((ws / "assets" / "img_0.png").is_file())
        html = (ws / "case" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('id="topbar"', html)
        self.assertNotIn('id="caption-wrap"', html)
        self.assertNotIn('id="hybrid-layer"', html)
        self.assertNotIn(".visual-frame", html)
        self.assertNotIn(".visual-kb-img", html)
        self.assertIn("#faf9f6", html)
        self.assertIn('id="stage-canvas"', html)
        self.assertIn('id="svg-stage"', html)
        self.assertIn('id="stickman-dock"', html)
        self.assertIn("hook-burst", html)
        host_js = (ws / "case" / "host.js").read_text(encoding="utf-8")
        self.assertIn("render3DScene", host_js)
        self.assertIn("animateSceneSvg", host_js)
        self.assertIn("'grow-y'", host_js)
        self.assertIn("'draw'", host_js)
        self.assertIn("drawIsoBox", host_js)
        self.assertIn("render3DHook", host_js)
        self.assertIn("render3DArchitecture", host_js)
        self.assertIn("render3DSteps", host_js)
        self.assertIn("render3DCompare", host_js)
        self.assertIn("render3DChart", host_js)
        self.assertIn("render3DExample", host_js)
        self.assertIn("renderStickman", host_js)
        self.assertNotIn("renderVisualFrame", host_js)
        self.assertNotIn("resolveSceneImage", host_js)
        self.assertNotIn("updateCaption", host_js)
        self.assertIn('"key": "img_0"', host_js)

    def test_sanitize_scene_svg_strips_scripts_and_keeps_anim(self) -> None:
        dirty = (
            '<svg viewBox="0 0 600 400" onload="alert(1)">'
            "<script>alert(2)</script>"
            "<foreignObject><div>bad</div></foreignObject>"
            '<image href="https://evil.test/x.png"/>'
            '<g data-anim="steam"><path d="M10 10 C 12 0, 18 0, 20 -10"/></g>'
            "</svg>"
        )
        clean = video3d.sanitize_scene_svg(dirty)
        self.assertTrue(clean.startswith("<svg"))
        self.assertTrue(clean.endswith("</svg>"))
        self.assertIn('data-anim="steam"', clean)
        self.assertNotIn("<script", clean)
        self.assertNotIn("onload=", clean)
        self.assertNotIn("foreignObject", clean)
        self.assertNotIn("<image", clean)
        self.assertEqual(video3d.sanitize_scene_svg("<div>not svg</div>"), "")

    def test_build_and_validate_uses_whiteboard_without_llm(self) -> None:
        calls = 0

        def fake_render(ws: Path, mode: str, **kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"firstFrame": str(ws / "first_frame.png"), "sheet": str(ws / "preview.png"), "validated": True}

        with (
            patch.object(video3d.provider_client, "enhance", new=AsyncMock()) as llm_mock,
            patch.object(video3d, "is_playwright_available", return_value=True),
            patch.object(video3d, "render_scene", side_effect=fake_render),
        ):
            res = asyncio.run(
                video3d.build_and_validate_scene(
                    project_id="wb1",
                    idea="Test whiteboard",
                    style="stickman_light",
                    scenes=[{"index": 1, "title": "Shot", "start": 0, "end": 4}],
                    aspect="9:16",
                    duration=4.0,
                    fps=24,
                    asset_paths=[],
                )
            )
        llm_mock.assert_not_awaited()
        self.assertEqual(calls, 1)
        self.assertTrue(res["validated"])

    def test_video3d_api_crud_and_scene_traversal_blocked(self) -> None:
        with TestClient(main.app, base_url="http://127.0.0.1:8989") as client:
            presets = client.get("/api/video3d/presets")
            self.assertEqual(presets.status_code, 200)
            preset_body = presets.json()
            preset_ids = [p["id"] for p in preset_body["presets"]]
            self.assertEqual(preset_ids, ["editorial", "photo_motion"])
            self.assertNotIn("ttsConfig", preset_body)
            self.assertEqual(preset_body["voices"][0]["id"], "korva:hoang_nam")
            self.assertEqual(len(preset_body["voices"]), 11)
            self.assertTrue(all(v["id"].startswith("korva:") or v["id"] == "none" for v in preset_body["voices"]))
            self.assertIn("ttsAvailable", preset_body)
            self.assertIn(client.get("/api/video3d/tts-config").status_code, (404, 405))
            self.assertIn(client.post("/api/video3d/tts-models", json={}).status_code, (404, 405))

            created = client.post("/api/video3d", json={"name": "Demo Editorial", "idea": "1% habit rule"})
            self.assertEqual(created.status_code, 201)
            pid = created.json()["id"]
            self.assertEqual(created.json()["style"], "editorial")

            # Legacy style id is rejected by strict API schema (DB rows still normalize via normalize_style).
            legacy = client.patch(f"/api/video3d/{pid}", json={"style": "stickman_light"})
            self.assertEqual(legacy.status_code, 422)

            mock_script = json.dumps(
                {
                    "scenes": [
                        {"title": "Hook", "start": 0, "end": 4, "caption": "×37"},
                        {"title": "Proof", "start": 4, "end": 8, "caption": "Done"},
                    ]
                }
            )
            with patch.object(video3d.provider_client, "enhance", new=AsyncMock(return_value=mock_script)):
                scripted = client.post(f"/api/video3d/{pid}/script")
            self.assertEqual(scripted.status_code, 200)
            self.assertEqual(len(scripted.json()["script"]), 2)

            with patch.object(video3d, "is_playwright_available", return_value=False):
                built = client.post(f"/api/video3d/{pid}/generate")
            self.assertEqual(built.status_code, 200)
            self.assertTrue(built.json()["sceneUrl"].endswith("/case/index.html"))

            removed_vendor = client.get(f"/api/video3d/{pid}/scene/vendor/three.module.js")
            self.assertIn(removed_vendor.status_code, (403, 404))

            scene_html = client.get(f"/api/video3d/{pid}/scene/case/index.html")
            self.assertEqual(scene_html.status_code, 200)
            self.assertIn("text/html", scene_html.headers["content-type"])
            self.assertEqual(scene_html.headers.get("x-frame-options"), "SAMEORIGIN")
            self.assertEqual(scene_html.headers.get("content-security-policy"), "frame-ancestors 'self'")

            status_resp = client.get("/api/status")
            self.assertEqual(status_resp.status_code, 200)
            self.assertEqual(status_resp.headers.get("x-frame-options"), "DENY")
            self.assertEqual(status_resp.headers.get("content-security-policy"), "frame-ancestors 'none'")

            mp4 = config.DEFAULT_FOLDER / "preview.mp4"
            mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            txt = config.DEFAULT_FOLDER / "notes.txt"
            txt.write_text("nope", encoding="utf-8")
            with patch("app.files.safe_path", side_effect=lambda raw: Path(raw)):
                vid_resp = client.get("/api/file", params={"path": str(mp4)})
                self.assertEqual(vid_resp.status_code, 200)
                self.assertIn("video/mp4", vid_resp.headers["content-type"])
                bad_resp = client.get("/api/file", params={"path": str(txt)})
                self.assertEqual(bad_resp.status_code, 404)

            traversal = client.get(f"/api/video3d/{pid}/scene/../../app/studio.db")
            self.assertIn(traversal.status_code, (403, 404))

            # Hybrid AI visuals route was removed in favor of pure-code 3D Studio Motion.
            removed_visuals = client.post(f"/api/video3d/{pid}/visuals")
            self.assertIn(removed_visuals.status_code, (404, 405))

            ws_path = video3d.workspace_dir(pid)
            self.assertTrue(ws_path.is_dir())
            db.update_video3d(pid, video_path=str(mp4))
            with patch("app.files.safe_path", side_effect=lambda raw: Path(raw)):
                deleted = client.delete(f"/api/video3d/{pid}?delete_video=true")
            self.assertEqual(deleted.status_code, 204)
            self.assertFalse(ws_path.exists())
            self.assertFalse(mp4.exists())

    def test_recover_video3d_resets_only_inflight_projects(self) -> None:
        p_render = db.insert_video3d(name="Rendering", idea="a", aspect="9:16", duration=8.0, fps=24)
        p_script = db.insert_video3d(name="Scripting", idea="b", aspect="9:16", duration=8.0, fps=24)
        p_done = db.insert_video3d(name="Done", idea="c", aspect="9:16", duration=8.0, fps=24)
        p_draft = db.insert_video3d(name="Draft", idea="d", aspect="9:16", duration=8.0, fps=24)
        db.update_video3d(p_render["id"], status="rendering")
        db.update_video3d(p_script["id"], status="scripting")
        db.update_video3d(p_done["id"], status="done")

        recovered = db.recover_video3d()
        self.assertEqual(recovered, 2)
        self.assertEqual((db.get_video3d(p_render["id"]) or {})["status"], "failed")
        self.assertEqual((db.get_video3d(p_render["id"]) or {})["error"], "Interrupted by an app restart")
        self.assertEqual((db.get_video3d(p_script["id"]) or {})["status"], "failed")
        self.assertEqual((db.get_video3d(p_done["id"]) or {})["status"], "done")
        self.assertEqual((db.get_video3d(p_draft["id"]) or {})["status"], "draft")

    def test_video3d_workflow_starter_and_validation(self) -> None:
        _name, graph = starters.build("video_3d")
        self.assertTrue(any(n["type"] == "video3d" for n in graph["nodes"]))

        solo_graph = {
            "nodes": [
                {
                    "id": "v1",
                    "type": "video3d",
                    "position": {"x": 0, "y": 0},
                    "data": {"prompt": "Explain 1% habit rule", "style": "stickman_light", "aspect": "9:16", "duration": 8, "fps": 24},
                }
            ],
            "edges": [],
        }
        nodes, edges = executor.validate(solo_graph)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(len(edges), 0)
        self.assertEqual(executor.node_units(nodes["v1"]), 1)

        empty_graph = {
            "nodes": [{"id": "v1", "type": "video3d", "position": {"x": 0, "y": 0}, "data": {"prompt": ""}}],
            "edges": [],
        }
        with self.assertRaises(executor.GraphError):
            executor.validate(empty_graph)

    def test_stickman_whiteboard_normalization_and_sfx(self) -> None:
        scenes = video3d.normalize_scenes(
            [
                {
                    "title": "CHỨNG MINH",
                    "layout": "chart",
                    "pose": "point",
                    "stat": "×37",
                    "caption": "Sức mạnh lãi kép",
                    "items": [{"label": "Ngày 1", "value": 10}, {"label": "Ngày 365", "value": 98, "good": True}],
                    "words": [
                        {"text": "Sức", "start": 0.0, "end": 0.3},
                        {"text": "mạnh", "start": 0.3, "end": 0.6},
                    ],
                }
            ],
            4.0,
        )
        self.assertEqual(scenes[0]["layout"], "chart")
        self.assertEqual(scenes[0]["pose"], "point")
        self.assertEqual(scenes[0]["stat"], "×37")
        self.assertEqual(scenes[0]["voiceover"], "Sức mạnh lãi kép")
        self.assertEqual(len(scenes[0]["items"]), 2)
        self.assertEqual(scenes[0]["words"], [{"text": "Sức", "start": 0.0, "end": 0.3}, {"text": "mạnh", "start": 0.3, "end": 0.6}])
        self.assertIn("korva:hoang_nam", tts.VALID_VOICES)
        self.assertNotIn("en-US-AndrewMultilingualNeural", tts.VALID_VOICES)
        self.assertNotIn("vieneu:default", tts.VALID_VOICES)
        self.assertIn("upbeat", tts.VALID_BGM)

        self.assertIsNone(tts.generate_sfx_track([], 5.0, Path(self.tmp.name) / "empty.mp3"))
        if not video3d.is_ffmpeg_available():
            return
        sfx_out = Path(self.tmp.name) / "sfx.mp3"
        result = tts.generate_sfx_track(
            [
                {"index": 1, "start": 0.0, "end": 3.0, "layout": "hook"},
                {"index": 2, "start": 3.0, "end": 6.0, "layout": "architecture", "items": [{"label": "A"}, {"label": "B"}]},
                {"index": 3, "start": 6.0, "end": 9.0, "layout": "steps", "items": [{"label": "1"}, {"label": "2"}]},
                {"index": 4, "start": 9.0, "end": 12.0, "layout": "compare", "items": [{"label": "Old"}, {"label": "New"}]},
                {"index": 5, "start": 12.0, "end": 15.0, "layout": "chart", "items": [{"label": "X", "value": 80}]},
            ],
            15.0,
            sfx_out,
        )
        self.assertIsNotNone(result)
        self.assertTrue(sfx_out.is_file())
        self.assertGreater(sfx_out.stat().st_size, 1000)

    def test_trim_voice_silence_strips_dead_air(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg/ffprobe not installed")
        clip = Path(self.tmp.name) / "padded.mp3"
        proc = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-t",
                "0.6",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-f",
                "lavfi",
                "-t",
                "0.6",
                "-i",
                "sine=frequency=440:sample_rate=44100",
                "-f",
                "lavfi",
                "-t",
                "0.6",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-filter_complex",
                "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
                "-map",
                "[out]",
                "-c:a",
                "libmp3lame",
                "-q:a",
                "3",
                str(clip),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        orig_dur = tts.probe_audio_duration(clip)
        self.assertGreater(orig_dur, 1.6)
        trimmed_dur = tts.trim_voice_silence(clip)
        self.assertGreater(trimmed_dur, 0.3)
        self.assertLess(trimmed_dur, 1.3)

    def test_legacy_voices_normalize_to_local_korva(self) -> None:
        self.assertEqual(tts.normalize_voice("korva:khanh_vy"), "korva:khanh_vy")
        self.assertEqual(tts.normalize_voice("none"), "none")
        self.assertEqual(tts.normalize_voice("ckey:Speakvela/ElevenLabs-TTS|onyx"), "korva:hoang_nam")
        self.assertEqual(tts.normalize_voice("en-US-AndrewMultilingualNeural"), "korva:hoang_nam")
        self.assertEqual(tts.normalize_voice(""), "korva:hoang_nam")
        self.assertFalse(tts.is_valid_voice("ckey:Speakvela/ElevenLabs-TTS|onyx"))
        self.assertFalse(tts.is_valid_voice("en-US-AndrewMultilingualNeural"))

    def test_deep_dive_duration_and_github_url_regex(self) -> None:
        m = video3d._GITHUB_REPO_RE.search("Explain https://github.com/google-research/harness2 clearly")
        self.assertIsNotNone(m)
        if m is not None:
            self.assertEqual((m.group(1), m.group(2)), ("google-research", "harness2"))

        long_vo = "Đây là câu thuyết minh chi tiết để giải thích rõ ràng cơ chế hoạt động từng bước một cho người mới bắt đầu. " * 2
        self.assertGreater(len(long_vo), 200)
        scenes = video3d.normalize_scenes(
            [{"title": f"S{i}", "layout": "example", "voiceover": long_vo, "start": i * 8, "end": (i + 1) * 8} for i in range(7)],
            60.0,
        )
        self.assertEqual(len(scenes), 7)
        self.assertEqual(scenes[-1]["end"], 60.0)
        self.assertGreater(len(scenes[0]["voiceover"]), 200)

    def test_mix_video_audio_resamples_48khz(self) -> None:
        raw_mp4 = Path(self.tmp.name) / "raw.mp4"
        out_mp4 = Path(self.tmp.name) / "out.mp4"
        voice_mp3 = Path(self.tmp.name) / "voice.mp3"
        raw_mp4.write_bytes(b"mp4")
        voice_mp3.write_bytes(b"mp3")
        captured: dict[str, list[str]] = {}

        def fake_run(cmd: list[str], **kwargs: Any) -> Any:
            captured["cmd"] = cmd
            out_mp4.write_bytes(b"done")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with patch.object(tts.subprocess, "run", side_effect=fake_run):
            tts.mix_video_audio(raw_mp4, out_mp4, voice_path=voice_mp3)
        cmd = captured["cmd"]
        self.assertIn("-ar", cmd)
        self.assertEqual(cmd[cmd.index("-ar") + 1], "48000")
        self.assertIn("aresample=48000", " ".join(cmd))

    def test_korva_voice_validation_and_batch_caching(self) -> None:
        self.assertTrue(tts.is_valid_voice("korva:hoang_nam"))
        self.assertTrue(tts.is_valid_voice("korva:khanh_vy"))
        self.assertFalse(tts.is_valid_voice("korva:unknown"))
        self.assertEqual(tts._korva_speed("+0%"), 1.05)
        self.assertEqual(tts._korva_speed("+12%"), 1.18)

        work = Path(self.tmp.name) / "korva_cache_work"
        scenes = [
            {"index": 1, "title": "S1", "voiceover": "Xin chào mọi người"},
            {"index": 2, "title": "S2", "voiceover": "Giọng local ổn định tuyệt đối"},
        ]
        batch_calls: list[list[str]] = []
        progress_seen: list[float] = []

        async def fake_batch(
            voice_id: str,
            rate: str,
            items: list[tuple[int, str, Path]],
            on_item_done: Any = None,
        ) -> dict[int, float]:
            batch_calls.append([t for _i, t, _p in items])
            durs: dict[int, float] = {}
            for idx, _text, out_mp3 in items:
                out_mp3.write_bytes(b"ID3korva")
                durs[idx] = 1.8
                if on_item_done is not None:
                    await on_item_done(idx)
            return durs

        def fake_concat(clips: list[tuple[Path, float]], out_path: Path) -> Path:
            out_path.write_bytes(b"ID3concat")
            return out_path

        with (
            patch.object(tts, "is_local_tts_available", return_value=True),
            patch.object(tts, "_run_korva_batch", side_effect=fake_batch),
            patch.object(tts, "probe_audio_duration", return_value=1.8),
            patch.object(tts, "_concat_with_padding", side_effect=fake_concat),
        ):
            asyncio.run(
                tts.synthesize_storyboard_voiceover(
                    scenes,
                    voice="korva:hoang_nam",
                    rate="+0%",
                    work_dir=work,
                    on_progress=progress_seen.append,
                )
            )
            self.assertEqual(len(batch_calls), 1)
            self.assertEqual(len(batch_calls[0]), 2)
            self.assertEqual(progress_seen, [0.5, 1.0])

            # Second identical run hits SHA-256 disk cache with 0 worker launches.
            batch_calls.clear()
            progress_seen.clear()
            asyncio.run(
                tts.synthesize_storyboard_voiceover(
                    scenes,
                    voice="korva:hoang_nam",
                    rate="+0%",
                    work_dir=work,
                    on_progress=progress_seen.append,
                )
            )
            self.assertEqual(batch_calls, [])
            self.assertEqual(progress_seen, [0.5, 1.0])

    def test_korva_worker_assets_lookup_and_pcm16(self) -> None:
        hf_home = Path(self.tmp.name) / "hf"
        snaps = hf_home / "hub" / "models--dogenthq--KorvaTTS" / "snapshots"
        incomplete = snaps / "old_incomplete" / "onnx"
        incomplete.mkdir(parents=True)
        (incomplete / "vocoder.onnx").write_bytes(b"x")
        self.assertIsNone(korva_worker.find_cached_assets_dir(hf_home))

        complete = snaps / "good_snap"
        onnx_dir = complete / "onnx"
        onnx_dir.mkdir(parents=True)
        for fname in korva_worker.ONNX_REQUIRED_FILES:
            (onnx_dir / fname).write_bytes(b"ok")
        self.assertEqual(korva_worker.find_cached_assets_dir(hf_home), complete.resolve())

        pcm = korva_worker.encode_pcm16([-2.0, -1.0, 0.0, 1.0, 2.0, float("nan")])
        self.assertEqual(len(pcm), 12)

    def test_photo_motion_scene_image_routes_and_render_check(self) -> None:
        img_path = self._make_png("prod.png", (300, 400))
        img_bytes = img_path.read_bytes()
        with TestClient(main.app, base_url="http://127.0.0.1:8989") as client:
            asset_row = db.insert_asset(str(img_path), "upload", 300, 400, False, {"name": "prod.png"})
            created = client.post(
                "/api/video3d",
                json={
                    "name": "Photo Motion Test",
                    "idea": "Review bình giữ nhiệt",
                    "style": "photo_motion",
                    "aspect": "3:4",
                    "duration": 12.0,
                    "assets": [asset_row["id"]],
                },
            )
            self.assertEqual(created.status_code, 201)
            pid = created.json()["id"]
            self.assertEqual(created.json()["style"], "photo_motion")
            self.assertEqual(created.json()["aspect"], "3:4")

            patched = client.patch(
                f"/api/video3d/{pid}",
                json={
                    "script": [
                        {
                            "index": 1,
                            "sceneRole": "hook",
                            "title": "Hook",
                            "start": 0.0,
                            "end": 6.0,
                            "caption": "Giữ nhiệt 24h",
                            "imagePrompt": "minimalist insulated bottle on wooden desk",
                            "cameraMotion": "push",
                            "transition": "fade",
                        },
                        {
                            "index": 2,
                            "sceneRole": "cta",
                            "title": "CTA",
                            "start": 6.0,
                            "end": 12.0,
                            "caption": "Ưu đãi hôm nay",
                            "imagePrompt": "close-up lid detail soft light",
                            "cameraMotion": "orbit",
                            "transition": "zoom",
                            "ctaText": "Mua ngay",
                        },
                    ]
                },
            )
            self.assertEqual(patched.status_code, 200)

            # Direct assign existing product photo at $0.
            assigned = client.post(f"/api/video3d/{pid}/scenes/1/image", json={"assetId": asset_row["id"]})
            self.assertEqual(assigned.status_code, 200)
            self.assertEqual(assigned.json()["script"][0]["imageAssetId"], asset_row["id"])
            self.assertTrue(assigned.json()["script"][0]["imageUrl"].startswith("/api/file?"))

            # Batch generate only missing scene images (scene 1 kept, scene 2 generated).
            with (
                patch("app.api.provider_client.generate", new=AsyncMock(return_value=[img_bytes])) as gen_mock,
                patch("app.api.files.save_result", return_value=(img_path, 300, 400, False)),
            ):
                batch = client.post(f"/api/video3d/{pid}/scene-images", json={"onlyMissing": True, "size": "1k", "quality": "standard"})
            self.assertEqual(batch.status_code, 200)
            self.assertEqual(gen_mock.await_count, 1)
            self.assertTrue(batch.json()["script"][1]["imageAssetId"])

            # Building scene writes case/index.html + case/host.js, and /render passes the host.js check.
            with patch.object(video3d, "is_playwright_available", return_value=False):
                built = client.post(f"/api/video3d/{pid}/generate")
            self.assertEqual(built.status_code, 200)

            with (
                patch.object(video3d, "is_playwright_available", return_value=False),
                patch.object(video3d, "is_ffmpeg_available", return_value=False),
            ):
                render_resp = client.post(f"/api/video3d/{pid}/render")
            self.assertEqual(render_resp.status_code, 400)
            self.assertIn("Playwright Chromium", render_resp.json()["error"])


if __name__ == "__main__":
    unittest.main()
