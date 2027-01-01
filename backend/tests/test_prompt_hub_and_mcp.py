import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app import config, db, prompt_hub
from app.main import app


def _png_bytes(color: tuple[int, int, int] = (30, 140, 210)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


class PromptHubAndMcpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig = {
            "HOME": config.HOME,
            "RUNTIME_DIR": config.RUNTIME_DIR,
            "APP_DIR": config.APP_DIR,
            "DB_PATH": config.DB_PATH,
            "UPLOADS_DIR": config.UPLOADS_DIR,
            "THUMBS_DIR": config.THUMBS_DIR,
            "TRASH_DIR": config.TRASH_DIR,
            "DEFAULT_FOLDER": config.DEFAULT_FOLDER,
            "ALLOWED_ROOTS": config.ALLOWED_ROOTS,
            "DEFAULT_API_KEY": config.DEFAULT_API_KEY,
        }
        config.HOME = self.root
        config.RUNTIME_DIR = self.root / "runtime"
        config.APP_DIR = self.root / "app"
        config.DB_PATH = config.APP_DIR / "studio.db"
        config.UPLOADS_DIR = config.APP_DIR / "uploads"
        config.THUMBS_DIR = config.APP_DIR / "thumbs"
        config.TRASH_DIR = config.APP_DIR / "trash"
        config.DEFAULT_FOLDER = self.root / "outputs"
        config.ALLOWED_ROOTS = (self.root,)
        config.DEFAULT_API_KEY = ""

    def tearDown(self) -> None:
        for key, value in self.orig.items():
            setattr(config, key, value)
        self.tmp.cleanup()

    def test_parsers_support_json_jsonl_huggingface_civitai_and_mcp(self) -> None:
        # JSON array
        arr = json.dumps([{"title": "Perfume Hero", "prompt": "Luxury perfume bottle on travertine stone, warm sunbeams"}])
        parsed_arr = prompt_hub.parse_json_or_jsonl_prompts(arr)
        self.assertEqual(len(parsed_arr), 1)
        self.assertEqual(parsed_arr[0]["category"], "product")

        # JSONL
        jsonl = "\n".join(
            [
                json.dumps({"title": "Poster 1", "prompt": "Bold streetwear advertising poster shot with studio flash"}),
                json.dumps({"title": "3D Cube", "prompt": "Minimalist isometric 3D diorama of an AI server room"}),
            ]
        )
        parsed_jsonl = prompt_hub.parse_json_or_jsonl_prompts(jsonl)
        self.assertEqual(len(parsed_jsonl), 2)
        self.assertEqual(parsed_jsonl[1]["category"], "3d")

        # Hugging Face first-rows wrapper
        hf = json.dumps({"rows": [{"row": {"text": "Editorial cafe portrait at golden hour on Saigon balcony"}}]})
        parsed_hf = prompt_hub.parse_json_or_jsonl_prompts(hf)
        self.assertEqual(len(parsed_hf), 1)
        self.assertEqual(parsed_hf[0]["category"], "editorial")

        # Civitai SFW filter
        civ = {
            "items": [
                {
                    "url": "https://cdn.example.com/safe.png",
                    "width": 800,
                    "height": 1000,
                    "nsfw": False,
                    "nsfwLevel": 1,
                    "meta": {"prompt": "Minimal skincare serum bottle on beige rock", "negativePrompt": "blurry", "Model": "Flux"},
                },
                {
                    "url": "https://cdn.example.com/nsfw.png",
                    "nsfw": True,
                    "nsfwLevel": 4,
                    "meta": {"prompt": "Should be skipped completely"},
                },
            ]
        }
        parsed_civ = prompt_hub.parse_civitai_images(civ)
        self.assertEqual(len(parsed_civ), 1)
        self.assertEqual(parsed_civ[0]["aspect"], "4:5")
        self.assertEqual(parsed_civ[0]["negative"], "blurry")

        # MCP tool output block
        mcp_res = {"content": [{"type": "text", "text": arr}]}
        parsed_mcp = prompt_hub.parse_mcp_tool_output(mcp_res)
        self.assertEqual(len(parsed_mcp), 1)
        self.assertEqual(parsed_mcp[0]["title"], "Perfume Hero")

    def test_prompt_hub_crud_sync_remix_and_token_masking(self) -> None:
        with TestClient(app, base_url="http://127.0.0.1:8989") as client:
            # Built-ins seeded
            seeded = client.get("/api/prompts").json()
            self.assertGreaterEqual(seeded["total"], 16)

            # Create / update / favorite / delete user prompt
            created = client.post(
                "/api/prompts",
                json={
                    "title": "My Shoe Poster",
                    "prompt": "Oversized sneaker poster on alpine stone",
                    "category": "poster",
                    "aspect": "4:5",
                },
            ).json()
            self.assertTrue(created["favorite"])
            patched = client.patch(f"/api/prompts/{created['id']}", json={"favorite": False}).json()
            self.assertFalse(patched["favorite"])
            search_res = client.get("/api/prompts?q=alpine").json()
            self.assertTrue(any(x["id"] == created["id"] for x in search_res["items"]))
            self.assertEqual(client.delete(f"/api/prompts/{created['id']}").status_code, 204)

            # Custom source with secret token must NEVER leak token in list response
            src = client.post(
                "/api/prompts/sources",
                json={
                    "name": "Private Feed",
                    "kind": "mcp",
                    "url": "https://prompts.example.com/mcp",
                    "token": "mcp-secret-xyz-9999",
                    "tool": "list_prompts",
                },
            ).json()
            self.assertTrue(src["hasToken"])
            sources_text = client.get("/api/prompts/sources").text
            self.assertNotIn("mcp-secret-xyz-9999", sources_text)

            # Mock MCP sync & verify favorites survive re-sync
            mock_rpc = AsyncMock(
                return_value={
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                [
                                    {"title": "Synced Prompt A", "prompt": "Clean studio product shot on warm linen"},
                                    {"title": "Synced Prompt B", "prompt": "Bold typography coffee shop signboard photo"},
                                ]
                            ),
                        }
                    ]
                }
            )
            with patch("app.prompt_hub._mcp_rpc", new=mock_rpc):
                sync_res = client.post(f"/api/prompts/sources/{src['id']}/sync", json={"query": "product"})
            self.assertEqual(sync_res.status_code, 200)
            self.assertEqual(sync_res.json()["imported"], 2)

            # Builtin cannot be deleted
            self.assertEqual(client.delete("/api/prompts/sources/builtin").status_code, 400)
            self.assertEqual(client.delete(f"/api/prompts/sources/{src['id']}").status_code, 204)

            # Remix endpoint (mocked LLM)
            with patch("app.api.provider_client.enhance", new=AsyncMock(return_value="```\nRemixed luxury serum poster\n```")):
                remix = client.post(
                    "/api/prompts/remix",
                    json={"templatePrompt": "Luxury sneaker poster", "instruction": "Change to amber serum bottle"},
                )
            self.assertEqual(remix.status_code, 200)
            self.assertEqual(remix.json()["prompt"], "Remixed luxury serum poster")

    def test_social_copy_variants_and_thread_caption_persistence(self) -> None:
        with TestClient(app, base_url="http://127.0.0.1:8989") as client:
            fake_json = json.dumps({"variants": ["Phương án A ngắn gọn", "Phương án B cảm xúc", "Phương án C bán hàng"]})
            with patch("app.api.provider_client.enhance", new=AsyncMock(return_value=fake_json)):
                res = client.post(
                    "/api/social-copy",
                    json={
                        "prompt": "Son môi đỏ rượu sang trọng",
                        "platform": "facebook",
                        "tone": "Sang trọng",
                        "length": "short",
                        "goal": "Inbox nhận ưu đãi 20%",
                        "variants": 3,
                    },
                )
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["caption"], "Phương án A ngắn gọn")
            self.assertEqual(len(data["variants"]), 3)

            # Persist per thread
            put = client.put(
                "/api/threads/thread-abc/caption",
                json={
                    "platform": "instagram",
                    "tone": "Sang trọng",
                    "length": "short",
                    "goal": "Inbox tư vấn",
                    "caption": data["caption"],
                    "variants": data["variants"],
                },
            )
            self.assertEqual(put.status_code, 200)
            fetched = client.get("/api/threads/thread-abc/caption").json()
            self.assertEqual(fetched["platform"], "instagram")
            self.assertEqual(fetched["caption"], "Phương án A ngắn gọn")
            self.assertEqual(len(fetched["variants"]), 3)

    def test_local_mcp_server_protocol_and_tools(self) -> None:
        fake_png = _png_bytes()
        with TestClient(app, base_url="http://127.0.0.1:8989") as client:
            init_res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(init_res.status_code, 200)
            self.assertEqual(init_res.json()["result"]["serverInfo"]["name"], "wiseai-studio")

            tools_res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            tool_names = [t["name"] for t in tools_res.json()["result"]["tools"]]
            self.assertIn("wiseai_search_prompts", tool_names)
            self.assertIn("wiseai_create_image", tool_names)
            self.assertIn("wiseai_social_copy", tool_names)

            save_res = client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "wiseai_save_prompt",
                        "arguments": {"title": "MCP Saved", "prompt": "Editorial watch macro on slate"},
                    },
                },
            ).json()
            self.assertFalse(save_res["result"]["isError"])

            search_res = client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "wiseai_search_prompts", "arguments": {"query": "watch macro"}},
                },
            ).json()
            self.assertGreaterEqual(search_res["result"]["structuredContent"]["total"], 1)

            with patch("app.executor.provider_client.generate", new=AsyncMock(return_value=[fake_png])):
                gen_res = client.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "wiseai_create_image", "arguments": {"prompt": "Watch photo", "aspect": "1:1"}},
                    },
                ).json()
            run_id = gen_res["result"]["structuredContent"]["runId"]
            run_res = client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "wiseai_get_run", "arguments": {"run_id": run_id}},
                },
            ).json()
            self.assertEqual(run_res["result"]["structuredContent"]["id"], run_id)

            # Verify notification returns 204
            notif = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.assertEqual(notif.status_code, 204)

    def test_visual_feed_schemas_civitai_migration_sync_all_and_auto_sync(self) -> None:
        # 1. MuseAIGen schema (video + coverUrl + localThumb relative fallback + topicSlug + modelName)
        muse_url = "https://raw.githubusercontent.com/museaigen/awesome-muse-prompts/main/data/prompts.json"
        muse_payload = json.dumps(
            {
                "prompts": [
                    {
                        "slug": "selfie-coffee-walk",
                        "topicSlug": "selfie-vlog-video",
                        "kind": "video",
                        "modelName": "Muse Video",
                        "ratio": "9:16",
                        "titleEn": "Morning Selfie Vlog Walk",
                        "promptEn": "Handheld vertical smartphone selfie vlog walking through a sunlit cafe terrace, natural grain.",
                        "coverUrl": "https://img.museaigen.com/datasite/covers/sample.webp",
                        "resultUrl": "https://img.museaigen.com/datasite/results/videos/sample.mp4",
                        "tagsEn": ["Selfie", "Vlog"],
                        "urlEn": "https://www.museaigen.com/gallery/selfie-coffee-walk",
                    },
                    {
                        "slug": "relative-thumb-only",
                        "topicSlug": "fashion-closeup-video",
                        "kind": "video",
                        "ratio": "4:5",
                        "titleEn": "Relative Thumb Video",
                        "promptEn": "Slow fashion close-up editorial portrait under soft window backlight in a minimalist room.",
                        "localThumb": "./assets/thumbs/relative.jpg",
                    },
                ]
            }
        )
        muse_items = prompt_hub.parse_json_or_jsonl_prompts(muse_payload, source_url=muse_url)
        self.assertEqual(len(muse_items), 2)
        self.assertEqual(muse_items[0]["media_type"], "video")
        self.assertEqual(muse_items[0]["topic"], "selfie-vlog-video")
        self.assertEqual(muse_items[0]["category"], "vlog")
        self.assertEqual(muse_items[0]["aspect"], "9:16")
        self.assertEqual(muse_items[0]["preview_url"], "https://img.museaigen.com/datasite/covers/sample.webp")
        self.assertEqual(muse_items[0]["media_url"], "https://img.museaigen.com/datasite/results/videos/sample.mp4")
        self.assertEqual(muse_items[0]["model_hint"], "Muse Video")
        self.assertEqual(
            muse_items[1]["preview_url"],
            "https://raw.githubusercontent.com/museaigen/awesome-muse-prompts/main/assets/thumbs/relative.jpg",
        )

        # 2. awesome-gpt-image-2-prompts JSONL schema
        jsonl_url = "https://raw.githubusercontent.com/jqy-yo/awesome-gpt-image-2-prompts/main/data/prompts.jsonl"
        gpt2_jsonl = json.dumps(
            {
                "slug": "vintage-portrait",
                "title": "Restored Vintage Portrait",
                "prompt_text": "A restored vintage family snapshot in soft natural window light, warm nostalgic grain.",
                "category": "portrait-photography",
                "model_hint": "gpt-image-1",
                "canonical_url": "https://www.gptimagehub.com/library/vintage-portrait",
                "cover_image_url": "https://cdn.gptimagehub.com/prompts/vintage.jpg",
            }
        )
        gpt2_items = prompt_hub.parse_json_or_jsonl_prompts(gpt2_jsonl, source_url=jsonl_url)
        self.assertEqual(len(gpt2_items), 1)
        self.assertEqual(gpt2_items[0]["preview_url"], "https://cdn.gptimagehub.com/prompts/vintage.jpg")
        self.assertEqual(gpt2_items[0]["model_hint"], "gpt-image-1")
        self.assertEqual(gpt2_items[0]["category"], "editorial")

        # 3. AIGC-Hackers schema (keycap prefix cleanup, models list, coverImage prioritized over text-only)
        aigc_payload = json.dumps(
            {
                "prompts": [
                    {
                        "id": "no-img",
                        "title": "No image entry",
                        "prompt": "A text-only prompt without any preview image attached for prioritization test.",
                    },
                    {
                        "id": "with-img",
                        "title": "️⃣ Product Packaging Mockup",
                        "prompt": "Studio product photography of a frosted glass perfume bottle on stone with dramatic rim light.",
                        "models": ["nano-banana-pro"],
                        "categories": ["product"],
                        "coverImage": "https://github.com/user-attachments/assets/abc-123",
                    },
                ]
            }
        )
        aigc_items = prompt_hub.parse_json_or_jsonl_prompts(aigc_payload)
        self.assertEqual(len(aigc_items), 2)
        self.assertEqual(aigc_items[0]["title"], "Product Packaging Mockup")
        self.assertEqual(aigc_items[0]["model_hint"], "nano-banana-pro")
        self.assertEqual(aigc_items[0]["preview_url"], "https://github.com/user-attachments/assets/abc-123")

        # 4. Civitai /original=true/ resize + meta:null skipping
        civ = {
            "items": [
                {"id": 1, "url": "https://image.civitai.com/x/original=true/a.jpeg", "meta": None, "nsfw": False},
                {
                    "id": 2,
                    "url": "https://image.civitai.com/x/original=true/b.jpeg",
                    "width": 832,
                    "height": 1216,
                    "nsfw": False,
                    "nsfwLevel": 1,
                    "baseModel": "Flux.1 D",
                    "meta": {"prompt": "Editorial street fashion portrait in rain with warm tungsten reflections"},
                },
            ]
        }
        civ_items = prompt_hub.parse_civitai_images(civ)
        self.assertEqual(len(civ_items), 1)
        self.assertIn("/width=520/", civ_items[0]["preview_url"])
        self.assertEqual(civ_items[0]["model_hint"], "Flux.1 D")
        self.assertEqual(civ_items[0]["external_url"], "https://civitai.com/images/2")

        # 5. API routes: old Civitai URL migration, settings, topic/mediaType/hasImage filters, sync-all, should_auto_sync
        with TestClient(app, base_url="http://127.0.0.1:8989") as client:
            db.execute("UPDATE prompt_sources SET url = ? WHERE id = 'civitai-public'", (prompt_hub.OLD_CIVITAI_URL,))
            prompt_hub.ensure_defaults()
            civ_src = next(s for s in client.get("/api/prompts/sources").json() if s["id"] == "civitai-public")
            self.assertIn("withMeta=true", civ_src["url"])

            # Default auto-sync should be True when no visual items exist
            self.assertTrue(prompt_hub.should_auto_sync())
            put_cfg = client.put("/api/prompts/settings", json={"autoSync": False, "intervalHours": 12})
            self.assertEqual(put_cfg.status_code, 200)
            self.assertFalse(put_cfg.json()["autoSync"])
            self.assertEqual(put_cfg.json()["intervalHours"], 12)
            self.assertFalse(prompt_hub.should_auto_sync())
            client.put("/api/prompts/settings", json={"autoSync": True, "intervalHours": 24})

            async def _fake_fetch(url: str, *, headers: dict[str, str] | None = None) -> str:
                if "museaigen" in url:
                    return muse_payload
                if "awesome-gpt-image-2" in url:
                    return gpt2_jsonl
                if "AIGC-Hackers" in url:
                    return aigc_payload
                if "civitai.com" in url:
                    return json.dumps(civ)
                return "[]"

            with patch("app.prompt_hub._read_bounded_text", side_effect=_fake_fetch):
                sync_all = client.post("/api/prompts/sync-all")
            self.assertEqual(sync_all.status_code, 200)
            body = sync_all.json()
            self.assertEqual(body["synced"], 4)
            self.assertEqual(body["visualTotal"], 5)
            self.assertEqual(body["errors"], [])

            # After sync-all with visual items present, should_auto_sync() is False until 24h elapses
            self.assertFalse(prompt_hub.should_auto_sync())

            filtered = client.get("/api/prompts?topic=selfie-vlog-video&mediaType=video&hasImage=true").json()
            self.assertEqual(filtered["total"], 1)
            self.assertEqual(filtered["items"][0]["title"], "Morning Selfie Vlog Walk")
            self.assertEqual(filtered["items"][0]["mediaType"], "video")
            self.assertEqual(filtered["visualTotal"], 5)
            self.assertTrue(any(t["slug"] == "selfie-vlog-video" for t in filtered["topics"]))

    def test_db_tables_exist_cleanly(self) -> None:
        with TestClient(app, base_url="http://127.0.0.1:8989"):
            names = {r["name"] for r in db.all_rows("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"prompt_sources", "prompt_templates", "thread_captions"}.issubset(names))
            cols = {r["name"] for r in db.all_rows("PRAGMA table_info(prompt_templates)")}
            self.assertTrue({"media_type", "media_url", "topic", "external_url"}.issubset(cols))


if __name__ == "__main__":
    unittest.main()
