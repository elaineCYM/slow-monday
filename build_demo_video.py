"""Generate the 3-minute (180s) Slow Sunday hackathon demo video with exact 10s/50s/90s/30s pacing."""

import math
import random
import struct
import subprocess
import wave
from pathlib import Path
from typing import List, Tuple

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "static" / "media"
UI_DIR = BASE_DIR / "demo_raw" / "ui_frames"
AUDIO_MP3 = BASE_DIR / "demo_lofi.mp3"
OUT_VIDEO = BASE_DIR / "slow_sunday_demo.mp4"
CLICKS_WAV = BASE_DIR / "demo_keyclicks.wav"

W, H = 1280, 720
FPS = 24
DURATION = 180.0  # Exact 3:00 (10s + 50s + 90s + 30s)
TOTAL_FRAMES = int(FPS * DURATION)

# Brand palette
BG = (252, 248, 243)          # #FCF8F3
CARD = (255, 253, 251)        # #FFFDFB
CARD_ALT = (246, 239, 230)    # #F6EFE6
TERM_BG = (46, 39, 36)        # Warm espresso
TERM_TEXT = (246, 239, 230)
TERM_GREEN = (163, 196, 166)
BORDER = (237, 227, 216)      # #EDE3D8
INK = (62, 51, 46)            # #3E332E
MUTED = (147, 130, 120)       # #938278
SAGE = (126, 150, 128)        # #7E9680
SAGE_BG = (225, 236, 225)     # #E1ECE1
SAGE_INK = (63, 89, 66)       # #3F5942

FONT_SERIF_ITALIC = "/System/Library/Fonts/NewYorkItalic.ttf"
FONT_SANS = "/System/Library/Fonts/SFNS.ttf"
FONT_MONO = "/System/Library/Fonts/SFNSMono.ttf"


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


F_BRAND = load_font(FONT_SERIF_ITALIC, 42)
F_HERO = load_font(FONT_SERIF_ITALIC, 50)
F_TITLE = load_font(FONT_SERIF_ITALIC, 32)
F_TYPE_LG = load_font(FONT_MONO, 24)
F_TYPE_MD = load_font(FONT_MONO, 19)
F_TYPE_SM = load_font(FONT_MONO, 16)
F_SMALL = load_font(FONT_SANS, 14)


def load_ui(name: str) -> Image.Image:
    im = Image.open(UI_DIR / name).convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.Resampling.LANCZOS)
    return im


def load_card_image(name: str, size: Tuple[int, int]) -> Image.Image:
    im = Image.open(MEDIA_DIR / name).convert("RGB")
    tw, th = size
    sw, sh = im.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(sw * scale), int(sh * scale)
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - tw) // 2
    top = (nh - th) // 2
    return im.crop((left, top, left + tw, top + th))


def paste_rounded(canvas: Image.Image, img: Image.Image, pos: Tuple[int, int], radius: int = 24) -> None:
    mask = Image.new("L", img.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, img.size[0], img.size[1]), radius=radius, fill=255)
    canvas.paste(img, pos, mask)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    """Word-wrap text so no line ever exceeds max_width."""
    words = text.split(" ")
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = w if not cur else f"{cur} {w}"
        if draw.textlength(cand, font=font) <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def draw_typed_block(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int],
    text: str,
    t: float,
    start: float,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    color: Tuple[int, int, int] = INK,
    cps: float = 20.0,
    line_height: int = 26,
    cursor_after_done: bool = False,
    centered: bool = False,
) -> int:
    """Draw word-wrapped typed text with blinking cursor; returns bottom y."""
    if t < start:
        return xy[1]
    wrapped = wrap_text(draw, text, font, max_width)
    total_chars = sum(len(l) for l in wrapped)
    n = min(total_chars, int((t - start) * cps))
    active = n < total_chars
    show_cursor = active or (cursor_after_done and int(t * 2.2) % 2 == 0)

    rem = n
    y = xy[1]
    for idx, line in enumerate(wrapped):
        if rem <= 0 and idx > 0:
            break
        take = min(len(line), max(0, rem))
        rem -= len(line)
        is_cursor_line = (take < len(line)) or (idx == len(wrapped) - 1 and rem <= 0)
        vis = line[:take] + ("|" if (show_cursor and is_cursor_line) else "")
        if vis:
            x = xy[0]
            if centered:
                x = int(xy[0] - draw.textlength(line, font=font) / 2)
            draw.text((x, y), vis, font=font, fill=color)
        y += line_height
    return y


