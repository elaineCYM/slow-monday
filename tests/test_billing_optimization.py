"""Automated tests to verify zero-waste Gemini token & API billing behavior."""

import json
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as slow_app  # noqa: E402
import gemini_service  # noqa: E402


class BillingOptimizationTests(unittest.TestCase):
    """Verify caching, validation guardrails, concurrency locks, and payload caps."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.media_dir = self.tmp_path / "static" / "media"
        self.media_dir.mkdir(parents=True, exist_ok=True)

        self.orig_base = slow_app.BASE_DIR
        self.orig_data = slow_app.DATA_FILE
        self.orig_capsule = slow_app.CAPSULE_FILE
        self.orig_url_cache = slow_app.URL_CACHE_FILE
        self.orig_media = slow_app.MEDIA_DIR

        slow_app.BASE_DIR = self.tmp_path
        slow_app.DATA_FILE = self.tmp_path / "data" / "wardrobe.json"
        slow_app.CAPSULE_FILE = self.tmp_path / "data" / "capsules.json"
        slow_app.URL_CACHE_FILE = self.tmp_path / "data" / "url_cache.json"
        slow_app.MEDIA_DIR = self.media_dir

        # Seed two valid items (1 top, 1 bottom) with dummy image files
        (self.media_dir / "top1_orig.jpg").write_bytes(b"orig-top")
        (self.media_dir / "top1_illus.jpg").write_bytes(b"illus-top")
        (self.media_dir / "bot1_orig.jpg").write_bytes(b"orig-bot")
        (self.media_dir / "bot1_illus.jpg").write_bytes(b"illus-bot")
        (self.media_dir / "cap1.jpg").write_bytes(b"capsule-img")

        self.seed_items = [
            {
                "id": "top-1",
                "url": "https://example.com/products/black-tee",
                "title": "Everyday Black Tee",
                "brand": "COS",
                "price": "$45",
                "material": "100% Cotton",
                "category": "top",
                "description": "Clean crew neck tee",
                "status": "considering",
                "added_at": 1700000000,
                "original_image": "/static/media/top1_orig.jpg",
                "illustrated_image": "/static/media/top1_illus.jpg",
                "analysis": {
                    "verdict_label": "Thoughtful Value",
                    "verdict_tone": "good",
                    "verdict_summary": "Solid 100% cotton basic.",
                    "material_durability": "Durable combed cotton.",
                    "cutting_construction": "Clean collar rib.",
                    "care_lifespan": "Cold wash · 4 seasons",
                },
            },
            {
                "id": "bot-1",
                "url": "https://example.com/products/black-joggers",
                "title": "Relaxed Joggers",
                "brand": "LSKD",
                "price": "$88",
                "material": "70% Cotton, 30% Polyester",
                "category": "bottom",
                "description": "Relaxed fleece joggers",
                "status": "owned",
                "added_at": 1700000001,
                "original_image": "/static/media/bot1_orig.jpg",
                "illustrated_image": "/static/media/bot1_illus.jpg",
                "analysis": None,
            },
        ]
        slow_app._save_items(self.seed_items)
        slow_app._save_capsules([
            {
                "id": "look-1",
                "name": "Casual Sunday",
                "item_ids": ["bot-1", "top-1"],
                "item_titles": ["Everyday Black Tee", "Relaxed Joggers"],
                "avatar_image": "/static/media/cap1.jpg",
                "created_at": 1700000010,
            }
        ])

    def tearDown(self) -> None:
        slow_app.BASE_DIR = self.orig_base
        slow_app.DATA_FILE = self.orig_data
        slow_app.CAPSULE_FILE = self.orig_capsule
        slow_app.URL_CACHE_FILE = self.orig_url_cache
        slow_app.MEDIA_DIR = self.orig_media
        self.tmpdir.cleanup()

    # 1. Zero-Token Cache & Deduplication Tests
    def test_duplicate_url_variants_do_not_call_gemini(self) -> None:
        dirty_urls = [
            "https://example.com/products/black-tee",
            "https://EXAMPLE.com/products/black-tee/",
            "https://example.com/products/black-tee/?utm_source=ig&fbclid=xyz",
        ]
        with patch("app.extract_product_from_url") as mock_extract, \
             patch("app.illustrate_garment") as mock_illus:
            for u in dirty_urls:
                res = slow_app.illustrate_from_url(slow_app.IllustrateUrlRequest(url=u))
                self.assertTrue(res["already_exists"])
                self.assertEqual(res["id"], "top-1")
            mock_extract.assert_not_called()
            mock_illus.assert_not_called()

    def test_repeat_craft_analysis_uses_cache(self) -> None:
        with patch("app.analyze_garment_craft") as mock_analyze:
            res = slow_app.analyze_item("top-1")
            self.assertEqual(res["verdict_label"], "Thoughtful Value")
            mock_analyze.assert_not_called()

    def test_repeat_capsule_combo_any_order_uses_cache(self) -> None:
        with patch("app.render_avatar_outfit") as mock_render:
            res = slow_app.capsule_try_on(
                slow_app.CapsuleTryOnRequest(item_ids=["top-1", "bot-1"], name="New Name")
            )
            self.assertEqual(res["id"], "look-1")
            mock_render.assert_not_called()

    def test_deleted_item_can_be_rerendered_fresh(self) -> None:
        slow_app.delete_item("top-1")
        self.assertEqual(len(slow_app._load_items()), 1)

        with patch("app.extract_product_from_url", return_value={
            "title": "Re-rendered Tee", "brand": "COS", "price": "$45",
            "material": "100% Cotton", "category": "top", "description": "Tee",
            "image_urls": ["https://example.com/img.jpg"],
        }) as mock_extract, \
             patch("app.download_first_valid_image", side_effect=lambda urls, dest: dest.write_bytes(b"o") or dest), \
             patch("app.illustrate_garment", side_effect=lambda original_image, output_image, **kw: output_image.write_bytes(b"i") or output_image) as mock_illus:
            res = slow_app.illustrate_from_url(
                slow_app.IllustrateUrlRequest(url="https://example.com/products/black-tee")
            )
            self.assertFalse(res["already_exists"])
            self.assertEqual(res["title"], "Re-rendered Tee")
            mock_extract.assert_called_once()
            mock_illus.assert_called_once()

    # 2. Fail-Cheaply Guardrail Tests
    def test_invalid_url_rejected_before_gemini(self) -> None:
        with patch("app.extract_product_from_url") as mock_extract:
            with self.assertRaises(HTTPException) as ctx:
                slow_app.illustrate_from_url(slow_app.IllustrateUrlRequest(url="ftp://bad.link"))
            self.assertEqual(ctx.exception.status_code, 400)
            mock_extract.assert_not_called()

    def test_empty_capsule_rejected_before_gemini(self) -> None:
        with patch("app.render_avatar_outfit") as mock_render:
            with self.assertRaises(HTTPException) as ctx:
                slow_app.capsule_try_on(slow_app.CapsuleTryOnRequest(item_ids=[]))
            self.assertEqual(ctx.exception.status_code, 400)
            mock_render.assert_not_called()

    def test_single_top_capsule_uses_default_black_joggers(self) -> None:
        with patch("gemini_service._run_gemini") as mock_cli:
            def fake_cli(args, **kwargs):
                Path(args[-1]).write_bytes(b"rendered-avatar")
                return ""
            mock_cli.side_effect = fake_cli
            res = slow_app.capsule_try_on(slow_app.CapsuleTryOnRequest(item_ids=["top-1"]))
            self.assertEqual(res["item_ids"], ["top-1"])
            prompt = mock_cli.call_args[0][0][1]
            self.assertIn("relaxed black joggers", prompt)

    def test_same_outfit_different_tuck_style_renders_separately(self) -> None:
        with patch("gemini_service._run_gemini") as mock_cli:
            def fake_cli(args, **kwargs):
                Path(args[-1]).write_bytes(b"rendered-tucked")
                return ""
            mock_cli.side_effect = fake_cli
            # Seeded look-1 is untucked; requesting tucked must render a new look
            res = slow_app.capsule_try_on(
                slow_app.CapsuleTryOnRequest(item_ids=["top-1", "bot-1"], tuck_style="tucked")
            )
            self.assertEqual(res["tuck_style"], "tucked")
            self.assertNotEqual(res["id"], "look-1")
            mock_cli.assert_called_once()
            self.assertIn("neatly tucked", mock_cli.call_args[0][0][1])

    def test_duplicate_category_capsule_rejected_before_gemini(self) -> None:
        items = slow_app._load_items()
        items.append({**items[0], "id": "top-2", "url": "https://example.com/products/white-tee"})
        slow_app._save_items(items)

        with patch("app.render_avatar_outfit") as mock_render:
            with self.assertRaises(HTTPException) as ctx:
                slow_app.capsule_try_on(slow_app.CapsuleTryOnRequest(item_ids=["top-1", "top-2"]))
            self.assertEqual(ctx.exception.status_code, 400)
            mock_render.assert_not_called()

    def test_image_download_failure_stops_before_illustration(self) -> None:
        with patch("app.extract_product_from_url", return_value={"title": "Tee", "image_urls": ["https://bad"]}), \
             patch("app.download_first_valid_image", side_effect=slow_app.GeminiPipelineError("404")), \
             patch("app.illustrate_garment") as mock_illus:
            with self.assertRaises(HTTPException) as ctx:
                slow_app.illustrate_from_url(slow_app.IllustrateUrlRequest(url="https://example.com/new-item"))
            self.assertEqual(ctx.exception.status_code, 502)
            mock_illus.assert_not_called()

    # 3. Concurrency / In-Flight Lock Test
    def test_concurrent_identical_url_requests_bill_only_once(self) -> None:
        call_count = 0

        def fake_extract(url: str):
            nonlocal call_count
            call_count += 1
            time.sleep(0.15)
            return {
                "title": "Concurrent Tee",
                "brand": "COS",
                "price": "$50",
                "material": "100% Cotton",
                "category": "top",
                "description": "Soft tee",
                "image_urls": ["https://example.com/img.jpg"],
            }

        def fake_download(urls, dest_path: Path):
            dest_path.write_bytes(b"orig")
            return dest_path

        def fake_illus(original_image: Path, output_image: Path, title: str, description: str):
            output_image.write_bytes(b"illus")
            return output_image

        with patch("app.extract_product_from_url", side_effect=fake_extract), \
             patch("app.download_first_valid_image", side_effect=fake_download), \
             patch("app.illustrate_garment", side_effect=fake_illus):
            req = slow_app.IllustrateUrlRequest(url="https://example.com/products/concurrent-tee")
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(slow_app.illustrate_from_url, req)
                f2 = pool.submit(slow_app.illustrate_from_url, req)
                r1, r2 = f1.result(), f2.result()

        self.assertEqual(call_count, 1)
        self.assertEqual(r1["id"], r2["id"])

    # 4. Model Tier & Payload Cap Tests
    def test_model_tiers_and_payload_truncation(self) -> None:
        with patch("gemini_service._run_gemini") as mock_cli:
            mock_cli.return_value = json.dumps({
                "title": "T", "brand": "B", "price": "$1", "material": "Cotton",
                "category": "top", "description": "D", "image_urls": ["https://x.com/a.jpg"],
            })
            gemini_service.extract_product_from_url("https://x.com/p")
            self.assertIn("gemini-4-neon", mock_cli.call_args[0][0])

        with patch("gemini_service._run_gemini") as mock_cli:
            mock_cli.return_value = json.dumps({
                "verdict_label": "Ok", "verdict_tone": "good", "verdict_summary": "S",
                "material_durability": "M", "cutting_construction": "C", "care_lifespan": "L",
            })
            gemini_service.analyze_garment_craft(
                self.media_dir / "top1_orig.jpg", "T", "B", "$1", "Cotton", "Desc"
            )
            self.assertIn("gemini-4-hydrogen", mock_cli.call_args[0][0])

        out_illus = self.media_dir / "cap_test_illus.jpg"
        out_illus.write_bytes(b"ok")
        with patch("gemini_service._run_gemini") as mock_cli:
            long_desc = "A" * 2000
            gemini_service.illustrate_garment(self.media_dir / "top1_orig.jpg", out_illus, "Tee", long_desc)
            args = mock_cli.call_args[0][0]
            self.assertIn("gemini-nano-banana-2.1", args)
            self.assertNotIn("A" * 301, args[1])

        out_cap = self.media_dir / "cap_test_avatar.jpg"
        out_cap.write_bytes(b"ok")
        with patch("gemini_service._run_gemini") as mock_cli:
            many_imgs = [self.media_dir / "top1_orig.jpg"] * 10
            gemini_service.render_avatar_outfit(many_imgs, ["Item"] * 10, out_cap)
            args = mock_cli.call_args[0][0]
            # 1 STYLE_REF_PATH + max 6 item images = 7 "-i" flags
            self.assertEqual(args.count("-i"), 7)


if __name__ == "__main__":
    unittest.main()
