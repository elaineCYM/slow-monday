"""FastAPI backend for Slow Sunday — intentional wardrobe curation."""

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from gemini_service import (
    GeminiPipelineError,
    analyze_garment_craft,
    download_first_valid_image,
    extract_product_from_url,
    illustrate_garment,
    render_avatar_outfit,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "wardrobe.json"
CAPSULE_FILE = BASE_DIR / "data" / "capsules.json"
URL_CACHE_FILE = BASE_DIR / "data" / "url_cache.json"
MEDIA_DIR = BASE_DIR / "static" / "media"


class _InFlightEntry:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: Optional[Dict[str, Any]] = None
        self.error: Optional[Exception] = None


_IN_FLIGHT_LOCK = threading.Lock()
_IN_FLIGHT: Dict[str, _InFlightEntry] = {}


def _run_deduped(key: str, fn):
    """Ensure concurrent requests for the same key share a single Gemini execution."""
    with _IN_FLIGHT_LOCK:
        entry = _IN_FLIGHT.get(key)
        if entry is None:
            entry = _InFlightEntry()
            _IN_FLIGHT[key] = entry
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        entry.event.wait()
        if entry.error is not None:
            raise entry.error
        return entry.result

    try:
        entry.result = fn()
        return entry.result
    except Exception as exc:
        entry.error = exc
        raise
    finally:
        with _IN_FLIGHT_LOCK:
            _IN_FLIGHT.pop(key, None)
        entry.event.set()

app = FastAPI(title="Slow Sunday")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


class IllustrateUrlRequest(BaseModel):
    url: str


class StatusUpdateRequest(BaseModel):
    status: str


class CapsuleTryOnRequest(BaseModel):
    item_ids: List[str]
    name: Optional[str] = None
    tuck_style: str = "untucked"


class CategoryUpdateRequest(BaseModel):
    category: str


VALID_CATEGORIES = ("top", "bottom", "layer", "dress", "shoes", "accessory")


def _infer_category(title: str, description: str = "") -> str:
    """Infer a wardrobe category for legacy items without an explicit tag."""
    for source in (title.lower(), f"{title} {description}".lower()):
        if re.search(r"\b(pants?|trousers?|jeans?|denim|skirts?|shorts|leggings?|trackpants?|sweat\s*pants?)\b", source):
            return "bottom"
        if re.search(r"\b(jackets?|coats?|trench|cardigans?|blazers?|vests?|parkas?)\b", source):
            return "layer"
        if re.search(r"\b(dress|dresses|jumpsuits?|rompers?)\b", source):
            return "dress"
        if re.search(r"\b(shoes?|loafers?|sneakers?|boots?|sandals?|heels?)\b", source):
            return "shoes"
        if re.search(r"\b(totes?|bags?|scarves|scarf|hats?|caps?|belts?|beanies?)\b", source):
            return "accessory"
        if re.search(r"\b(tops?|tees?|t-shirts?|shirts?|blouses?|hoodies?|sweaters?|tanks?|camis?)\b", source):
            return "top"
    return "top"


def _seed_items() -> List[Dict[str, Any]]:
    """Return initial wardrobe data featuring the verified sample hoodie."""
    now = int(time.time())
    return [
        {
            "id": "sample-lskd-hoodie",
            "url": "https://us.lskd.co/products/bcam-unisex-oversized-hoodie-black/womens",
            "title": "BCAM Unisex Oversized Hoodie - Black",
            "brand": "LSKD",
            "price": "$98",
            "material": "70% Cotton, 30% Polyester",
            "category": "top",
            "description": "Oversized fleece hoodie with overlap hood, rib cuffs and hem, front kangaroo pocket, and 'WE RISE BY LIFTING OTHERS' chest print.",
            "status": "considering",
            "added_at": now - 3 * 86400,
            "original_image": "/static/media/sample_hoodie_orig.jpg",
            "illustrated_image": "/static/media/sample_hoodie_illus.jpg",
            "analysis": None,
        }
    ]


def _load_items() -> List[Dict[str, Any]]:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        items = _seed_items()
        _save_items(items)
        return items
    items = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    changed = False
    for item in items:
        if item.get("category") not in VALID_CATEGORIES:
            item["category"] = _infer_category(item.get("title", ""), item.get("description", ""))
            changed = True
    if changed:
        _save_items(items)
    return items


def _save_items(items: List[Dict[str, Any]]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _load_url_cache() -> Dict[str, Dict[str, Any]]:
    URL_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not URL_CACHE_FILE.exists():
        return {}
    return json.loads(URL_CACHE_FILE.read_text(encoding="utf-8"))


def _save_url_cache(cache: Dict[str, Dict[str, Any]]) -> None:
    URL_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    URL_CACHE_FILE.write_text(json.dumps(cache, indent=2), encoding="utf-8")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/items")
def list_items() -> List[Dict[str, Any]]:
    return _load_items()


def _normalize_url(url: str) -> str:
    """Normalize a product URL for duplicate detection (ignoring trailing slashes & tracking params)."""
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    tracking_prefixes = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "srsltid")
    kept_params = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith(tracking_prefixes)
    ]
    query = urlencode(sorted(kept_params))
    return urlunparse((scheme, netloc, path, "", query, ""))