def draw_caption_bar(draw: ImageDraw.ImageDraw, tag: str, text: str, t: float, start: float, cps: float = 22.0) -> None:
    draw.rounded_rectangle((56, H - 78, W - 56, H - 20), radius=22, fill=TERM_BG)
    tw = int(draw.textlength(tag, font=F_SMALL)) + 24
    draw.rounded_rectangle((74, H - 64, 74 + tw, H - 34), radius=15, fill=SAGE_BG)
    draw.text((86, H - 57), tag, font=F_SMALL, fill=SAGE_INK)
    max_w = (W - 76) - (90 + tw)
    draw_typed_block(draw, (90 + tw, H - 59), text, t, start, F_TYPE_SM, max_w, TERM_TEXT, cps, line_height=20, cursor_after_done=True)


def draw_header(draw: ImageDraw.ImageDraw, badge: str) -> None:
    draw.text((64, 32), "Slow Sunday", font=F_BRAND, fill=INK)
    bw = int(draw.textlength(badge, font=F_SMALL)) + 28
    draw.rounded_rectangle((W - 64 - bw, 38, W - 64, 70), radius=16, fill=CARD, outline=BORDER, width=2)
    draw.text((W - 64 - bw + 14, 45), badge, font=F_SMALL, fill=MUTED)
    draw.line((64, 92, W - 64, 92), fill=BORDER, width=2)


def collect_all_keystrokes() -> List[float]:
    clicks: List[float] = []
    lines = [
        # 0:00 - 0:10 (10s): Target audience & value proposition
        ("Built for women 25-35 trading fast fashion for lasting wardrobes.", 0.5, 22.0),
        ("Slow Sunday: paste any link -> illustrated wardrobe + 'Worth It?' audit.", 4.5, 22.0),

        # 0:10 - 1:00 (50s): Live feature demo + user story
        ("Maya, 29, pastes a link instead of keeping 20 shopping tabs.", 10.6, 22.0),
        ("https://us.lskd.co/products/power-play-stitch-up-fleece-sweat-pant-pink-rose-scarlet", 14.0, 14.0),
        ("Already in her wardrobe? Slow Sunday skips re-rendering ($0).", 22.0, 22.0),
        ("She opens 'Craft & Price Note' to check if US$88 is worth it.", 27.5, 22.0),
        ("Compares Original Photo vs Slow Sunday Illustration & fiber specs.", 33.5, 22.0),
        ("In Capsule Wardrobe, single-piece try-on defaults to black tee & joggers.", 40.5, 22.0),
        ("Mirror avatar tries on her look; Flat-Lay Studio runs the 3-Outfit Check.", 49.0, 22.0),

        # 1:00 - 2:30 (90s): Technicality & Gemini usage
        # Part A (60 - 90s): Extraction & Illustration Pipeline
        ("1. URL Extraction: gemini-4-neon + url_context + google_search", 61.5, 22.0),
        ("   -> Strict JSON schema outputs title, price, fabric, category & CDNs", 66.0, 22.0),
        ("2. Painterly Illustration: gemini-nano-banana-2.1 + style_ref.jpg", 72.0, 22.0),
        ("   -> Strips models/backgrounds; preserves 99% cut, print & color", 77.5, 22.0),
        ("   -> Truncates product description[:300] to keep input tokens lean", 83.0, 22.0),
        # Part B (90 - 120s): Multimodal Craft Audit & Try-On Conditioning
        ("3. 'Worth It?' Tailor Audit: gemini-4-hydrogen (image + text)", 91.5, 22.0),
        ("   -> Evaluates pilling risk, seam craft, care & lifespan vs price", 97.0, 22.0),
        ("4. Virtual Try-On: gemini-nano-banana-2.1 multi-image conditioning", 103.5, 22.0),
        ("   -> Capped at 6 garment images; auto-fills missing black tee/joggers", 109.5, 22.0),
        # Part C (120 - 150s): Zero-Waste Billing & Concurrency Engine
        ("5. Startup Billing Engine (FastAPI):", 121.5, 22.0),
        ("   [ok] _normalize_url + url_cache.json -> $0 on repeat/deleted links", 126.0, 24.0),
        ("   [ok] _run_deduped lock -> prevents 2x concurrent API billing", 132.5, 24.0),
        ("   [ok] Fail-cheaply validation + 11/11 unit tests pass in 0.18s", 139.0, 24.0),

        # 2:30 - 3:00 (30s): Wrap & Selling Points
        ("Why Slow Sunday Wins:", 151.0, 20.0),
        ("1. One calm, illustrated closet instead of messy e-commerce tabs.", 154.5, 22.0),
        ("2. Honest textile & durability truth before you spend.", 160.5, 22.0),
        ("3. Frictionless single-piece try-on + zero-waste Gemini architecture.", 166.5, 22.0),
        ("Slow Sunday · Buy less. Wear more. (Antigravity + Gemini 4 + Lyria 3.5)", 172.5, 22.0),
    ]
    for txt, start, cps in lines:
        for i, ch in enumerate(txt):
            if ch != " ":
                clicks.append(start + i / cps)
    return clicks


