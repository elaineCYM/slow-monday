"""Capture real Slow Sunday UI frames + exact viewport click coordinates for frame-accurate video editing."""

import json
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
FRAMES_DIR = BASE_DIR / "demo_raw" / "ui_frames"
if FRAMES_DIR.exists():
    shutil.rmtree(FRAMES_DIR)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)
EVENTS_FILE = BASE_DIR / "demo_raw" / "ui_events.json"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def snap(page, name: str) -> str:
    fname = f"{name}.png"
    page.screenshot(path=str(FRAMES_DIR / fname))
    return fname


def viewport_center(page, selector: str, scroll: bool = True):
    loc = page.locator(selector).first
    if scroll:
        loc.scroll_into_view_if_needed()
        page.wait_for_timeout(120)
    box = loc.bounding_box()
    assert box is not None, f"Missing bounding box for {selector}"
    sx, sy = 1280.0 / 1440.0, 720.0 / 810.0
    return int((box["x"] + box["width"] / 2) * sx), int((box["y"] + box["height"] / 2) * sy)


def main() -> None:
    events = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_BIN, headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=1)
        page = context.new_page()
        page.goto("http://127.0.0.1:8000", wait_until="networkidle")
        page.wait_for_timeout(500)

        # 1. Focus URL input & type URL
        events["url_input"] = viewport_center(page, "#url-input")
        snap(page, "01_landing")

        url_input = page.locator("#url-input")
        url_input.click()
        full_url = "https://us.lskd.co/products/power-play-stitch-up-fleece-sweat-pant-pink-rose-scarlet"
        step = 4
        for idx, i in enumerate(range(0, len(full_url) + step, step)):
            url_input.fill(full_url[:i])
            snap(page, f"02_type_{idx:02d}")

        # 2. Click Illustrate Piece -> shows duplicate cache banner
        events["illustrate_btn"] = viewport_center(page, "#illustrate-btn")
        page.locator("#illustrate-btn").click()
        page.wait_for_timeout(450)
        snap(page, "03_submitted_banner")

        # 3. Sort by Tops First
        events["sort_select"] = viewport_center(page, "#sort-select")
        page.locator("#sort-select").select_option("top")
        page.wait_for_timeout(350)
        snap(page, "03b_sorted_tops")

        # 4. Click Analyze on LSKD Fleece Pant -> Drawer (extra scroll so Analyze sits well above bottom caption bar)
        pant_analyze = "article.pin-card:has-text('Power Play Stitch Up') button:has-text('Analyze')"
        page.locator(pant_analyze).first.scroll_into_view_if_needed()
        page.evaluate("window.scrollBy(0, 140)")
        page.wait_for_timeout(150)
        events["pant_analyze"] = viewport_center(page, pant_analyze, scroll=False)
        snap(page, "03c_before_analyze")
        page.locator(pant_analyze).first.click()
        page.wait_for_timeout(450)
        snap(page, "04_drawer_illus")

        # 5. Toggle Original Photo
        events["mode_orig"] = viewport_center(page, "#mode-orig")
        page.locator("#mode-orig").click()
        page.wait_for_timeout(300)
        snap(page, "05_drawer_orig")

        # 5b. Scroll inside #analysis-drawer to show Material & Durability, Cutting & Construction
        page.locator("#analysis-drawer").evaluate("el => el.scrollTop = 340")
        page.wait_for_timeout(300)
        snap(page, "05b_drawer_material")

        # 5c. Scroll further so Care & Lifespan sits cleanly above the bottom caption bar
        page.locator("#analysis-drawer").evaluate("el => el.scrollTop = el.scrollHeight")
        page.wait_for_timeout(300)
        box = page.locator("#d-care").locator("..").bounding_box()
        sx, sy = 1280.0 / 1440.0, 720.0 / 810.0
        events["care_box"] = [
            int(box["x"] * sx),
            int(box["y"] * sy),
            int((box["x"] + box["width"]) * sx),
            int((box["y"] + box["height"]) * sy),
        ]
        snap(page, "05c_drawer_care")

        # Close drawer & scroll back to top for Capsule tab
        events["drawer_close"] = viewport_center(page, "#analysis-drawer button:has-text('Close')")
        page.locator("#analysis-drawer button:has-text('Close')").first.click()
        page.wait_for_timeout(300)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)

        # 6. Switch to Capsule Wardrobe tab
        events["tab_capsule"] = viewport_center(page, "#tab-capsule")
        snap(page, "05b_before_capsule")
        page.locator("#tab-capsule").click()
        page.wait_for_timeout(500)
        # Lock scroll at 215 so full arched mirror (head to toe) + picker + Fitting Room button all stay in frame
        page.evaluate("window.scrollTo(0, 215)")
        page.wait_for_timeout(200)
        snap(page, "06_capsule_default")

        # 7. Look 1: Pick Top + Pick Shorts -> Click Fitting Room
        events["pick_top1"] = viewport_center(page, "#capsule-picker button[onclick*='3b73bba625']", scroll=False)
        page.locator("#capsule-picker button[onclick*='3b73bba625']").first.click()
        page.wait_for_timeout(200)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "07_mix_s1a")

        events["pick_shorts"] = viewport_center(page, "#capsule-picker button[onclick*='c4c3674b22']", scroll=False)
        page.locator("#capsule-picker button[onclick*='c4c3674b22']").first.click()
        page.wait_for_timeout(250)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "07_mix_s1b")

        events["dress_btn"] = viewport_center(page, "#dress-avatar-btn", scroll=False)
        page.locator("#dress-avatar-btn").click()
        page.wait_for_timeout(550)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "07_mix_look1")

        # 8. Look 2: Pick Hoodie + Pick Pant -> Click Fitting Room
        events["pick_hoodie"] = viewport_center(page, "#capsule-picker button[onclick*='sample-lskd-hoodie']", scroll=False)
        page.locator("#capsule-picker button[onclick*='sample-lskd-hoodie']").first.click()
        page.wait_for_timeout(200)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "08_mix_s2a")

        events["pick_pant"] = viewport_center(page, "#capsule-picker button[onclick*='13b2cf4992']", scroll=False)
        page.locator("#capsule-picker button[onclick*='13b2cf4992']").first.click()
        page.wait_for_timeout(250)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "08_mix_s2b")

        events["dress_btn_2"] = viewport_center(page, "#dress-avatar-btn", scroll=False)
        page.locator("#dress-avatar-btn").click()
        page.wait_for_timeout(550)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "08_mix_look2")

        # 9. Look 3: Pick Oversized Tee + Click Tucked In -> Click Fitting Room
        events["pick_tee"] = viewport_center(page, "#capsule-picker button[onclick*='bc2f56d389']", scroll=False)
        page.locator("#capsule-picker button[onclick*='bc2f56d389']").first.click()
        page.wait_for_timeout(200)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "09_mix_s3a")

        events["tuck_in"] = viewport_center(page, "#tuck-tucked", scroll=False)
        page.locator("#tuck-tucked").click()
        page.wait_for_timeout(250)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "09_mix_tucked_in")

        events["dress_btn_3"] = viewport_center(page, "#dress-avatar-btn", scroll=False)
        page.locator("#dress-avatar-btn").click()
        page.locator("#capsule-loading").wait_for(state="hidden", timeout=90000)
        page.wait_for_timeout(400)
        page.evaluate("window.scrollTo(0, 215)")
        snap(page, "09_mix_look3")

        EVENTS_FILE.write_text(json.dumps(events, indent=2), encoding="utf-8")
        context.close()
        browser.close()
        print(f"Captured {len(list(FRAMES_DIR.glob('*.png')))} frames + exact coords in {EVENTS_FILE}")


if __name__ == "__main__":
    main()
