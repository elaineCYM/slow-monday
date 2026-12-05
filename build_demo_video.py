"""Generate the 3-minute (180s) Slow Sunday hackathon demo video with exact 10s/50s/90s/30s pacing."""

import json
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
EVENTS_FILE = BASE_DIR / "demo_raw" / "ui_events.json"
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
        ("Built for anyone trading fast fashion for lasting, quality pieces.", 0.5, 22.0),
        ("Slow Sunday: paste any link -> illustrated wardrobe + 'Worth It?' audit.", 4.5, 22.0),

        # 0:10 - 1:00 (50s): Live feature demo + user story (unhurried Analyze + full-body Capsule)
        ("Before buying, they paste a link instead of juggling 20 tabs.", 10.2, 26.0),
        ("https://us.lskd.co/products/power-play-stitch-up-fleece-sweat-pant-pink-rose-scarlet", 13.0, 36.0),
        ("Already in her wardrobe? Slow Sunday skips re-rendering ($0).", 16.2, 26.0),
        ("She sorts by Tops First, then clicks Analyze to audit the garment.", 19.8, 26.0),
        ("Gemini 4 Hydrogen reviews the price-to-craft verdict: Fair for Craft.", 22.8, 24.0),
        ("Toggles Original Photo to inspect real seams, then reads full fabric specs:", 26.8, 24.0),
        ("Material durability (pilling risk), construction & 3-5 season lifespan.", 31.2, 24.0),
        ("In Capsule Wardrobe, default avatar wears black tee & joggers.", 36.6, 26.0),
        ("Mixes Seamless Top + Run Shorts -> clicks Step into Fitting Room.", 40.5, 26.0),
        ("Swaps to Oversized Hoodie + Pink Fleece Pant for a cozy look.", 47.0, 26.0),
        ("Swaps to Oversized Tee & toggles Tucked In / Tucked Out styling.", 53.2, 26.0),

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


def build_mouse_events() -> List[Tuple[float, int, int, str]]:
    """Load exact viewport coordinates so cursor, click ripple, audio & UI switch are 100% synced."""
    ev = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
    return [
        (12.9, *ev["url_input"], "Focus URL"),
        (16.0, *ev["illustrate_btn"], "Click Illustrate"),
        (19.8, *ev["sort_select"], "Sort: Tops First"),
        (22.5, *ev["pant_analyze"], "Click Analyze"),
        (26.5, *ev["mode_orig"], "Original Photo"),
        (36.5, *ev["tab_capsule"], "Capsule Wardrobe"),
        (40.8, *ev["pick_top1"], "Pick Top"),
        (42.1, *ev["pick_shorts"], "Pick Shorts"),
        (43.4, *ev["dress_btn"], "Step into Fitting Room"),
        (47.3, *ev["pick_hoodie"], "Pick Hoodie"),
        (48.6, *ev["pick_pant"], "Pick Sweat Pant"),
        (49.9, *ev["dress_btn_2"], "Step into Fitting Room"),
        (53.6, *ev["pick_tee"], "Pick Oversized Tee"),
        (54.9, *ev["tuck_in"], "Tucked In"),
        (56.2, *ev["dress_btn_3"], "Step into Fitting Room"),
    ]


def cursor_pos_at(t: float, events: List[Tuple[float, int, int, str]]) -> Tuple[int, int]:
    """Smoothly interpolate mouse cursor between click targets."""
    if t <= events[0][0]:
        return events[0][1], events[0][2]
    for i in range(len(events) - 1):
        t0, x0, y0, _ = events[i]
        t1, x1, y1, _ = events[i + 1]
        if t0 <= t <= t1:
            move_start = max(t0 + 0.15, t1 - 0.45)
            if t < move_start:
                return x0, y0
            u = min(1.0, (t - move_start) / max(0.01, t1 - move_start))
            u = u * u * (3.0 - 2.0 * u)
            return int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u)
    return events[-1][1], events[-1][2]


def draw_cursor_and_clicks(draw: ImageDraw.ImageDraw, t: float, events: List[Tuple[float, int, int, str]]) -> None:
    """Draw a pointer cursor and expanding click ripple + pill badge on clicks."""
    cx, cy = cursor_pos_at(t, events)

    for ts, ex, ey, label in events:
        dt = t - ts
        if 0.0 <= dt <= 0.55:
            p = dt / 0.55
            r = int(8 + 26 * p)
            draw.ellipse((ex - r, ey - r, ex + r, ey + r), outline=SAGE, width=3)
            if dt <= 0.48:
                bw = int(draw.textlength(label, font=F_SMALL)) + 20
                bx = min(W - bw - 20, ex + 16)
                by = max(20, ey - 32)
                draw.rounded_rectangle((bx, by, bx + bw, by + 26), radius=13, fill=TERM_BG)
                draw.text((bx + 10, by + 5), label, font=F_SMALL, fill=TERM_TEXT)

    poly = [
        (cx, cy),
        (cx, cy + 20),
        (cx + 5, cy + 15),
        (cx + 10, cy + 24),
        (cx + 13, cy + 22),
        (cx + 8, cy + 13),
        (cx + 15, cy + 13),
    ]
    draw.polygon(poly, fill=CARD, outline=INK)


