"""Capture real live Slow Sunday website frames via Playwright + Chrome."""

import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
FRAMES_DIR = BASE_DIR / "demo_raw" / "ui_frames"
if FRAMES_DIR.exists():
    shutil.rmtree(FRAMES_DIR)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def snap(page, name: str) -> None:
    page.screenshot(path=str(FRAMES_DIR / f"{name}.png"))


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_BIN, headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page = context.new_page()
        page.goto("http://127.0.0.1:8000", wait_until="networkidle")
        page.wait_for_timeout(600)

        # 1. Landing state (Browse Wardrobe)
        snap(page, "01_landing")

        # 2. Keying in the product URL step-by-step into #url-input
        url_input = page.locator("#url-input")
        url_input.click()
        full_url = "https://us.lskd.co/products/power-play-stitch-up-fleece-sweat-pant-pink-rose-scarlet"
        step = 4
        for idx, i in enumerate(range(0, len(full_url) + step, step)):
            url_input.fill(full_url[:i])
            snap(page, f"02_type_{idx:02d}")

        # 3. Click Illustrate Piece -> shows cached duplicate banner (zero tokens!)
        page.locator("#illustrate-btn").click()
        page.wait_for_timeout(500)
        snap(page, "03_submitted_banner")

        # 4. Open Craft & Price Note drawer on LSKD Fleece Pant
        pant_card = page.locator("article.pin-card", has_text="Power Play Stitch Up").first
        pant_card.locator("button:has-text('Analyze')").click()
        page.wait_for_timeout(500)
        snap(page, "04_drawer_illus")

        page.locator("#mode-orig").click()
        page.wait_for_timeout(300)
        snap(page, "05_drawer_orig")

        page.locator("#mode-illus").click()
        page.wait_for_timeout(300)
        page.locator("#analysis-drawer button:has-text('Close')").first.click()
        page.wait_for_timeout(400)

        # 5. Capsule Wardrobe (default black tee & joggers avatar)
        page.locator("#tab-capsule").click()
        page.wait_for_timeout(600)
        snap(page, "06_capsule_default")

        # Mix & Match Look 1: Everyday Seamless Top + Amy Run Shorts
        page.locator("#capsule-picker button[onclick*='3b73bba625']").first.click()
        page.wait_for_timeout(250)
        page.locator("#capsule-picker button[onclick*='c4c3674b22']").first.click()
        page.wait_for_timeout(300)
        snap(page, "07_mix_select1")
        page.locator("#dress-avatar-btn").click()
        page.wait_for_timeout(600)
        snap(page, "07_mix_look1")

        # Mix & Match Look 2: BCAM Oversized Hoodie + Power Play Fleece Pant
        page.locator("#capsule-picker button[onclick*='sample-lskd-hoodie']").first.click()
        page.wait_for_timeout(250)
        page.locator("#capsule-picker button[onclick*='13b2cf4992']").first.click()
        page.wait_for_timeout(300)
        snap(page, "08_mix_select2")
        page.locator("#dress-avatar-btn").click()
        page.wait_for_timeout(600)
        snap(page, "08_mix_look2")

        # Mix & Match Look 3: Swap top to Training Oversized Tee + keep Power Play Pant
        page.locator("#capsule-picker button[onclick*='bc2f56d389']").first.click()
        page.wait_for_timeout(300)
        snap(page, "09_mix_select3")
        page.locator("#dress-avatar-btn").click()
        page.wait_for_timeout(600)
        snap(page, "09_mix_look3")

        # 6. Flat-Lay Studio (3-Outfit Check)
        page.locator("#tab-flatlay").click()
        page.wait_for_timeout(500)
        snap(page, "10_flatlay")

        context.close()
        browser.close()
        count = len(list(FRAMES_DIR.glob("*.png")))
        print(f"Captured {count} real UI screenshots in {FRAMES_DIR}")


if __name__ == "__main__":
    main()
