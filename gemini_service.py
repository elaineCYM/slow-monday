"""Gemini CLI wrapper for product extraction, painterly illustration, and craft analysis."""

import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
STYLE_REF_PATH = BASE_DIR / "static" / "media" / "style_ref.jpg"
GEMINI_BIN = os.environ.get("GEMINI_API_BIN", "gemini-api")


class GeminiPipelineError(RuntimeError):
    """Raised when a Gemini CLI step or image download fails."""


def _run_gemini(args: List[str], stdin_text: Optional[str] = None, timeout: int = 120) -> str:
    """Execute the gemini-api CLI and return stdout, raising a clear error on failure."""
    cmd = [GEMINI_BIN] + args
    proc = subprocess.run(
        cmd,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Unknown gemini-api error").strip()
        raise GeminiPipelineError(err)
    return proc.stdout.strip()


def extract_product_from_url(url: str) -> Dict[str, Any]:
    """Use Gemini url_context + google_search to extract structured product details and image URLs."""
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "brand": {"type": "string"},
            "price": {"type": "string"},
            "material": {"type": "string"},
            "category": {
                "type": "string",
                "enum": ["top", "bottom", "layer", "dress", "shoes", "accessory"],
            },
            "description": {"type": "string"},
            "image_urls": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "brand", "price", "material", "category", "description", "image_urls"],
    }
    body = {
        "tools": [{"type": "url_context"}, {"type": "google_search"}],
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        },
        "store": False,
    }
    prompt = (
        f"Extract the clothing product details from this URL: {url}\n"
        "Return exact product title, brand, price (with currency symbol), material/fabric composition "
        "(or 'Not listed' if unavailable), category ('top', 'bottom', 'layer' for jackets/coats/cardigans, "
        "'dress', 'shoes', or 'accessory'), key construction/fit description, and direct CDN image URLs "
        "(prioritizing clean front-facing garment photos)."
    )
    raw = _run_gemini(
        ["generate", prompt, "-m", "gemini-4-neon", "--stream=false", "--jq",
         '[.steps[]? | select(.type=="model_output") | .content[]? | select(.type=="text") | .text] | join("")',
         "--body", json.dumps(body)],
        timeout=120,
    )
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GeminiPipelineError(f"Failed to parse product JSON: {raw[:200]}") from exc


