import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from app import config, db
from app.provider import (
    ProviderClient,
    ProviderConfig,
    ProviderError,
    _compact_video_prompt,
    _extract_video_result_fields,
    _model_fixed_duration,
    _video_base_candidates,
    _video_endpoint_urls,
    build_litellm_kwargs,
    classify_models,
    load_provider_config,
    mask_api_key,
    public_status,
    save_provider_config,
)


def _png_bytes(color: tuple[int, int, int] = (20, 120, 220), size: tuple[int, int] = (64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class ProviderConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_app_dir = config.APP_DIR
        self.orig_db_path = config.DB_PATH
        self.orig_env_key = config.DEFAULT_API_KEY
        self.orig_env_base = config.DEFAULT_API_BASE
        config.APP_DIR = Path(self.tmp.name)
        config.DB_PATH = Path(self.tmp.name) / "studio.db"
        config.DEFAULT_API_KEY = "env-secret-key-9999"
        config.DEFAULT_API_BASE = "https://env.example.com/v1"
        db.init()

    def tearDown(self) -> None:
        config.APP_DIR = self.orig_app_dir
        config.DB_PATH = self.orig_db_path
        config.DEFAULT_API_KEY = self.orig_env_key
        config.DEFAULT_API_BASE = self.orig_env_base
        self.tmp.cleanup()

    def test_ui_config_overrides_env_and_never_leaks_key(self) -> None:
        cfg = load_provider_config()
        self.assertEqual(cfg.api_key, "env-secret-key-9999")
        self.assertFalse(cfg.has_stored_key)
        self.assertTrue(cfg.has_env_key)

        saved = save_provider_config(
            {
                "providerMode": "custom_openai",
                "apiBase": "https://custom.example.com/v1/",
                "apiKey": "sk-super-secret-12345678",
                "imageModel": "org/my-image-model",
                "textModel": "org/my-text-model",
            }
        )
        self.assertEqual(saved.api_key, "sk-super-secret-12345678")
        self.assertEqual(saved.api_base, "https://custom.example.com/v1")
        self.assertTrue(saved.has_stored_key)

        status = public_status(saved)
        self.assertNotIn("sk-super-secret-12345678", str(status))
        self.assertEqual(status["apiKeyPreview"], mask_api_key("sk-super-secret-12345678"))
        self.assertTrue(status["configured"])

    def test_omitting_api_key_preserves_and_clear_removes_stored_key(self) -> None:
        save_provider_config({"apiKey": "sk-stored-key-abcdef"})
        kept = save_provider_config({"imageModel": "openai/gpt-image-1.5"})
        self.assertEqual(kept.api_key, "sk-stored-key-abcdef")

        cleared = save_provider_config({"clearApiKey": True})
        self.assertFalse(cleared.has_stored_key)
        self.assertEqual(cleared.api_key, "env-secret-key-9999")

    def test_litellm_routing_kwargs(self) -> None:
        auto_with_base = ProviderConfig(
            provider_mode="auto",
            api_base="https://gw.example.com/v1",
            api_key="k",
            image_model="vendor/model-x",
            image_edit_model="",
            text_model="vendor/text-x",
            multi_image_edit=False,
        )
        kw = build_litellm_kwargs(auto_with_base, auto_with_base.image_model)
        self.assertEqual(kw["custom_llm_provider"], "openai")
        self.assertEqual(kw["api_base"], "https://gw.example.com/v1")

        auto_no_base = ProviderConfig(
            provider_mode="auto",
            api_base="",
            api_key="k",
            image_model="gemini/imagen-3",
            image_edit_model="",
            text_model="gemini/gemini-2.0-flash",
            multi_image_edit=False,
        )
        kw2 = build_litellm_kwargs(auto_no_base, auto_no_base.image_model)
        self.assertNotIn("custom_llm_provider", kw2)
        self.assertNotIn("api_base", kw2)

    def test_invalid_api_base_rejected(self) -> None:
        with self.assertRaises(ProviderError):
            save_provider_config({"apiBase": "ftp://example.com"})
        with self.assertRaises(ProviderError):
            save_provider_config({"apiBase": "https://user:pass@example.com/v1"})

    def test_classify_models_separates_image_text_and_non_chat(self) -> None:
        result = classify_models(
            [
                "gpt-5.5",
                "daongocson12022004/gpt-image-2.5",
                "wowztools/nano-banana-pro",
                "knqkling/Kling-Image",
                "text-embedding-3-small",
                "Speakvela/ElevenLabs-TTS",
                "darlack13/Veo-3.1-Lite-720p-8s",
                "gpt-5.5",
            ]
        )
        self.assertEqual(
            result["imageModels"],
            ["daongocson12022004/gpt-image-2.5", "knqkling/Kling-Image", "wowztools/nano-banana-pro"],
        )
        self.assertEqual(result["videoModels"], ["darlack13/Veo-3.1-Lite-720p-8s"])
        self.assertEqual(result["textModels"], ["gpt-5.5"])
        self.assertEqual(result["total"], 7)

    def test_video_endpoint_isolation_and_key_masking(self) -> None:
        save_provider_config(
            {
                "image": {"apiBase": "https://img.example.com/v1", "apiKey": "sk-img-secret-1111", "model": "img-1"},
                "video": {"apiBase": "https://api.xah.io/v2/", "apiKey": "sk-vid-secret-9999", "model": "darlack13/Veo-3.1-Lite-720p-8s"},
            }
        )
        cfg = load_provider_config()
        self.assertEqual(cfg.video_api_base, "https://api.xah.io/v2")
        self.assertEqual(cfg.video_api_key, "sk-vid-secret-9999")
        self.assertEqual(cfg.api_base, "https://img.example.com/v1")
        self.assertEqual(cfg.api_key, "sk-img-secret-1111")

        status = public_status(cfg)
        self.assertNotIn("sk-vid-secret-9999", str(status))
        self.assertTrue(status["endpoints"]["video"]["configured"])
        self.assertEqual(status["endpoints"]["video"]["apiKeyPreview"], mask_api_key("sk-vid-secret-9999"))
        self.assertEqual(status["videoModel"], "darlack13/Veo-3.1-Lite-720p-8s")

        # copyKeyFrom: video -> llm and clearing video key keeps image/llm intact
        save_provider_config({"llm": {"copyKeyFrom": "video"}, "video": {"clearApiKey": True}})
        after = load_provider_config()
        self.assertEqual(after.llm_api_key, "sk-vid-secret-9999")
        self.assertFalse(after.video_has_stored_key)
        self.assertEqual(after.api_key, "sk-img-secret-1111")

    def test_video_endpoint_urls_and_result_extraction(self) -> None:
        self.assertEqual(
            _video_endpoint_urls("https://api.xah.io/v2"),
            (
                "https://api.xah.io/v2/video_generation",
                "https://api.xah.io/v2/query/video_generation/{job_id}",
                "https://api.xah.io/v2/video_generation/{job_id}",
            ),
        )
        self.assertEqual(
            _video_endpoint_urls("https://api.xah.io"),
            (
                "https://api.xah.io/v2/video_generation",
                "https://api.xah.io/v2/query/video_generation/{job_id}",
                "https://api.xah.io/v2/video_generation/{job_id}",
            ),
        )
        self.assertEqual(
            _video_endpoint_urls("https://api.xah.io/v2/video_generation"),
            (
                "https://api.xah.io/v2/video_generation",
                "https://api.xah.io/v2/query/video_generation/{job_id}",
                "https://api.xah.io/v2/video_generation/{job_id}",
            ),
        )

        parsed = _extract_video_result_fields(
            {
                "task_id": "job_123",
                "status": "succeeded",
                "progress": 100,
                "output": {"video": {"url": "https://cdn.example.com/out.mp4"}},
                "cover_url": "https://cdn.example.com/cover.jpg",
            }
        )
        self.assertEqual(parsed["remoteJobId"], "job_123")
        self.assertEqual(parsed["status"], "succeeded")
        self.assertEqual(parsed["progress"], 1.0)
        self.assertEqual(parsed["videoUrl"], "https://cdn.example.com/out.mp4")
        self.assertEqual(parsed["thumbUrl"], "https://cdn.example.com/cover.jpg")

        nested = _extract_video_result_fields({"data": {"id": "j9", "state": "processing", "progress": 42}})
        self.assertEqual(nested["remoteJobId"], "j9")
        self.assertEqual(nested["status"], "running")
        self.assertAlmostEqual(nested["progress"], 0.42)

        failed = _extract_video_result_fields({"id": "j0", "status": "failed", "error": {"message": "Quota exceeded"}})
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"], "Quota exceeded")

        self.assertEqual(
            _video_base_candidates("https://api.xah.io/v1"),
            ["https://api.xah.io/v1", "https://api.xah.io/v2"],
        )
        self.assertEqual(_video_base_candidates("https://api.xah.io/v2"), ["https://api.xah.io/v2"])

        xah_failed = _extract_video_result_fields(
            {
                "base_resp": {"status_code": 0, "status_msg": "success"},
                "task": {
                    "task_id": "job_1",
                    "status": "failed",
                    "error": {"code": "expired", "message": "The media job result has expired."},
                },
            }
        )
        self.assertEqual(xah_failed["remoteJobId"], "job_1")
        self.assertEqual(xah_failed["status"], "failed")
        self.assertEqual(xah_failed["error"], "The media job result has expired.")

        xah_rel = _extract_video_result_fields(
            {
                "base_resp": {"status_code": 0, "status_msg": "success"},
                "task": {
                    "task_id": "job_2",
                    "status": "succeeded",
                    "video_url": "/v2/video_generation/job_2/content",
                },
            },
            origin="https://api.xah.io",
        )
        self.assertEqual(xah_rel["videoUrl"], "https://api.xah.io/v2/video_generation/job_2/content")

        base_resp_err = _extract_video_result_fields({"base_resp": {"status_code": 1004, "status_msg": "insufficient balance"}})
        self.assertEqual(base_resp_err["status"], "failed")
        self.assertEqual(base_resp_err["error"], "insufficient balance")

        self.assertEqual(_model_fixed_duration("darlack13/Veo-3.1-Lite-720p-8s"), 8)
        self.assertIsNone(_model_fixed_duration("veo-3"))

        long_scene = " ".join(f"Sentence {i} describes a calm ocean wave hitting warm golden rocks at sunset." for i in range(60))
        with_neg = f"{long_scene} Negative Constraints (recommended to include): Negative prompt: blurry, watermark, jitter."
        compacted_neg = _compact_video_prompt(with_neg, len(long_scene) + 5)
        self.assertNotIn("Negative Constraints", compacted_neg)
        self.assertLessEqual(len(compacted_neg), len(long_scene) + 5)

        compacted_cut = _compact_video_prompt(long_scene, 1200)
        self.assertLessEqual(len(compacted_cut), 1200)
        self.assertTrue(compacted_cut.endswith("."))
        self.assertEqual(_compact_video_prompt("A" * 500, 200), "A" * 200)


class ProviderClientAsyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_app_dir = config.APP_DIR
        self.orig_db_path = config.DB_PATH
        self.orig_env_key = config.DEFAULT_API_KEY
        config.APP_DIR = Path(self.tmp.name)
        config.DB_PATH = Path(self.tmp.name) / "studio.db"
        config.DEFAULT_API_KEY = ""
        db.init()
        save_provider_config(
            {
                "providerMode": "auto",
                "apiBase": "https://gw.example.com/v1",
                "apiKey": "sk-test-key-0001",
                "imageModel": "vendor/img",
                "imageEditModel": "vendor/img-edit",
                "textModel": "vendor/txt",
                "multiImageEdit": False,
            }
        )
        self.client = ProviderClient()

    async def asyncTearDown(self) -> None:
        await self.client.stop()
        config.APP_DIR = self.orig_app_dir
        config.DB_PATH = self.orig_db_path
        config.DEFAULT_API_KEY = self.orig_env_key
        self.tmp.cleanup()

    async def test_generate_text_to_image(self) -> None:
        payload = _png_bytes()
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="A ceramic cup",
                image_paths=[],
                aspect="4:5",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
                avoid="blurry",
            )
        self.assertEqual(images, [payload])
        kwargs = fake_litellm.aimage_generation.call_args.kwargs
        self.assertEqual(kwargs["model"], "vendor/img")
        self.assertEqual(kwargs["size"], "1024x1280")
        self.assertEqual(kwargs["quality"], "medium")
        self.assertEqual(kwargs["custom_llm_provider"], "openai")
        self.assertIn("Avoid: blurry", kwargs["prompt"])

    async def test_generate_multi_image_composes_single_contact_sheet(self) -> None:
        img1 = Path(self.tmp.name) / "a.png"
        img2 = Path(self.tmp.name) / "b.png"
        img3 = Path(self.tmp.name) / "c.png"
        img1.write_bytes(_png_bytes((255, 0, 0)))
        img2.write_bytes(_png_bytes((0, 0, 255)))
        img3.write_bytes(_png_bytes((0, 128, 0)))
        payload = _png_bytes((0, 255, 0))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            acompletion=AsyncMock(),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Combine KOL with products",
                image_paths=[img1, img2, img3],
                image_labels=["KOL 1", "PRODUCT 1", "PRODUCT 2"],
                aspect="1:1",
                size="1k",
                quality="fast",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        kwargs = fake_litellm.aimage_edit.call_args.kwargs
        self.assertEqual(kwargs["model"], "vendor/img-edit")
        self.assertIsInstance(kwargs["image"], io.BytesIO)
        self.assertEqual(kwargs["image"].name, "reference-sheet.png")
        self.assertIn("KOL 1", kwargs["prompt"])
        self.assertIn("PRODUCT 1", kwargs["prompt"])
        self.assertIn("PRODUCT 2", kwargs["prompt"])

    async def test_generate_multi_image_native_sends_array_when_enabled(self) -> None:
        save_provider_config({"multiImageEdit": True})
        paths = []
        for idx in range(4):
            p = Path(self.tmp.name) / f"ref{idx}.png"
            p.write_bytes(_png_bytes((idx * 50, 100, 200)))
            paths.append(p)
        payload = _png_bytes((20, 20, 20))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            acompletion=AsyncMock(),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Keep KOL and 3 products",
                image_paths=paths,
                image_labels=["KOL 1", "PRODUCT 1", "PRODUCT 2", "PRODUCT 3"],
                aspect="16:9",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        kwargs = fake_litellm.aimage_edit.call_args.kwargs
        self.assertIsInstance(kwargs["image"], list)
        self.assertEqual(len(kwargs["image"]), 4)

    async def test_generate_tries_edit_first_even_when_edit_model_blank_then_falls_back(self) -> None:
        save_provider_config({"imageEditModel": ""})
        img = Path(self.tmp.name) / "ref.png"
        img.write_bytes(_png_bytes())
        payload = _png_bytes((12, 34, 56))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            aimage_edit=AsyncMock(side_effect=RuntimeError("The model does not support route images/edits.")),
            acompletion=AsyncMock(return_value={"choices": [{"message": {"content": "Grounded master prompt keeping structure"}}]}),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Summer social banner",
                image_paths=[img],
                image_labels=["KOL 1"],
                aspect="16:9",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
                prompt_grounded=False,
            )
        self.assertEqual(images, [payload])
        fake_litellm.aimage_edit.assert_awaited_once()
        self.assertEqual(fake_litellm.aimage_edit.call_args.kwargs["model"], "vendor/img")
        fake_litellm.acompletion.assert_awaited_once()
        gen_kwargs = fake_litellm.aimage_generation.call_args.kwargs
        self.assertEqual(gen_kwargs["model"], "vendor/img")
        self.assertEqual(gen_kwargs["prompt"], "Grounded master prompt keeping structure")

    async def test_generate_with_image_skips_vision_when_prompt_already_grounded(self) -> None:
        save_provider_config({"imageEditModel": ""})
        img = Path(self.tmp.name) / "ref.png"
        img.write_bytes(_png_bytes())
        payload = _png_bytes((90, 80, 70))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            aimage_edit=AsyncMock(side_effect=RuntimeError("The model does not support route images/edits.")),
            acompletion=AsyncMock(),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Already grounded standalone prompt",
                image_paths=[img],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
                prompt_grounded=True,
            )
        self.assertEqual(images, [payload])
        fake_litellm.aimage_edit.assert_awaited_once()
        fake_litellm.acompletion.assert_not_awaited()
        self.assertEqual(fake_litellm.aimage_generation.call_args.kwargs["prompt"], "Already grounded standalone prompt")

    async def test_generate_falls_back_to_generation_when_edit_route_unsupported(self) -> None:
        img = Path(self.tmp.name) / "ref.png"
        img.write_bytes(_png_bytes())
        payload = _png_bytes((100, 150, 200))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(return_value={"data": [{"b64_json": base64.b64encode(payload).decode()}]}),
            aimage_edit=AsyncMock(side_effect=RuntimeError("The model does not support route images/edits.")),
            acompletion=AsyncMock(return_value={"choices": [{"message": {"content": "Grounded fallback prompt"}}]}),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Edit this photo",
                image_paths=[img],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        fake_litellm.aimage_edit.assert_awaited_once()
        fake_litellm.acompletion.assert_awaited_once()
        self.assertEqual(fake_litellm.aimage_generation.call_args.kwargs["prompt"], "Grounded fallback prompt")

    async def test_enhance_uses_acompletion(self) -> None:
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(return_value={"choices": [{"message": {"content": "Better prompt text"}}]}),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            result = await self.client.enhance("a cat", [], "Rewrite cleanly.")
        self.assertEqual(result, "Better prompt text")
        kwargs = fake_litellm.acompletion.call_args.kwargs
        self.assertEqual(kwargs["model"], "vendor/txt")

    async def test_enhance_falls_back_to_anthropic_messages_when_chat_completions_blocked(self) -> None:
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(side_effect=RuntimeError("/v1/chat/completions is blocked")),
        )
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch.object(self.client, "_enhance_anthropic_messages", new=AsyncMock(return_value="Prompt OK")) as mock_msg,
        ):
            result = await self.client.enhance("Write prompt", [], "System guide")
        self.assertEqual(result, "Prompt OK")
        mock_msg.assert_awaited_once()

    async def test_enhance_falls_back_to_text_only_when_model_rejects_images(self) -> None:
        img = Path(self.tmp.name) / "ref.png"
        img.write_bytes(_png_bytes())
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(
                side_effect=[
                    RuntimeError("Model does not support image input"),
                    {"choices": [{"message": {"content": "Text-only fallback prompt"}}]},
                ]
            ),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            result = await self.client.enhance("Keep blueprint", [img], "Preserve structure")
        self.assertEqual(result, "Text-only fallback prompt")
        self.assertEqual(fake_litellm.acompletion.await_count, 2)
        second_user = fake_litellm.acompletion.await_args_list[1].kwargs["messages"][1]["content"]
        self.assertEqual(second_user, "Keep blueprint")

    async def test_list_models_parses_openai_and_gemini_responses(self) -> None:
        class FakeContent:
            def __init__(self, body: bytes) -> None:
                self._body = body

            async def iter_chunked(self, _: int):
                yield self._body

        class FakeResponse:
            def __init__(self, payload: dict) -> None:
                self.status = 200
                self.content = FakeContent(json.dumps(payload).encode("utf-8"))

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

        class FakeSession:
            def __init__(self, payload: dict) -> None:
                self._payload = payload
                self.last_url = ""
                self.last_headers: dict[str, str] = {}

            def get(self, url: str, headers: dict[str, str], **_kwargs):
                self.last_url = url
                self.last_headers = headers
                return FakeResponse(self._payload)

            async def close(self) -> None:
                return None

        openai_session = FakeSession({"data": [{"id": "gpt-5.5"}, {"id": "org/gpt-image-2"}]})
        self.client._session = openai_session  # type: ignore[assignment]
        res = await self.client.list_models()
        self.assertEqual(openai_session.last_url, "https://gw.example.com/v1/models")
        self.assertEqual(res["imageModels"], ["org/gpt-image-2"])
        self.assertEqual(res["textModels"], ["gpt-5.5"])

        gemini_session = FakeSession({"models": [{"name": "models/gemini-2.0-flash"}, {"name": "models/imagen-3.0-generate"}]})
        self.client._session = gemini_session  # type: ignore[assignment]
        gem = await self.client.list_models({"providerMode": "gemini", "apiBase": "", "apiKey": "gm-test"})
        self.assertEqual(gemini_session.last_url, "https://generativelanguage.googleapis.com/v1beta/models")
        self.assertEqual(gemini_session.last_headers.get("x-goog-api-key"), "gm-test")
        self.assertEqual(gem["imageModels"], ["gemini/imagen-3.0-generate"])
        self.assertEqual(gem["textModels"], ["gemini/gemini-2.0-flash"])
        self.assertEqual(gem["endpoint"], "https://generativelanguage.googleapis.com/v1beta/models")
        self.assertNotIn("gm-test", str(gem))

        # Test automatic fallback from /models (404) -> /v1/models (200)
        class FallbackSession:
            def __init__(self) -> None:
                self.urls: list[str] = []

            def get(self, url: str, headers: dict[str, str], **_kwargs):
                self.urls.append(url)
                resp = FakeResponse({"data": [{"id": "custom/image-1"}]} if url.endswith("/v1/models") else {"error": "not found"})
                if not url.endswith("/v1/models"):
                    resp.status = 404
                return resp

            async def close(self) -> None:
                return None

        fb = FallbackSession()
        self.client._session = fb  # type: ignore[assignment]
        fb_res = await self.client.list_models({"providerMode": "custom_openai", "apiBase": "https://host.example.com", "apiKey": "k-fb"})
        self.assertEqual(fb.urls, ["https://host.example.com/models", "https://host.example.com/v1/models"])
        self.assertEqual(fb_res["endpoint"], "https://host.example.com/v1/models")
        self.assertEqual(fb_res["imageModels"], ["custom/image-1"])
        self.assertNotIn("k-fb", str(fb_res))

        # Azure requires apiBase and sends api-key header
        with self.assertRaises(ProviderError):
            await self.client.list_models({"providerMode": "azure", "apiBase": "", "apiKey": "az-key"})
        az_session = FakeSession({"data": [{"id": "gpt-4o"}]})
        self.client._session = az_session  # type: ignore[assignment]
        az_res = await self.client.list_models({"providerMode": "azure", "apiBase": "https://my.openai.azure.com", "apiKey": "az-key"})
        self.assertEqual(az_session.last_headers.get("api-key"), "az-key")
        self.assertEqual(az_res["textModels"], ["gpt-4o"])
        self.assertNotIn("api-version", az_res["endpoint"])
        self.assertNotIn("az-key", str(az_res))

        self.client._session = None

    async def test_generate_retries_transient_524_html_and_extracts_title(self) -> None:
        html_524 = "<!DOCTYPE html><html><head><title>524: A timeout occurred</title></head><body>Cloudflare</body></html>"
        payload = _png_bytes((5, 10, 15))

        class Fake524Error(Exception):
            status_code = 524

        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(
                side_effect=[
                    Fake524Error(html_524),
                    {"data": [{"b64_json": base64.b64encode(payload).decode()}]},
                ]
            ),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(),
        )
        sleep_mock = AsyncMock()
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch("app.provider.asyncio.sleep", new=sleep_mock),
        ):
            images = await self.client.generate(
                prompt="A glass bottle",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(fake_litellm.aimage_generation.await_count, 2)
        sleep_mock.assert_awaited_once_with(2.0)

        # When all retries are exhausted, raw HTML is replaced by the concise <title> text
        fake_fail = SimpleNamespace(
            aimage_generation=AsyncMock(side_effect=Fake524Error(html_524)),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(),
        )
        with (
            patch("app.provider._import_litellm", return_value=fake_fail),
            patch("app.provider.asyncio.sleep", new=AsyncMock()),
            self.assertRaises(ProviderError) as ctx,
        ):
            await self.client.generate(
                prompt="A glass bottle",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertIn("524: A timeout occurred", str(ctx.exception))
        self.assertNotIn("<html", str(ctx.exception).lower())
        self.assertEqual(fake_fail.aimage_generation.await_count, 3)

    async def test_generate_falls_back_to_standard_openai_size(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        payload = _png_bytes((30, 60, 90))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(
                side_effect=[
                    BadRequestError("Invalid size 1376x768; must be 1024x1024, 1536x1024, or 1024x1536."),
                    {"data": [{"b64_json": base64.b64encode(payload).decode()}]},
                ]
            ),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Wide banner",
                image_paths=[],
                aspect="16:9",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(fake_litellm.aimage_generation.await_count, 2)
        first_size = fake_litellm.aimage_generation.await_args_list[0].kwargs["size"]
        second_size = fake_litellm.aimage_generation.await_args_list[1].kwargs["size"]
        self.assertEqual(first_size, "1376x768")
        self.assertEqual(second_size, "1536x1024")

    def test_map_exception_formats_content_policy_violation(self) -> None:
        class ContentPolicyViolationError(Exception):
            pass

        err1 = self.client._map_exception(ContentPolicyViolationError("unsafe prompt"), "sk-secret")
        self.assertEqual(str(err1), "Blocked by the provider's content safety policy — revise the prompt and retry.")

        class BadRequestError(Exception):
            pass

        wrapped = BadRequestError("litellm.ContentPolicyViolationError: Request blocked by the model's content safety policy.")
        err2 = self.client._map_exception(wrapped, "sk-secret")
        self.assertEqual(str(err2), "Blocked by the provider's content safety policy — revise the prompt and retry.")

    async def test_generate_audits_and_retries_on_content_policy_violation(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        payload = _png_bytes((40, 80, 120))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(
                side_effect=[
                    BadRequestError("litellm.ContentPolicyViolationError: Request blocked by the model's content safety policy."),
                    {"data": [{"b64_json": base64.b64encode(payload).decode()}]},
                ]
            ),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(
                return_value={"choices": [{"message": {"content": "```text\nSFW tasteful commercial editorial portrait\n```"}}]}
            ),
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Overly suggestive portrait prompt",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        fake_litellm.acompletion.assert_awaited_once()
        self.assertEqual(fake_litellm.aimage_generation.await_count, 2)
        self.assertEqual(
            fake_litellm.aimage_generation.await_args_list[1].kwargs["prompt"],
            "SFW tasteful commercial editorial portrait",
        )

    async def test_generate_retries_upstream_rejected_with_minimal_params_and_safety_audit(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        img1 = Path(self.tmp.name) / "kol.png"
        img2 = Path(self.tmp.name) / "prod.png"
        img1.write_bytes(_png_bytes((200, 100, 100)))
        img2.write_bytes(_png_bytes((100, 100, 200)))
        payload = _png_bytes((10, 200, 100))
        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(),
            aimage_edit=AsyncMock(
                side_effect=[
                    BadRequestError("OpenAIException - Upstream rejected the request. Check the request format and parameters."),
                    BadRequestError("OpenAIException - Upstream rejected the request. Check the request format and parameters."),
                    {"data": [{"b64_json": base64.b64encode(payload).decode()}]},
                ]
            ),
            acompletion=AsyncMock(return_value={"choices": [{"message": {"content": "Audited SFW commercial prompt"}}]}),
        )
        sleep_mock = AsyncMock()
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch("app.provider.asyncio.sleep", new=sleep_mock),
        ):
            images = await self.client.generate(
                prompt="Original campaign prompt",
                image_paths=[img1, img2],
                image_labels=["KOL 1", "PRODUCT 1"],
                aspect="16:9",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(fake_litellm.aimage_edit.await_count, 3)
        self.assertEqual([c.args[0] for c in sleep_mock.await_args_list], [1.5, 3.0])

        call1 = fake_litellm.aimage_edit.await_args_list[0].kwargs
        call2 = fake_litellm.aimage_edit.await_args_list[1].kwargs
        call3 = fake_litellm.aimage_edit.await_args_list[2].kwargs
        self.assertIn("quality", call1)
        self.assertIn("output_format", call1)
        self.assertNotIn("quality", call2)
        self.assertNotIn("output_format", call2)
        self.assertEqual(call2["size"], "1536x1024")
        fake_litellm.acompletion.assert_awaited_once()
        self.assertIn("KOL 1", call3["prompt"])
        self.assertIn("PRODUCT 1", call3["prompt"])
        self.assertIn("Audited SFW commercial prompt", call3["prompt"])

    async def test_generate_stops_retrying_after_max_upstream_attempts(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        fake_litellm = SimpleNamespace(
            aimage_generation=AsyncMock(
                side_effect=BadRequestError("OpenAIException - Upstream rejected the request. Check the request format and parameters.")
            ),
            aimage_edit=AsyncMock(),
            acompletion=AsyncMock(return_value={"choices": [{"message": {"content": "Audited SFW prompt"}}]}),
        )
        sleep_mock = AsyncMock()
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch("app.provider.asyncio.sleep", new=sleep_mock),
            self.assertRaises(ProviderError) as ctx,
        ):
            await self.client.generate(
                prompt="Persistent upstream rejection",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertIn("Upstream rejected the request", str(ctx.exception))
        self.assertEqual(fake_litellm.aimage_generation.await_count, 3)
        self.assertEqual([c.args[0] for c in sleep_mock.await_args_list], [1.5, 3.0])

    def test_max_concurrency_save_load_and_clamping(self) -> None:
        self.assertEqual(load_provider_config().max_concurrency, 6)
        self.assertEqual(public_status()["maxConcurrency"], 6)
        self.assertEqual(save_provider_config({"maxConcurrency": 8}).max_concurrency, 8)
        self.assertEqual(save_provider_config({"maxConcurrency": 0}).max_concurrency, 1)
        self.assertEqual(save_provider_config({"maxConcurrency": 99}).max_concurrency, 12)

    async def test_image_and_text_semaphores_are_independent(self) -> None:
        import asyncio

        save_provider_config({"maxConcurrency": 1})
        img_started = asyncio.Event()
        release_img = asyncio.Event()
        payload = _png_bytes((10, 20, 30))

        async def _slow_gen(**_kwargs):
            img_started.set()
            await release_img.wait()
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        async def _fast_text(**_kwargs):
            return {"choices": [{"message": {"content": "Fast prompt"}}]}

        fake_litellm = SimpleNamespace(
            aimage_generation=_slow_gen,
            aimage_edit=AsyncMock(),
            acompletion=_fast_text,
        )
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            img_task = asyncio.create_task(
                self.client.generate(
                    prompt="slow image",
                    image_paths=[],
                    aspect="1:1",
                    size="1k",
                    quality="standard",
                    count=1,
                    transparent=False,
                )
            )
            await asyncio.wait_for(img_started.wait(), timeout=2.0)
            # Even with maxConcurrency=1 and 1 image request in-flight, enhance() completes without blocking.
            text_result = await asyncio.wait_for(self.client.enhance("hello", [], "system"), timeout=1.0)
            self.assertEqual(text_result, "Fast prompt")
            release_img.set()
            images = await asyncio.wait_for(img_task, timeout=2.0)
            self.assertEqual(images, [payload])

    def test_normalized_image_and_reference_sheet_cache_reuse(self) -> None:
        from app.provider import (
            _compose_reference_sheet,
            _compose_reference_sheet_cached,
            _normalized_image,
            _normalized_image_cached,
        )

        p1 = Path(self.tmp.name) / "cache_a.png"
        p2 = Path(self.tmp.name) / "cache_b.png"
        p1.write_bytes(_png_bytes((200, 10, 10)))
        p2.write_bytes(_png_bytes((10, 10, 200)))

        _normalized_image_cached.cache_clear()
        _compose_reference_sheet_cached.cache_clear()

        first_norm = _normalized_image(p1, True)
        second_norm = _normalized_image(p1, True)
        self.assertEqual(first_norm, second_norm)
        self.assertEqual(_normalized_image_cached.cache_info().hits, 1)

        first_sheet = _compose_reference_sheet([("KOL 1", p1), ("PRODUCT 1", p2)])
        second_sheet = _compose_reference_sheet([("KOL 1", p1), ("PRODUCT 1", p2)])
        self.assertEqual(first_sheet, second_sheet)
        self.assertEqual(_compose_reference_sheet_cached.cache_info().hits, 1)

    def test_parse_anthropic_sse_and_vision_downscale(self) -> None:
        from app.provider import MAX_INPUT_EDGE, MAX_VISION_EDGE, _normalized_image, _parse_anthropic_sse

        sse_stream = "\n".join(
            [
                "event: message_start",
                'data: {"type":"message_start","message":{"id":"m1"}}',
                "event: content_block_delta",
                'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"<prompt>"}}',
                "event: content_block_delta",
                'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hello world</prompt>"}}',
                "event: message_stop",
                'data: {"type":"message_stop"}',
            ]
        )
        self.assertEqual(_parse_anthropic_sse(sse_stream), "<prompt>Hello world</prompt>")

        plain_json = json.dumps({"content": [{"type": "text", "text": "Plain JSON OK"}]})
        self.assertEqual(_parse_anthropic_sse(plain_json), "Plain JSON OK")

        err_sse = 'event: error\ndata: {"type":"error","error":{"message":"overloaded sk-secret"}}\n'
        with self.assertRaises(ProviderError) as ctx:
            _parse_anthropic_sse(err_sse, "sk-secret")
        self.assertIn("overloaded ***", str(ctx.exception))
        self.assertNotIn("sk-secret", str(ctx.exception))

        big = Path(self.tmp.name) / "big.png"
        big.write_bytes(_png_bytes((50, 80, 120), size=(1600, 1200)))
        vis_bytes, _ = _normalized_image(big, True, max_edge=MAX_VISION_EDGE)
        full_bytes, _ = _normalized_image(big, True, max_edge=MAX_INPUT_EDGE)
        with Image.open(io.BytesIO(vis_bytes)) as vim:
            self.assertLessEqual(max(vim.size), MAX_VISION_EDGE)
        with Image.open(io.BytesIO(fim_bytes := full_bytes)) as fim:
            self.assertEqual(fim.size, (1600, 1200))
        self.assertTrue(fim_bytes)

    def test_two_endpoint_config_routing_and_copy_key_from(self) -> None:
        from app.provider import build_litellm_kwargs, classify_models, load_provider_config, public_status

        classified = classify_models(["gpt-4o-mini", "gpt-image-2", "Speakvela/ElevenLabs-TTS-5K-Character"])
        self.assertNotIn("ttsModels", classified)
        self.assertEqual(classified["imageModels"], ["gpt-image-2"])
        self.assertEqual(classified["textModels"], ["gpt-4o-mini"])

        save_provider_config(
            {
                "llm": {
                    "providerMode": "custom_openai",
                    "apiBase": "https://llm.example.com/v1",
                    "apiKey": "sk-llm-secret-1111",
                    "model": "claude-haiku-5-5",
                },
                "image": {
                    "providerMode": "custom_openai",
                    "apiBase": "https://img.example.com/v1",
                    "apiKey": "sk-img-secret-2222",
                    "model": "gpt-image-2",
                    "editModel": "",
                    "maxConcurrency": 4,
                },
            }
        )
        cfg = load_provider_config()
        llm_kw = build_litellm_kwargs(cfg, cfg.text_model, kind="llm")
        img_kw = build_litellm_kwargs(cfg, cfg.image_model, kind="image")
        self.assertEqual(llm_kw["api_base"], "https://llm.example.com/v1")
        self.assertEqual(llm_kw["api_key"], "sk-llm-secret-1111")
        self.assertEqual(img_kw["api_base"], "https://img.example.com/v1")
        self.assertEqual(img_kw["api_key"], "sk-img-secret-2222")

        # Server-side copyKeyFrom copies saved LLM key to image without exposing raw secrets.
        save_provider_config({"image": {"copyKeyFrom": "llm"}})
        cfg2 = load_provider_config()
        self.assertEqual(cfg2.api_key, "sk-llm-secret-1111")
        pub = public_status(cfg2)
        pub_json = json.dumps(pub)
        self.assertNotIn("sk-llm-secret-1111", pub_json)
        self.assertEqual(set(pub["endpoints"].keys()), {"llm", "image", "video"})
        self.assertEqual(pub["endpoints"]["llm"]["apiKeyPreview"], "sk-•••1111")
        self.assertEqual(pub["endpoints"]["image"]["apiKeyPreview"], "sk-•••1111")

    def test_image_fallback_model_round_trip(self) -> None:
        save_provider_config(
            {
                "image": {
                    "model": "gpt-image-2",
                    "fallbackModel": "gpt-image-2.6",
                }
            }
        )
        cfg = load_provider_config()
        self.assertEqual(cfg.image_fallback_model, "gpt-image-2.6")
        pub = public_status(cfg)
        self.assertEqual(pub["imageFallbackModel"], "gpt-image-2.6")
        self.assertEqual(pub["endpoints"]["image"]["fallbackModel"], "gpt-image-2.6")

        # Legacy flat patch updates both flat and structured keys.
        save_provider_config({"imageFallbackModel": "gpt-image-2.5-flare"})
        cfg2 = load_provider_config()
        self.assertEqual(cfg2.image_fallback_model, "gpt-image-2.5-flare")
        pub2 = public_status(cfg2)
        self.assertEqual(pub2["imageFallbackModel"], "gpt-image-2.5-flare")
        self.assertEqual(pub2["endpoints"]["image"]["fallbackModel"], "gpt-image-2.5-flare")

        # Clearing fallback via empty string clears both.
        save_provider_config({"image": {"fallbackModel": ""}})
        cfg3 = load_provider_config()
        self.assertEqual(cfg3.image_fallback_model, "")

    async def test_generate_falls_back_on_primary_failure_and_skips_auth_error(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        class AuthenticationError(Exception):
            status_code = 401

        payload = _png_bytes((40, 180, 90))
        save_provider_config(
            {
                "imageModel": "gpt-image-2",
                "imageEditModel": "",
                "imageFallbackModel": "gpt-image-2.6",
            }
        )

        # 1) Primary fails with BadRequestError -> falls back to gpt-image-2.6 and returns PNG bytes.
        called_models: list[str] = []

        async def _fail_primary(**kwargs):
            called_models.append(kwargs["model"])
            if kwargs["model"] == "gpt-image-2":
                raise BadRequestError("model error")
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        fake_litellm = SimpleNamespace(aimage_generation=_fail_primary, aimage_edit=AsyncMock())
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="studio sneaker shot",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(called_models, ["gpt-image-2", "gpt-image-2.6"])

        # 2) AuthenticationError must NOT trigger fallback.
        auth_calls: list[str] = []

        async def _fail_auth(**kwargs):
            auth_calls.append(kwargs["model"])
            raise AuthenticationError("bad api key")

        fake_litellm_auth = SimpleNamespace(aimage_generation=_fail_auth, aimage_edit=AsyncMock())
        with patch("app.provider._import_litellm", return_value=fake_litellm_auth):
            with self.assertRaises(ProviderError) as auth_ctx:
                await self.client.generate(
                    prompt="studio sneaker shot",
                    image_paths=[],
                    aspect="1:1",
                    size="1k",
                    quality="standard",
                    count=1,
                    transparent=False,
                )
        self.assertFalse(auth_ctx.exception.allow_fallback)
        self.assertEqual(auth_calls, ["gpt-image-2"])

        # 3) Empty or identical fallback raises primary error without extra call.
        for fb in ("", "gpt-image-2"):
            save_provider_config({"image": {"fallbackModel": fb}})
            single_calls: list[str] = []

            async def _fail_single(calls: list[str] = single_calls, **kwargs):
                calls.append(kwargs["model"])
                raise BadRequestError("primary down")

            fake_single = SimpleNamespace(aimage_generation=_fail_single, aimage_edit=AsyncMock())
            with patch("app.provider._import_litellm", return_value=fake_single):
                with self.assertRaises(ProviderError) as single_ctx:
                    await self.client.generate(
                        prompt="studio sneaker shot",
                        image_paths=[],
                        aspect="1:1",
                        size="1k",
                        quality="standard",
                        count=1,
                        transparent=False,
                    )
            self.assertNotIn("fallback", str(single_ctx.exception))
            self.assertEqual(single_calls, ["gpt-image-2"])

        # 4) Both primary and fallback fail -> error mentions both.
        save_provider_config({"image": {"fallbackModel": "gpt-image-2.6"}})
        both_calls: list[str] = []

        async def _fail_both(**kwargs):
            both_calls.append(kwargs["model"])
            raise BadRequestError(f"{kwargs['model']} rejected")

        fake_both = SimpleNamespace(aimage_generation=_fail_both, aimage_edit=AsyncMock())
        with patch("app.provider._import_litellm", return_value=fake_both):
            with self.assertRaises(ProviderError) as both_ctx:
                await self.client.generate(
                    prompt="studio sneaker shot",
                    image_paths=[],
                    aspect="1:1",
                    size="1k",
                    quality="standard",
                    count=1,
                    transparent=False,
                )
        self.assertEqual(both_calls, ["gpt-image-2", "gpt-image-2.6"])
        self.assertIn("gpt-image-2 rejected", str(both_ctx.exception))
        self.assertIn("gpt-image-2.6 also failed", str(both_ctx.exception))

    async def test_generate_upstream_retry_drops_transparent_background(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        save_provider_config({"imageModel": "gpt-image-2", "imageFallbackModel": "", "textModel": ""})
        seen_kwargs: list[dict[str, object]] = []
        payload = _png_bytes((200, 90, 40))

        async def _upstream_then_ok(**kwargs):
            seen_kwargs.append(dict(kwargs))
            if len(seen_kwargs) < 3:
                raise BadRequestError("Upstream rejected the request. Check the request format and parameters.")
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        fake_litellm = SimpleNamespace(aimage_generation=_upstream_then_ok, aimage_edit=AsyncMock())
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch("app.provider.asyncio.sleep", new_callable=AsyncMock),
        ):
            images = await self.client.generate(
                prompt="isolated product sticker",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=True,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(len(seen_kwargs), 3)
        self.assertEqual(seen_kwargs[0].get("background"), "transparent")
        self.assertEqual(seen_kwargs[1].get("background"), "transparent")
        self.assertNotIn("quality", seen_kwargs[1])
        self.assertNotIn("background", seen_kwargs[2])

    async def test_generate_omits_background_when_not_transparent(self) -> None:
        save_provider_config({"imageModel": "gpt-image-2", "imageFallbackModel": "", "textModel": ""})
        seen_kwargs: list[dict[str, object]] = []
        payload = _png_bytes((20, 120, 220))

        async def _ok_gen(**kwargs):
            seen_kwargs.append(dict(kwargs))
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        fake_litellm = SimpleNamespace(aimage_generation=_ok_gen, aimage_edit=AsyncMock())
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="minimal product photo",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(len(seen_kwargs), 1)
        self.assertNotIn("background", seen_kwargs[0])

    async def test_generate_uses_current_image_edit_legend(self) -> None:
        save_provider_config({"imageModel": "gpt-image-2", "imageEditModel": "", "imageFallbackModel": ""})
        p = Path(self.tmp.name) / "current.png"
        p.write_bytes(_png_bytes((120, 120, 120)))
        seen_prompt: list[str] = []
        payload = _png_bytes((20, 180, 90))

        async def _ok_edit(**kwargs):
            seen_prompt.append(str(kwargs["prompt"]))
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        fake_litellm = SimpleNamespace(aimage_generation=AsyncMock(), aimage_edit=_ok_edit)
        with patch("app.provider._import_litellm", return_value=fake_litellm):
            images = await self.client.generate(
                prompt="Fix the typo on the logo",
                image_paths=[p],
                image_labels=["CURRENT IMAGE"],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=False,
            )
        self.assertEqual(images, [payload])
        self.assertEqual(len(seen_prompt), 1)
        self.assertIn("Editing CURRENT IMAGE.", seen_prompt[0])
        self.assertIn("apply ONLY the user's requested changes", seen_prompt[0])
        self.assertNotIn("KOL", seen_prompt[0])

    async def test_fast_failover_skips_safety_rewrite_on_primary(self) -> None:
        class BadRequestError(Exception):
            status_code = 400

        save_provider_config({"imageModel": "gpt-image-2", "imageFallbackModel": "gpt-image-2.6", "textModel": "claude-haiku-5-5"})
        calls: list[tuple[str, bool]] = []
        payload = _png_bytes((90, 200, 120))

        async def _primary_upstream_then_fallback(**kwargs):
            calls.append((str(kwargs["model"]), "background" in kwargs))
            if kwargs["model"] == "gpt-image-2":
                raise BadRequestError("Upstream rejected the request. Check the request format and parameters.")
            return {"data": [{"b64_json": base64.b64encode(payload).decode()}]}

        mock_audit = AsyncMock(return_value="rewritten")
        fake_litellm = SimpleNamespace(aimage_generation=_primary_upstream_then_fallback, aimage_edit=AsyncMock())
        with (
            patch("app.provider._import_litellm", return_value=fake_litellm),
            patch.object(self.client, "_audit_prompt_for_safety", new=mock_audit),
            patch("app.provider.asyncio.sleep", new_callable=AsyncMock),
        ):
            images = await self.client.generate(
                prompt="luxury shoe campaign",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="standard",
                count=1,
                transparent=True,
            )
        self.assertEqual(images, [payload])
        # Primary tries twice (full params -> minimal no-background), 0 LLM rewrites, then immediate fallback.
        self.assertEqual(calls, [("gpt-image-2", True), ("gpt-image-2", False), ("gpt-image-2.6", True)])
        mock_audit.assert_not_awaited()

    async def test_video_generation_submit_query_cancel_and_redirect_download(self) -> None:
        save_provider_config(
            {
                "video": {
                    "apiBase": "https://api.xah.io/v2",
                    "apiKey": "sk-xah-test-secret",
                    "model": "darlack13/Veo-3.1-Lite-720p-8s",
                }
            }
        )

        class _FakeResp:
            def __init__(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
                self.status = status
                self._body = body
                self.headers = headers or {}
                self.content = self

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def read(self) -> bytes:
                return self._body

            async def iter_chunked(self, _size: int):
                if self._body:
                    yield self._body

        recorded_calls: list[tuple[str, str, dict[str, str], object]] = []

        class _FakeSession:
            def post(self, url: str, headers=None, json=None, **_kw):
                recorded_calls.append(("POST", url, dict(headers or {}), json))
                return _FakeResp(200, b'{"task_id":"vid_abc","status":"queued"}')

            def get(self, url: str, headers=None, **_kw):
                recorded_calls.append(("GET", url, dict(headers or {}), None))
                if "/query/video_generation/vid_abc" in url:
                    return _FakeResp(200, b'{"id":"vid_abc","status":"succeeded","video_url":"https://api.xah.io/files/vid_abc.mp4"}')
                if url == "https://api.xah.io/files/vid_abc.mp4":
                    return _FakeResp(302, b"", {"Location": "https://cdn.other.example/vid_abc.mp4"})
                return _FakeResp(200, b"fake-mp4-bytes")

            def delete(self, url: str, headers=None, **_kw):
                recorded_calls.append(("DELETE", url, dict(headers or {}), None))
                return _FakeResp(200, b'{"ok":true}')

            async def close(self) -> None:
                pass

        self.client._session = _FakeSession()  # type: ignore[assignment]
        sub = await self.client.submit_video_generation(prompt="A mountain sunrise", duration=8, ratio="16:9")
        self.assertEqual(sub["remoteJobId"], "vid_abc")
        self.assertEqual(sub["status"], "queued")
        self.assertEqual(recorded_calls[0][1], "https://api.xah.io/v2/video_generation")
        self.assertEqual(
            recorded_calls[0][3],
            {
                "model": "darlack13/Veo-3.1-Lite-720p-8s",
                "content": [{"type": "text", "text": "A mountain sunrise"}],
                "duration": 8,
                "ratio": "16:9",
            },
        )

        polled = await self.client.query_video_generation("vid_abc")
        self.assertEqual(polled["status"], "succeeded")
        self.assertEqual(polled["videoUrl"], "https://api.xah.io/files/vid_abc.mp4")

        dest = Path(self.tmp.name) / "video.mp4"
        await self.client.download_video_to_path("https://api.xah.io/files/vid_abc.mp4", dest)
        self.assertEqual(dest.read_bytes(), b"fake-mp4-bytes")
        # Redirected cross-host request MUST NOT leak Authorization header!
        same_host_headers = recorded_calls[2][2]
        cross_host_headers = recorded_calls[3][2]
        self.assertIn("Authorization", same_host_headers)
        self.assertNotIn("Authorization", cross_host_headers)

        canceled = await self.client.cancel_video_generation("vid_abc")
        self.assertTrue(canceled)
        self.assertEqual(recorded_calls[4][0], "DELETE")
        self.assertEqual(recorded_calls[4][1], "https://api.xah.io/v2/video_generation/vid_abc")

    async def test_video_generation_v1_to_v2_fallback_and_task_content_url(self) -> None:
        save_provider_config(
            {
                "video": {
                    "apiBase": "https://api.xah.io/v1",
                    "apiKey": "sk-xah-test-secret",
                    "model": "darlack13/Veo-3.1-Lite-720p-8s",
                }
            }
        )

        class _FakeResp:
            def __init__(self, status: int, body: bytes = b"") -> None:
                self.status = status
                self._body = body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def read(self) -> bytes:
                return self._body

        recorded: list[tuple[str, str]] = []

        class _FakeSession:
            def post(self, url: str, **_kw):
                recorded.append(("POST", url))
                if url == "https://api.xah.io/v1/video_generation":
                    return _FakeResp(404, b'{"error":{"message":"The endpoint is not available.","type":"not_found_error"}}')
                return _FakeResp(
                    200,
                    b'{"base_resp":{"status_code":0,"status_msg":"success"},"task":{"task_id":"job_fallback_1","status":"queued"}}',
                )

            def get(self, url: str, **_kw):
                recorded.append(("GET", url))
                return _FakeResp(
                    200,
                    b'{"base_resp":{"status_code":0,"status_msg":"success"},"task":{"task_id":"job_fallback_1","status":"succeeded"}}',
                )

            async def close(self) -> None:
                pass

        self.client._session = _FakeSession()  # type: ignore[assignment]
        sub = await self.client.submit_video_generation(prompt="A calm lake", duration=8, ratio="16:9")
        self.assertEqual(sub["remoteJobId"], "job_fallback_1")
        self.assertEqual(sub["providerBase"], "https://api.xah.io/v2")
        self.assertEqual(
            recorded[:2],
            [
                ("POST", "https://api.xah.io/v1/video_generation"),
                ("POST", "https://api.xah.io/v2/video_generation"),
            ],
        )

        polled = await self.client.query_video_generation("job_fallback_1", api_base_override=sub["providerBase"])
        self.assertEqual(polled["status"], "succeeded")
        self.assertEqual(polled["videoUrl"], "https://api.xah.io/v2/video_generation/job_fallback_1/content")

    async def test_video_generation_400_retries_compacted_prompt_and_fixed_duration(self) -> None:
        save_provider_config(
            {
                "video": {
                    "apiBase": "https://api.xah.io/v2",
                    "apiKey": "sk-xah-test-secret",
                    "model": "darlack13/Veo-3.1-Lite-720p-8s",
                }
            }
        )

        class _FakeResp:
            def __init__(self, status: int, body: bytes = b"") -> None:
                self.status = status
                self._body = body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def read(self) -> bytes:
                return self._body

        sent_payloads: list[dict[str, object]] = []

        class _RetrySuccessSession:
            def post(self, _url: str, json=None, **_kw):
                sent_payloads.append(dict(json or {}))
                if len(sent_payloads) == 1:
                    return _FakeResp(400, b'{"error":{"message":"The video request is invalid."}}')
                return _FakeResp(
                    200,
                    b'{"base_resp":{"status_code":0,"status_msg":"success"},"task":{"task_id":"job_ok_400","status":"queued"}}',
                )

            async def close(self) -> None:
                pass

        long_prompt = " ".join(f"Shot {i} follows a fashion model under warm gallery light." for i in range(130))
        self.assertGreater(len(long_prompt), 7000)

        self.client._session = _RetrySuccessSession()  # type: ignore[assignment]
        sub = await self.client.submit_video_generation(prompt=long_prompt, duration=5, ratio="9:16")
        self.assertEqual(sub["remoteJobId"], "job_ok_400")
        self.assertEqual(len(sent_payloads), 2)
        second = sent_payloads[1]
        self.assertEqual(second["duration"], 8)
        second_content = second["content"]
        assert isinstance(second_content, list)
        self.assertLessEqual(len(second_content[0]["text"]), 3600)

        class _Always400Session:
            def post(self, _url: str, **_kw):
                return _FakeResp(400, b'{"error":{"message":"The video request is invalid."}}')

            async def close(self) -> None:
                pass

        self.client._session = _Always400Session()  # type: ignore[assignment]
        with self.assertRaises(ProviderError) as ctx:
            await self.client.submit_video_generation(prompt=long_prompt, duration=8, ratio="9:16")
        msg = str(ctx.exception)
        self.assertIn("model=darlack13/Veo-3.1-Lite-720p-8s", msg)
        self.assertIn("ratio=9:16", msg)
        self.assertIn("duration=8s", msg)
        self.assertIn("prompt=", msg)


if __name__ == "__main__":
    unittest.main()