@app.post("/api/illustrate-url")
def illustrate_from_url(payload: IllustrateUrlRequest) -> Dict[str, Any]:
    url = payload.url.strip()
    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Please enter a valid http(s) product link.")

    norm_url = _normalize_url(url)

    def _execute() -> Dict[str, Any]:
        items = _load_items()
        existing = next((i for i in items if _normalize_url(i.get("url", "")) == norm_url), None)
        if existing:
            return {**existing, "already_exists": True}

        try:
            meta = extract_product_from_url(url)
            item_id = uuid.uuid4().hex[:10]
            orig_path = MEDIA_DIR / f"{item_id}_orig.jpg"
            illus_path = MEDIA_DIR / f"{item_id}_illus.jpg"

            download_first_valid_image(meta.get("image_urls", []), orig_path)
            illustrate_garment(
                original_image=orig_path,
                output_image=illus_path,
                title=meta.get("title", "Garment"),
                description=meta.get("description", ""),
            )
        except GeminiPipelineError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        new_item = {
            "id": item_id,
            "url": url,
            "title": meta.get("title", "Untitled Piece"),
            "brand": meta.get("brand", "Unknown"),
            "price": meta.get("price", "—"),
            "material": meta.get("material", "Not listed"),
            "category": meta.get("category") if meta.get("category") in VALID_CATEGORIES else _infer_category(meta.get("title", ""), meta.get("description", "")),
            "description": meta.get("description", ""),
            "status": "considering",
            "added_at": int(time.time()),
            "original_image": f"/static/media/{orig_path.name}",
            "illustrated_image": f"/static/media/{illus_path.name}",
            "analysis": None,
        }
        items = _load_items()
        items.insert(0, new_item)
        _save_items(items)
        return {**new_item, "already_exists": False}

    return _run_deduped(f"illustrate:{norm_url}", _execute)