def generate_keyclicks_wav(clicks: List[float], out_path: Path) -> None:
    sr = 44100
    total_samples = int(sr * DURATION)
    buf = [0.0] * total_samples
    rng = random.Random(42)

    for ts in clicks:
        idx0 = int(ts * sr)
        if idx0 >= total_samples:
            continue
        click_len = int(0.016 * sr)
        pitch = rng.uniform(980.0, 1320.0)
        amp = rng.uniform(0.16, 0.28)
        for j in range(click_len):
            pos = idx0 + j
            if pos >= total_samples:
                break
            env = math.exp(-j / (0.0032 * sr))
            noise = rng.uniform(-0.32, 0.32)
            tone = math.sin(2.0 * math.pi * pitch * (j / sr)) * 0.65
            buf[pos] += amp * env * (tone + noise)

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        pcm = bytearray()
        for s in buf:
            clamped = max(-0.95, min(0.95, s))
            pcm.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(pcm))


def main() -> None:
    print("Loading real UI captures & generating 180s keyclick audio...")
    clicks = collect_all_keystrokes()
    generate_keyclicks_wav(clicks, CLICKS_WAV)

    ui_landing = load_ui("01_landing.png")
    type_frames = [load_ui(p.name) for p in sorted(UI_DIR.glob("02_type_*.png"))]
    ui_banner = load_ui("03_submitted_banner.png")
    ui_drawer_illus = load_ui("04_drawer_illus.png")
    ui_drawer_orig = load_ui("05_drawer_orig.png")
    ui_cap_def = load_ui("06_capsule_default.png")
    ui_mix_s1 = load_ui("07_mix_select1.png")
    ui_mix_l1 = load_ui("07_mix_look1.png")
    ui_mix_s2 = load_ui("08_mix_select2.png")
    ui_mix_l2 = load_ui("08_mix_look2.png")
    ui_mix_s3 = load_ui("09_mix_select3.png")
    ui_mix_l3 = load_ui("09_mix_look3.png")
    ui_flatlay = load_ui("10_flatlay.png")

    img_pant_orig = load_card_image("13b2cf4992_orig.jpg", (230, 310))
    img_pant_illus = load_card_image("13b2cf4992_illus.jpg", (230, 310))
    img_top_illus = load_card_image("3b73bba625_illus.jpg", (220, 290))
    img_hoodie_illus = load_card_image("sample_hoodie_illus.jpg", (220, 290))
    img_avatar_def = load_card_image("default_avatar.jpg", (230, 310))
    img_avatar_dressed = load_card_image("capsule_d1c7e3c38a.jpg", (230, 310))

    ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{W}x{H}",
        "-pix_fmt", "rgb24",
        "-r", str(FPS),
        "-i", "-",
        "-stream_loop", "-1", "-i", str(AUDIO_MP3),
        "-i", str(CLICKS_WAV),
        "-filter_complex",
        f"[1:a]atrim=0:{int(DURATION)},asetpts=PTS-STARTPTS,afade=t=in:st=0:d=2,afade=t=out:st={int(DURATION)-4}:d=4,volume=0.85[music];"
        "[2:a]volume=0.35[clicks];"
        "[music][clicks]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", str(int(DURATION)),
        str(OUT_VIDEO),
    ]

    print(f"Rendering {TOTAL_FRAMES} frames (3m 00s) to {OUT_VIDEO.name}...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    for frame_idx in range(TOTAL_FRAMES):
        t = frame_idx / FPS

        if t < 10.0:
            # 0:00 - 0:10 (10s): Target Audience & Value Proposition
            canvas = Image.new("RGB", (W, H), BG)
            draw = ImageDraw.Draw(canvas)
            draw_header(draw, "Just Build Lah! · Pitch")
            draw.rounded_rectangle((110, 170, W - 110, 560), radius=32, fill=CARD, outline=BORDER, width=2)
            draw_typed_block(draw, (W // 2, 230), "Built for women 25-35 trading fast fashion for lasting wardrobes.", t, 0.5, F_TYPE_MD, 960, INK, 22.0, line_height=30, centered=True)
            if t >= 4.2:
                draw.rounded_rectangle((140, 340, W - 140, 455), radius=26, fill=SAGE_BG, outline=SAGE, width=2)
                draw_typed_block(draw, (W // 2, 378), "Slow Sunday: paste any link -> illustrated wardrobe + 'Worth It?' audit.", t, 4.5, F_TYPE_MD, 900, SAGE_INK, 22.0, line_height=30, cursor_after_done=True, centered=True)

        elif t < 60.0:
            # 0:10 - 1:00 (50s): Live Feature Demo + User Story
            if t < 21.5:
                if t < 14.0:
                    canvas = ui_landing.copy()
                else:
                    frac = (t - 14.0) / (21.5 - 14.0)
                    idx = min(len(type_frames) - 1, int(frac * len(type_frames)))
                    canvas = type_frames[idx].copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "User Story", "Maya, 29, pastes a link instead of keeping 20 shopping tabs.", t, 10.6, 22.0)
            elif t < 31.0:
                canvas = ui_drawer_illus.copy() if (t < 24.5 or t >= 28.0) else ui_drawer_orig.copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "Craft & Price Note", "She opens 'Craft & Price Note' to check if US$88 is worth it.", t, 21.5, 22.0)
            elif t < 54.0:
                if t < 35.0:
                    canvas = ui_cap_def.copy()
                    tag = "Capsule Wardrobe"
                    cap = "In Capsule Wardrobe, default avatar wears black tee & joggers."
                    cstart = 31.2
                elif t < 41.5:
                    canvas = ui_mix_s1.copy() if t < 37.2 else ui_mix_l1.copy()
                    tag = "Mix & Match · Look 1"
                    cap = "Maya mixes Seamless Top + Run Shorts -> tries them on in the mirror."
                    cstart = 35.2
                elif t < 48.0:
                    canvas = ui_mix_s2.copy() if t < 43.5 else ui_mix_l2.copy()
                    tag = "Mix & Match · Look 2"
                    cap = "Swaps to Oversized Hoodie + Pink Fleece Pant to test another vibe."
                    cstart = 41.7
                else:
                    canvas = ui_mix_s3.copy() if t < 50.0 else ui_mix_l3.copy()
                    tag = "Mix & Match · Look 3"
                    cap = "Swaps top to Oversized Tee — comparing 3 looks before buying."
                    cstart = 48.2
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, tag, cap, t, cstart, 24.0)
            else:
                canvas = ui_flatlay.copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "Flat-Lay Studio", "Flat-Lay Studio runs the 3-Outfit Check before spending a dollar.", t, 54.2, 24.0)

        elif t < 150.0:
            # 1:00 - 2:30 (90s): Technicality & Use of Gemini
            canvas = Image.new("RGB", (W, H), BG)
            draw = ImageDraw.Draw(canvas)
            if t < 90.0:
                # Part A (60 - 90s): Extraction & Illustration Pipeline
                draw_header(draw, "Tech 1/3 · Extraction & Illustration")
                paste_rounded(canvas, img_pant_orig, (85, 165), radius=22)
                draw.text((155, 490), "Original Photo", font=F_SMALL, fill=MUTED)
                draw.text((342, 308), "->", font=F_TYPE_LG, fill=SAGE)
                paste_rounded(canvas, img_pant_illus, (395, 165), radius=22)
                draw.text((438, 490), "Painterly Hanger", font=F_SMALL, fill=SAGE_INK)

                draw.rounded_rectangle((660, 145, W - 75, 585), radius=26, fill=TERM_BG)
                draw.text((692, 175), "GEMINI EXTRACTION + ILLUSTRATION", font=F_SMALL, fill=MUTED)
                box_w = (W - 105) - 692
                draw_typed_block(draw, (692, 215), "1. URL Extraction: gemini-4-neon + url_context + google_search", t, 61.5, F_TYPE_SM, box_w, TERM_GREEN, 22.0, line_height=24)
                draw_typed_block(draw, (692, 275), "-> Strict JSON schema outputs title, price, fabric, category & CDNs", t, 66.0, F_TYPE_SM, box_w, TERM_TEXT, 22.0, line_height=24)
                draw_typed_block(draw, (692, 355), "2. Painterly Illustration: gemini-nano-banana-2.1 + style_ref.jpg", t, 72.0, F_TYPE_SM, box_w, TERM_GREEN, 22.0, line_height=24)
                draw_typed_block(draw, (692, 415), "-> Strips models/backgrounds; preserves 99% cut, print & color", t, 77.5, F_TYPE_SM, box_w, TERM_TEXT, 22.0, line_height=24)
                draw_typed_block(draw, (692, 480), "-> Truncates product description[:300] to keep input tokens lean", t, 83.0, F_TYPE_SM, box_w, TERM_TEXT, 22.0, line_height=24, cursor_after_done=True)

            elif t < 120.0:
                # Part B (90 - 120s): Multimodal Craft Audit & Try-On Conditioning
                draw_header(draw, "Tech 2/3 · Multimodal Craft & Try-On")
                paste_rounded(canvas, img_avatar_def, (85, 165), radius=22)
                draw.text((145, 490), "Default Basics", font=F_SMALL, fill=MUTED)
                draw.text((342, 308), "->", font=F_TYPE_LG, fill=SAGE)
                paste_rounded(canvas, img_avatar_dressed, (395, 165), radius=22)
                draw.text((435, 490), "Dressed Avatar", font=F_SMALL, fill=SAGE_INK)

                draw.rounded_rectangle((660, 145, W - 75, 585), radius=26, fill=TERM_BG)
                draw.text((692, 175), "MULTIMODAL AUDIT + VIRTUAL TRY-ON", font=F_SMALL, fill=MUTED)
                box_w = (W - 105) - 692
                draw_typed_block(draw, (692, 220), "3. 'Worth It?' Tailor Audit: gemini-4-hydrogen (image + text)", t, 91.5, F_TYPE_SM, box_w, TERM_GREEN, 22.0, line_height=24)
                draw_typed_block(draw, (692, 285), "-> Evaluates pilling risk, seam craft, care & lifespan vs price", t, 97.0, F_TYPE_SM, box_w, TERM_TEXT, 22.0, line_height=24)
                draw_typed_block(draw, (692, 370), "4. Virtual Try-On: gemini-nano-banana-2.1 multi-image conditioning", t, 103.5, F_TYPE_SM, box_w, TERM_GREEN, 22.0, line_height=24)
                draw_typed_block(draw, (692, 435), "-> Capped at 6 garment images; auto-fills missing black tee/joggers", t, 109.5, F_TYPE_SM, box_w, TERM_TEXT, 22.0, line_height=24, cursor_after_done=True)

            else:
                # Part C (120 - 150s): Zero-Waste Billing & Concurrency Engine
                draw_header(draw, "Tech 3/3 · Zero-Waste Billing Engine")
                draw.rounded_rectangle((95, 140, W - 95, 605), radius=28, fill=TERM_BG)
                draw.text((140, 175), "STARTUP TOKEN & CONCURRENCY ARCHITECTURE (FastAPI)", font=F_SMALL, fill=MUTED)
                term_w = (W - 135) - 140
                draw_typed_block(draw, (140, 228), "5. Startup Billing Engine (FastAPI):", t, 121.5, F_TYPE_MD, term_w, TERM_TEXT, 22.0, line_height=28)
                draw_typed_block(draw, (140, 295), "[ok] _normalize_url + url_cache.json -> $0 on repeat/deleted links", t, 126.0, F_TYPE_SM, term_w, TERM_GREEN, 24.0, line_height=24)
                draw_typed_block(draw, (140, 355), "[ok] _run_deduped lock -> prevents 2x concurrent API billing", t, 132.5, F_TYPE_SM, term_w, TERM_GREEN, 24.0, line_height=24)
                draw_typed_block(draw, (140, 415), "[ok] Fail-cheaply validation + 11/11 unit tests pass in 0.18s", t, 139.0, F_TYPE_SM, term_w, TERM_GREEN, 24.0, line_height=24, cursor_after_done=True)
                draw.text((140, 525), "Audio track: Generated locally with Gemini Lyria 3.5 + synthesized keystrokes.", font=F_SMALL, fill=MUTED)

        else:
            # 2:30 - 3:00 (30s): Wrap & Highlight Selling Points
            canvas = Image.new("RGB", (W, H), BG)
            draw = ImageDraw.Draw(canvas)
            draw_header(draw, "Why Slow Sunday Wins")
            paste_rounded(canvas, img_top_illus, (95, 135), radius=22)
            paste_rounded(canvas, img_pant_illus, (95, 435), radius=22)
            paste_rounded(canvas, img_hoodie_illus, (340, 285), radius=22)

            draw.rounded_rectangle((600, 135, W - 75, 640), radius=28, fill=CARD, outline=BORDER, width=2)
            wrap_w = (W - 105) - 635
            draw_typed_block(draw, (635, 170), "Why Slow Sunday Wins:", t, 151.0, F_TITLE, wrap_w, INK, 20.0, line_height=38)
            draw_typed_block(draw, (635, 240), "1. One calm, illustrated closet instead of messy e-commerce tabs.", t, 154.5, F_TYPE_SM, wrap_w, INK, 22.0, line_height=24)
            draw_typed_block(draw, (635, 320), "2. Honest textile & durability truth before you spend.", t, 160.5, F_TYPE_SM, wrap_w, INK, 22.0, line_height=24)
            draw_typed_block(draw, (635, 400), "3. Frictionless single-piece try-on + zero-waste Gemini architecture.", t, 166.5, F_TYPE_SM, wrap_w, SAGE_INK, 22.0, line_height=24)
            if t >= 172.0:
                draw.rounded_rectangle((635, 495, W - 105, 595), radius=20, fill=SAGE_BG, outline=SAGE, width=2)
                draw_typed_block(draw, (655, 520), "Slow Sunday · Buy less. Wear more. (Antigravity + Gemini 4 + Lyria 3.5)", t, 172.5, F_TYPE_SM, wrap_w - 30, SAGE_INK, 22.0, line_height=24, cursor_after_done=True)

        proc.stdin.write(canvas.tobytes())

    proc.stdin.close()
    stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg failed ({ret}): {stderr[-800:]}")
    print(f"Done! Saved {OUT_VIDEO} ({OUT_VIDEO.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