def main() -> None:
    print("Loading real UI captures & generating 180s keyclick + mouse audio...")
    mouse_events = build_mouse_events()
    clicks = collect_all_keystrokes() + [ev[0] for ev in mouse_events]
    generate_keyclicks_wav(clicks, CLICKS_WAV)

    ui_landing = load_ui("01_landing.png")
    type_frames = [load_ui(p.name) for p in sorted(UI_DIR.glob("02_type_*.png"))]
    ui_banner = load_ui("03_submitted_banner.png")
    ui_sorted = load_ui("03b_sorted_tops.png")
    ui_before_analyze = load_ui("03c_before_analyze.png")
    ui_drawer_illus = load_ui("04_drawer_illus.png")
    ui_drawer_orig = load_ui("05_drawer_orig.png")
    ui_drawer_mat = load_ui("05b_drawer_material.png")
    ui_before_capsule = load_ui("05b_before_capsule.png")
    ui_cap_def = load_ui("06_capsule_default.png")
    ui_mix_s1a = load_ui("07_mix_s1a.png")
    ui_mix_s1b = load_ui("07_mix_s1b.png")
    ui_mix_l1 = load_ui("07_mix_look1.png")
    ui_mix_s2a = load_ui("08_mix_s2a.png")
    ui_mix_s2b = load_ui("08_mix_s2b.png")
    ui_mix_l2 = load_ui("08_mix_look2.png")
    ui_mix_s3a = load_ui("09_mix_s3a.png")
    ui_mix_tucked = load_ui("09_mix_tucked_in.png")
    ui_mix_l3 = load_ui("09_mix_look3.png")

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
            draw_typed_block(draw, (W // 2, 230), "Built for anyone trading fast fashion for lasting, quality pieces.", t, 0.5, F_TYPE_MD, 960, INK, 22.0, line_height=30, centered=True)
            if t >= 4.2:
                draw.rounded_rectangle((140, 340, W - 140, 455), radius=26, fill=SAGE_BG, outline=SAGE, width=2)
                draw_typed_block(draw, (W // 2, 378), "Slow Sunday: paste any link -> illustrated wardrobe + 'Worth It?' audit.", t, 4.5, F_TYPE_MD, 900, SAGE_INK, 22.0, line_height=30, cursor_after_done=True, centered=True)

        elif t < 60.0:
            # 0:10 - 1:00 (50s): Frame-accurate Live Demo (unhurried Analyze + full-body Capsule)
            if t < 16.0:
                if t < 13.0:
                    canvas = ui_landing.copy()
                else:
                    frac = (t - 13.0) / (16.0 - 13.0)
                    idx = min(len(type_frames) - 1, int(frac * len(type_frames)))
                    canvas = type_frames[idx].copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "User Story", "Before buying, they paste a link instead of juggling 20 tabs.", t, 10.2, 26.0)
            elif t < 19.8:
                canvas = ui_banner.copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "Zero-Token Cache", "Already in her wardrobe? Slow Sunday skips re-rendering ($0).", t, 16.2, 26.0)
            elif t < 22.5:
                canvas = ui_sorted.copy() if t < 21.2 else ui_before_analyze.copy()
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, "Sort & Inspect", "She sorts by Tops First, then clicks Analyze to audit the garment.", t, 19.8, 26.0)
            elif t < 36.5:
                if t < 26.5:
                    canvas = ui_drawer_illus.copy()
                    tag = "Craft & Price Note"
                    cap = "Gemini 4 Hydrogen reviews the price-to-craft verdict: Fair for Craft."
                    cstart = 22.8
                elif t < 30.0:
                    canvas = ui_drawer_orig.copy()
                    tag = "Original Photo"
                    cap = "Toggles Original Photo to inspect real seams, then reads full fabric specs:"
                    cstart = 26.8
                else:
                    canvas = ui_drawer_mat.copy()
                    tag = "Material & Durability"
                    cap = "Material durability (pilling risk), construction & 3-5 season lifespan."
                    cstart = 31.2
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, tag, cap, t, cstart, 24.0)
            else:
                if t < 40.8:
                    canvas = ui_before_capsule.copy() if t < 37.0 else ui_cap_def.copy()
                    tag = "Capsule Wardrobe"
                    cap = "In Capsule Wardrobe, default avatar wears black tee & joggers."
                    cstart = 36.6
                elif t < 47.3:
                    if t < 42.1:
                        canvas = ui_mix_s1a.copy()
                    elif t < 43.4:
                        canvas = ui_mix_s1b.copy()
                    else:
                        canvas = ui_mix_l1.copy()
                    tag = "Mix & Match · Look 1"
                    cap = "Mixes Seamless Top + Run Shorts -> clicks Step into Fitting Room."
                    cstart = 40.5
                elif t < 53.6:
                    if t < 48.6:
                        canvas = ui_mix_s2a.copy()
                    elif t < 49.9:
                        canvas = ui_mix_s2b.copy()
                    else:
                        canvas = ui_mix_l2.copy()
                    tag = "Mix & Match · Look 2"
                    cap = "Swaps to Oversized Hoodie + Pink Fleece Pant for a cozy look."
                    cstart = 47.0
                else:
                    if t < 54.9:
                        canvas = ui_mix_s3a.copy()
                    elif t < 56.2:
                        canvas = ui_mix_tucked.copy()
                    else:
                        canvas = ui_mix_l3.copy()
                    tag = "Mix & Match · Tucked In/Out"
                    cap = "Swaps to Oversized Tee & toggles Tucked In / Tucked Out styling."
                    cstart = 53.2
                draw = ImageDraw.Draw(canvas)
                draw_caption_bar(draw, tag, cap, t, cstart, 26.0)
            draw_cursor_and_clicks(draw, t, mouse_events)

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