def download_first_valid_image(urls: List[str], dest_path: Path) -> Path:
    """Download the first reachable product image URL to dest_path."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    last_err = None
    for img_url in urls:
        if not img_url or not img_url.startswith("http"):
            continue
        try:
            req = urllib.request.Request(img_url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
                if len(data) > 2000:
                    dest_path.write_bytes(data)
                    return dest_path
        except Exception as exc:
            last_err = exc
            continue
    raise GeminiPipelineError(f"Could not download product image from extracted URLs ({last_err})")


def illustrate_garment(original_image: Path, output_image: Path, title: str, description: str) -> Path:
    """Render the real product photo in the Slow Sunday painterly hanger style with 99% fidelity."""
    prompt = (
        f"Extract ONLY the garment ({title}) from the first image and hang it neatly on a warm wooden hanger "
        "on a small wooden wall peg, rendered in the exact painterly editorial illustration style, warm sunlit "
        "cream plaster background, and soft dappled leaf shadows of the second image. "
        "Preserve 99% accuracy to the real product in the first image: exact silhouette, collar/neckline, "
        "sleeves, pockets, buttons/zippers, true color, fabric texture, and any prints, graphics, or text. "
        f"Product context: {description[:300]}. "
        "Remove any person, mannequin, and original background completely. No UI text or buttons."
    )
    body = json.dumps({"response_format": {"mime_type": "image/jpeg"}})
    _run_gemini(
        [
            "image",
            prompt,
            "-m", "gemini-nano-banana-2.1",
            "-i", str(original_image),
            "-i", str(STYLE_REF_PATH),
            "--aspect-ratio", "3:4",
            "--body", body,
            "--out", str(output_image),
        ],
        timeout=150,
    )
    if not output_image.exists():
        raise GeminiPipelineError("Gemini did not produce an illustrated image file.")
    return output_image


def render_avatar_outfit(
    item_images: List[Path],
    item_titles: List[str],
    output_image: Path,
    selected_categories: Optional[List[str]] = None,
    tuck_style: str = "untucked",
) -> Path:
    """Dress the Slow Sunday mirror avatar in the selected wardrobe items with 99% garment accuracy."""
    pieces_list = ", ".join(item_titles)
    cats = set(selected_categories or [])
    defaults: List[str] = []
    if "dress" not in cats:
        if "top" not in cats:
            defaults.append("a simple, well-fitted plain black crew-neck t-shirt")
        if "bottom" not in cats:
            defaults.append("relaxed black joggers")
    if "shoes" not in cats:
        defaults.append("clean neutral sneakers")
    defaults_clause = (
        f"For any missing garment slot, pair cleanly with {', '.join(defaults)}. "
        if defaults
        else ""
    )
    tuck_clause = ""
    if "dress" not in cats:
        if tuck_style == "tucked":
            tuck_clause = "Style the top neatly tucked into the waistband of the bottoms so the waistband is clearly visible. "
        else:
            tuck_clause = (
                "IMPORTANT: Leave the top completely UNTUCKED, hanging loose and naturally outside the bottoms "
                "so its bottom hem completely covers the waistband and upper hip—do NOT tuck or French-tuck any part of the top into the bottoms. "
            )

    prompt = (
        "Using the first image as the exact art style, lighting, cozy sunlit room, arched wooden floor mirror, "
        "and recurring woman avatar reference, show ONLY the full-length arched wooden mirror (no clothing rack on the side, "
        "no UI text or buttons) with the woman standing naturally inside the mirror wearing the exact garment(s) "
        f"from the remaining reference image(s): {pieces_list}. "
        "Preserve 99% fidelity to each selected garment's exact silhouette, color, fabric texture, fit, and any prints/graphics/text. "
        f"{defaults_clause}{tuck_clause}Keep the warm sunlit cream plaster wall and dappled leaf shadows."
    )
    args = [
        "image",
        prompt,
        "-m", "gemini-nano-banana-2.1",
        "-i", str(STYLE_REF_PATH),
    ]
    for img_path in item_images[:6]:
        args.extend(["-i", str(img_path)])
    args.extend([
        "--aspect-ratio", "3:4",
        "--body", json.dumps({"response_format": {"mime_type": "image/jpeg"}}),
        "--out", str(output_image),
    ])
    _run_gemini(args, timeout=160)
    if not output_image.exists():
        raise GeminiPipelineError("Gemini did not produce an avatar try-on image.")
    return output_image


def analyze_garment_craft(
    original_image: Path,
    title: str,
    brand: str,
    price: str,
    material: str,
    description: str,
) -> Dict[str, Any]:
    """Analyze durability, material quality, and cutting relative to price point."""
    schema = {
        "type": "object",
        "properties": {
            "verdict_label": {"type": "string"},
            "verdict_tone": {"type": "string", "enum": ["good", "warn"]},
            "verdict_summary": {"type": "string"},
            "material_durability": {"type": "string"},
            "cutting_construction": {"type": "string"},
            "care_lifespan": {"type": "string"},
        },
        "required": [
            "verdict_label",
            "verdict_tone",
            "verdict_summary",
            "material_durability",
            "cutting_construction",
            "care_lifespan",
        ],
    }
    body = {
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        },
        "store": False,
    }
    prompt = (
        "You are a knowledgeable, honest tailor helping a shopper decide whether to buy a garment intentionally.\n"
        f"Product: {title} by {brand}\n"
        f"Price: {price}\n"
        f"Listed Material: {material}\n"
        f"Description: {description}\n\n"
        "Inspect the attached product photo and specs. Evaluate:\n"
        "1. verdict_label: short 2-3 word badge (e.g., 'Thoughtful Value', 'Fair for Craft', 'Steep for Material', 'Needs Spec Check').\n"
        "2. verdict_tone: 'good' if fair/good value for the material and cut, 'warn' if overpriced for synthetic/simple cut or specs are missing.\n"
        "3. verdict_summary: 1-2 honest sentences weighing price against fabric & construction.\n"
        "4. material_durability: fiber longevity, pilling/shrinkage/breathability; explicitly note if composition is missing.\n"
        "5. cutting_construction: silhouette, seams, lining, hardware, drape visible in the photo.\n"
        "6. care_lifespan: concise care note + estimated seasons (e.g. 'Cold wash, line dry · Est. 4–5 seasons')."
    )
    raw = _run_gemini(
        [
            "generate",
            prompt,
            "-m", "gemini-4-hydrogen",
            "-i", str(original_image),
            "--stream=false",
            "--jq",
            '[.steps[]? | select(.type=="model_output") | .content[]? | select(.type=="text") | .text] | join("")',
            "--body", json.dumps(body),
        ],
        timeout=90,
    )
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GeminiPipelineError(f"Failed to parse analysis JSON: {raw[:200]}") from exc