@app.post("/api/items/{item_id}/analyze")
def analyze_item(item_id: str) -> Dict[str, Any]:
    items = _load_items()
    target = next((i for i in items if i["id"] == item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Item not found.")

    if target.get("analysis"):
        return target["analysis"]

    orig_rel = target["original_image"].lstrip("/")
    orig_path = BASE_DIR / orig_rel
    if not orig_path.exists():
        raise HTTPException(status_code=404, detail="Original product image missing.")

    try:
        analysis = analyze_garment_craft(
            original_image=orig_path,
            title=target["title"],
            brand=target["brand"],
            price=target["price"],
            material=target["material"],
            description=target["description"],
        )
    except GeminiPipelineError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    target["analysis"] = analysis
    _save_items(items)
    return analysis


@app.patch("/api/items/{item_id}/status")
def update_status(item_id: str, payload: StatusUpdateRequest) -> Dict[str, Any]:
    if payload.status not in ("considering", "owned"):
        raise HTTPException(status_code=400, detail="Status must be 'considering' or 'owned'.")
    items = _load_items()
    target = next((i for i in items if i["id"] == item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Item not found.")
    target["status"] = payload.status
    _save_items(items)
    return target


@app.delete("/api/items/{item_id}")
def delete_item(item_id: str) -> Dict[str, str]:
    items = _load_items()
    target = next((i for i in items if i["id"] == item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Item not found.")
    filtered = [i for i in items if i["id"] != item_id]
    _save_items(filtered)
    return {"status": "deleted"}


def _load_capsules() -> List[Dict[str, Any]]:
    CAPSULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not CAPSULE_FILE.exists():
        return []
    return json.loads(CAPSULE_FILE.read_text(encoding="utf-8"))


def _save_capsules(looks: List[Dict[str, Any]]) -> None:
    CAPSULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CAPSULE_FILE.write_text(json.dumps(looks, indent=2), encoding="utf-8")


@app.get("/api/capsule/looks")
def list_capsule_looks() -> List[Dict[str, Any]]:
    return _load_capsules()


@app.patch("/api/items/{item_id}/category")
def update_category(item_id: str, payload: CategoryUpdateRequest) -> Dict[str, Any]:
    if payload.category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Category must be one of: {', '.join(VALID_CATEGORIES)}")
    items = _load_items()
    target = next((i for i in items if i["id"] == item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Item not found.")
    target["category"] = payload.category
    _save_items(items)
    return target


@app.post("/api/capsule/try-on")
def capsule_try_on(payload: CapsuleTryOnRequest) -> Dict[str, Any]:
    if not payload.item_ids:
        raise HTTPException(status_code=400, detail="Select at least 1 piece to render.")

    items = _load_items()
    by_id = {i["id"]: i for i in items}
    selected = [by_id[i] for i in payload.item_ids if i in by_id]
    if not selected:
        raise HTTPException(status_code=404, detail="Selected wardrobe pieces not found.")

    cats = [i.get("category", "top") for i in selected]
    if len(cats) != len(set(cats)):
        raise HTTPException(status_code=400, detail="Only one piece per category (e.g. one top, one bottom, one layer) is allowed.")

    combo_key = sorted(i["id"] for i in selected)
    tuck_style = payload.tuck_style if payload.tuck_style in ("tucked", "untucked") else "untucked"

    def _execute_try_on() -> Dict[str, Any]:
        looks = _load_capsules()
        existing = next(
            (
                l for l in looks
                if sorted(l.get("item_ids", [])) == combo_key
                and l.get("tuck_style", "untucked") == tuck_style
            ),
            None,
        )
        if existing:
            return existing

        item_paths: List[Path] = []
        item_titles: List[str] = []
        for item in selected:
            orig_path = BASE_DIR / item["original_image"].lstrip("/")
            if orig_path.exists():
                item_paths.append(orig_path)
                item_titles.append(item["title"])

        if not item_paths:
            raise HTTPException(status_code=404, detail="Original product images not found for selected items.")

        look_id = uuid.uuid4().hex[:10]
        out_path = MEDIA_DIR / f"capsule_{look_id}.jpg"
        try:
            render_avatar_outfit(
                item_images=item_paths,
                item_titles=item_titles,
                output_image=out_path,
                selected_categories=cats,
                tuck_style=tuck_style,
            )
        except GeminiPipelineError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        look_name = (payload.name or "").strip() or f"Capsule Look #{len(looks) + 1}"
        new_look = {
            "id": look_id,
            "name": look_name,
            "item_ids": combo_key,
            "item_titles": item_titles,
            "tuck_style": tuck_style,
            "avatar_image": f"/static/media/{out_path.name}",
            "created_at": int(time.time()),
        }
        looks.insert(0, new_look)
        _save_capsules(looks)
        return new_look

    return _run_deduped(f"capsule:{','.join(combo_key)}:{tuck_style}", _execute_try_on)


@app.delete("/api/capsule/looks/{look_id}")
def delete_capsule_look(look_id: str) -> Dict[str, str]:
    looks = _load_capsules()
    filtered = [l for l in looks if l["id"] != look_id]
    if len(filtered) == len(looks):
        raise HTTPException(status_code=404, detail="Capsule look not found.")
    _save_capsules(filtered)
    return {"status": "deleted"}
