"""Screen overlay drawing and highlighting tools emitted via the WebSocket bridge."""

from __future__ import annotations

import base64
import io
import json
import os
from typing import Optional
import urllib.parse

import requests
from PIL import Image

_UNAVAILABLE_MSG = "Screen overlay bridge is unavailable."
_VISUAL_KINDS = (
    "card", "steps", "flow", "mindmap", "table", "bars", "timeline", "model3d", "photo",
    "graph", "sources", "clip", "map",
)
_POINT_STYLE_MAP = {
    "box": "ring",
    "ring": "ring",
    "spotlight": "spotlight",
    "highlight": "highlight",
    "underline": "underline",
    "strike": "strike",
    "circle": "circle",
}
_MAX_PHOTO_BYTES = 900 * 1024
_USER_AGENT = "YumAssistant/1.0"
_WIKI_USER_AGENT = "YumAssistant/1.0 (https://github.com)"


def _emit(action: str, payload: dict) -> bool:
    """Emit an overlay command through the Yum WebSocket bridge."""
    try:
        from server.bridge import get_bridge

        get_bridge().emit_overlay(action, payload)
        return True
    except Exception:
        return False


def _clamp_duration(duration_seconds: int) -> int:
    """Clamp overlay duration to 1..60 seconds."""
    return max(1, min(60, int(duration_seconds)))


def overlay_draw_box(
    x: int,
    y: int,
    width: int,
    height: int,
    label: str = "",
    color: str = "#ffffff",
    duration_seconds: int = 12,
) -> str:
    """Draw a highlight box on the screen overlay."""
    x = max(0, int(x))
    y = max(0, int(y))
    width = max(10, int(width))
    height = max(10, int(height))
    duration = _clamp_duration(duration_seconds)
    clean_label = str(label)[:80]

    payload = {
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "label": clean_label,
        "color": str(color),
        "duration_ms": int(duration * 1000),
    }
    if not _emit("draw_box", payload):
        return _UNAVAILABLE_MSG
    return f"Drew highlight box at ({x}, {y}) size {width}x{height} for {duration}s."


def overlay_draw_arrow(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    label: str = "",
    color: str = "#f59e0b",
    duration_seconds: int = 12,
) -> str:
    """Draw an arrow from (x1, y1) to (x2, y2) on the screen overlay."""
    x1 = max(0, int(x1))
    y1 = max(0, int(y1))
    x2 = max(0, int(x2))
    y2 = max(0, int(y2))
    duration = _clamp_duration(duration_seconds)
    clean_label = str(label)[:80]

    payload = {
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "label": clean_label,
        "color": str(color),
        "duration_ms": int(duration * 1000),
    }
    if not _emit("draw_arrow", payload):
        return _UNAVAILABLE_MSG
    return f"Drew arrow from ({x1}, {y1}) to ({x2}, {y2}) for {duration}s."


def overlay_draw_text(
    x: int,
    y: int,
    text: str,
    color: str = "#ffffff",
    duration_seconds: int = 12,
) -> str:
    """Draw a text callout at (x, y) on the screen overlay."""
    if not text or not str(text).strip():
        return "I need text to draw on the screen."

    x = max(0, int(x))
    y = max(0, int(y))
    duration = _clamp_duration(duration_seconds)
    clean_text = str(text)[:180]

    payload = {
        "x": x,
        "y": y,
        "text": clean_text,
        "color": str(color),
        "duration_ms": int(duration * 1000),
    }
    if not _emit("draw_text", payload):
        return _UNAVAILABLE_MSG
    return f"Drew text at ({x}, {y}) for {duration}s."


def overlay_point_at(
    target: str,
    label: str = "",
    style: str = "box",
    duration_seconds: int = 12,
) -> str:
    """Locate a visible UI element or object on screen with Gemini Vision and highlight it."""
    clean_target = str(target or "").strip()
    if not clean_target:
        return "I need a target description to point at."

    from config import GEMINI_API_KEY, GEMINI_MODEL
    from tools.vision_tools import capture_screenshot

    if not GEMINI_API_KEY:
        return "Gemini API key is not configured for screen localization."

    model = GEMINI_MODEL or "gemini-3.5-flash-lite"
    screenshot_path = ""
    try:
        screenshot_path = capture_screenshot()
        with Image.open(screenshot_path) as img:
            rgb = img.convert("RGB")
            if rgb.width > 1280:
                new_h = max(1, int(round(rgb.height * (1280 / rgb.width))))
                rgb = rgb.resize((1280, new_h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85)
            encoded_image = base64.b64encode(buf.getvalue()).decode("ascii")

        prompt = (
            f'Locate every matching bounding box for "{clean_target}" in this screenshot (up to 6 matches).\n'
            'Return ONLY JSON: {"found": true/false, "boxes": [{"box_2d": [ymin, xmin, ymax, xmax], "label": "short label"}]}\n'
            "where ymin, xmin, ymax, xmax are integers on a 0..1000 scale (0=top/left edge of the full image, 1000=bottom/right edge).\n"
            "If the user asks for a single object, return just 1 box. If they ask for multiple (e.g. 'all white cats'), return all of them.\n"
            "Be tightly accurate to each visible object itself (not surrounding thumbnails or neighbors)."
        )
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": GEMINI_API_KEY},
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": "image/jpeg", "data": encoded_image}},
                        ]
                    }
                ],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0.0,
                },
            },
            timeout=30,
        )
        response.raise_for_status()
        candidates = response.json().get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        raw_text = "\n".join(
            p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")
        ).strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`").lstrip("json").strip()
        parsed = json.loads(raw_text) if raw_text else {}
        if isinstance(parsed, list):
            parsed = parsed[0] if parsed and isinstance(parsed[0], dict) else {}
        if not isinstance(parsed, dict):
            parsed = {}
    except Exception as err:
        return f"Couldn't locate '{clean_target}' on screen ({err})."
    finally:
        if screenshot_path:
            try:
                os.remove(screenshot_path)
            except OSError:
                pass

    def _extract_box(raw_box) -> Optional[tuple[int, int, int, int]]:
        b = raw_box
        while isinstance(b, (list, tuple)) and len(b) > 0 and isinstance(b[0], (list, tuple)):
            b = b[0]
        if isinstance(b, (list, tuple)) and len(b) == 4:
            ymin, xmin, ymax, xmax = (int(round(float(v))) for v in b)
            if 0 <= xmin < xmax <= 1000 and 0 <= ymin < ymax <= 1000:
                return (xmin, ymin, xmax, ymax)
        return None

    valid_boxes = []
    try:
        raw_boxes = parsed.get("boxes")
        if isinstance(raw_boxes, list):
            for idx, entry in enumerate(raw_boxes[:6]):
                if isinstance(entry, dict):
                    coords = _extract_box(entry.get("box_2d"))
                    lbl = str(entry.get("label") or label or clean_target)[:60]
                else:
                    coords = _extract_box(entry)
                    lbl = str(label or clean_target)[:60]
                if coords:
                    xmin, ymin, xmax, ymax = coords
                    valid_boxes.append({
                        "x": xmin,
                        "y": ymin,
                        "width": xmax - xmin,
                        "height": ymax - ymin,
                        "label": lbl if (len(raw_boxes) == 1 or entry.get("label")) else f"{lbl} {idx + 1}",
                    })
        if not valid_boxes:
            coords = _extract_box(parsed.get("box_2d"))
            if not coords and any(k in parsed for k in ("xmin", "ymin", "xmax", "ymax")):
                xmin = int(round(float(parsed.get("xmin", 0))))
                ymin = int(round(float(parsed.get("ymin", 0))))
                xmax = int(round(float(parsed.get("xmax", 0))))
                ymax = int(round(float(parsed.get("ymax", 0))))
                if 0 <= xmin < xmax <= 1000 and 0 <= ymin < ymax <= 1000:
                    coords = (xmin, ymin, xmax, ymax)
            if coords:
                xmin, ymin, xmax, ymax = coords
                valid_boxes.append({
                    "x": xmin,
                    "y": ymin,
                    "width": xmax - xmin,
                    "height": ymax - ymin,
                    "label": (label or clean_target)[:80],
                })
    except (TypeError, ValueError):
        print(f"[OVERLAY POINT] Unparseable response for '{clean_target}': {raw_text[:200]}")
        return f"Couldn't locate '{clean_target}' on screen."

    found = bool(parsed.get("found", bool(valid_boxes)))
    if not found or not valid_boxes:
        print(f"[OVERLAY POINT] Not found/invalid box for '{clean_target}': parsed={parsed}")
        return f"Couldn't locate '{clean_target}' on screen."

    duration = max(1, min(60, int(duration_seconds)))
    mark_kind = _POINT_STYLE_MAP.get(str(style or "box").lower().strip(), "ring")
    first = valid_boxes[0]
    payload = {
        "x": first["x"],
        "y": first["y"],
        "width": first["width"],
        "height": first["height"],
        "boxes": valid_boxes,
        "normalized": True,
        "style": mark_kind,
        "label": (label or clean_target)[:80],
        "color": "#ffffff",
        "duration_ms": int(duration * 1000),
    }
    if not _emit("draw_box", payload):
        return _UNAVAILABLE_MSG
    if len(valid_boxes) > 1:
        return f"Highlighted {len(valid_boxes)} matches for '{clean_target}' on screen for {duration}s."
    return f"Highlighted '{clean_target}' on screen for {duration}s."


def overlay_clear() -> str:
    """Clear all active drawings from the screen overlay."""
    if not _emit("clear", {}):
        return _UNAVAILABLE_MSG
    return "Cleared screen overlay."


def _compute_visual_rect(
    place: str = "beside",
    preferred_w: int = 460,
    preferred_h: int = 380,
) -> dict:
    """Compute a screen rectangle for a visual overlay without overlapping the Dynamic Island or active window."""
    try:
        from tools.win32_utils import get_screen_bounds

        screen_w, screen_h = get_screen_bounds()
    except Exception:
        screen_w, screen_h = 1920, 1080

    geom = None
    try:
        from tools.vision_tools import get_active_window_geometry

        _, geom = get_active_window_geometry()
    except Exception:
        geom = None

    w = min(preferred_w, screen_w - 48)
    if place == "beside" and geom:
        right_space = screen_w - (geom["left"] + geom["width"]) - 36
        left_space = geom["left"] - 36
        if right_space >= 360:
            x = geom["left"] + geom["width"] + 20
            w = min(preferred_w, right_space)
        elif left_space >= 360:
            w = min(preferred_w, left_space)
            x = max(16, geom["left"] - w - 20)
        else:
            x = screen_w - w - 24
    elif place == "center":
        x = (screen_w - w) // 2
    else:
        x = screen_w - w - 24

    y = 84
    h = min(preferred_h, screen_h - 120)
    return {"x": int(max(16, x)), "y": int(y), "width": int(w), "height": int(h)}


def _download_image_data_url(
    url: str,
    user_agent: str = _USER_AGENT,
    timeout: int = 10,
) -> str:
    """Download an image URL (<= 900 KB) and return a base64 data URL, or empty string."""
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": user_agent},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return ""
        mime = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if not mime.startswith("image/"):
            return ""
        if not resp.content or len(resp.content) > _MAX_PHOTO_BYTES:
            return ""
        b64 = base64.b64encode(resp.content).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except Exception:
        return ""


def _fetch_wikipedia_summary_photo(title_query: str) -> tuple[str, str, str]:
    """Fetch a thumbnail or original image from Wikipedia's REST summary endpoint."""
    slug = urllib.parse.quote(title_query.strip().replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    resp = requests.get(url, headers={"User-Agent": _WIKI_USER_AGENT}, timeout=8)
    if resp.status_code != 200:
        return ("", "", "")
    data = resp.json()
    if not isinstance(data, dict):
        return ("", "", "")

    resolved_title = str(data.get("title") or title_query).strip() or title_query
    for key in ("thumbnail", "originalimage"):
        img_info = data.get(key)
        img_src = img_info.get("source") if isinstance(img_info, dict) else ""
        if img_src:
            data_url = _download_image_data_url(
                str(img_src),
                user_agent=_WIKI_USER_AGENT,
                timeout=10,
            )
            if data_url:
                return (data_url, resolved_title, "Wikipedia")
    return ("", "", "")


def _fetch_photo_data_url(query: str = "", image_url: str = "") -> tuple[str, str, str]:
    """Fetch a photo from a direct URL or Wikipedia and return (data_url, title, credit)."""
    clean_query = str(query or "").strip()
    clean_url = str(image_url or "").strip()
    try:
        if clean_url.startswith(("http://", "https://")):
            data_url = _download_image_data_url(clean_url, user_agent=_USER_AGENT, timeout=10)
            if data_url:
                return (data_url, clean_query or "Image", "Web")
            return ("", clean_query or "Image", "")

        if clean_query:
            data_url, title, credit = _fetch_wikipedia_summary_photo(clean_query)
            if data_url:
                return (data_url, title, credit)

            search_resp = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "opensearch",
                    "search": clean_query,
                    "limit": 1,
                    "format": "json",
                },
                headers={"User-Agent": _WIKI_USER_AGENT},
                timeout=8,
            )
            if search_resp.status_code == 200:
                search_data = search_resp.json()
                if (
                    isinstance(search_data, list)
                    and len(search_data) >= 2
                    and isinstance(search_data[1], list)
                    and search_data[1]
                ):
                    exact_title = str(search_data[1][0] or "").strip()
                    if exact_title:
                        data_url, title, credit = _fetch_wikipedia_summary_photo(exact_title)
                        if data_url:
                            return (data_url, title, credit)

            # Fallback to web image search (DDGS) for new products, cars, and recent topics
            try:
                from ddgs import DDGS
                results = DDGS().images(clean_query, max_results=5)
                for item in results or []:
                    img_url = str(item.get("image") or item.get("thumbnail") or "").strip()
                    if not img_url.startswith(("http://", "https://")):
                        continue
                    data_url = _download_image_data_url(img_url, user_agent=_USER_AGENT, timeout=8)
                    if data_url:
                        src_name = str(item.get("source") or "Web")[:24]
                        return (data_url, clean_query, src_name)
            except Exception:
                pass
    except Exception:
        pass
    return ("", clean_query, "")


def _parse_float_seq(vals: Optional[list], length: int) -> Optional[list]:
    """Convert a sequence of exact length to floats, or return None if invalid."""
    if not isinstance(vals, (list, tuple)) or len(vals) != length:
        return None
    try:
        return [float(v) for v in vals]
    except (TypeError, ValueError):
        return None


def _compute_map_view(pins: Optional[list]) -> Optional[list]:
    """Compute a padded [west, south, east, north] bounding box around map pins."""
    if not isinstance(pins, list) or not pins:
        return None
    lons, lats = [], []
    for p in pins:
        if not isinstance(p, dict):
            continue
        raw_lon = p.get("lon", p.get("lng"))
        raw_lat = p.get("lat")
        if raw_lon is None or raw_lat is None:
            continue
        try:
            lons.append(float(raw_lon))
            lats.append(float(raw_lat))
        except (TypeError, ValueError):
            continue
    if not lons or not lats:
        return None
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)
    pad_lon = max(12.0, (max_lon - min_lon) * 0.25)
    pad_lat = max(8.0, (max_lat - min_lat) * 0.25)
    return [
        round(max(-180.0, min_lon - pad_lon), 4),
        round(max(-80.0, min_lat - pad_lat), 4),
        round(min(180.0, max_lon + pad_lon), 4),
        round(min(85.0, max_lat + pad_lat), 4),
    ]


def overlay_explain(
    kind: str,
    title: str,
    items: Optional[list] = None,
    nodes: Optional[list] = None,
    links: Optional[list] = None,
    columns: Optional[list] = None,
    rows: Optional[list] = None,
    bars: Optional[list] = None,
    events: Optional[list] = None,
    parts: Optional[list] = None,
    say: str = "",
    accent: str = "#38bdf8",
    place: str = "beside",
    duration_seconds: int = 45,
    query: str = "",
    image_url: str = "",
    labels: Optional[list] = None,
    beats: Optional[list] = None,
    text: str = "",
    plots: Optional[list] = None,
    dots: Optional[list] = None,
    sources: Optional[list] = None,
    view: Optional[list] = None,
    pins: Optional[list] = None,
    routes: Optional[list] = None,
    x_range: Optional[list] = None,
    y_range: Optional[list] = None,
) -> str:
    """Display a Jarvis-powered animated visual diagram, photo, 3D WebGL model, timeline, or card on screen."""
    clean_kind = str(kind).lower().strip()
    if clean_kind not in _VISUAL_KINDS:
        clean_kind = "card"

    clean_title = str(title)[:80]
    duration = max(5, min(120, int(duration_seconds)))

    src = ""
    credit = ""
    if clean_kind == "photo":
        src, _, credit = _fetch_photo_data_url(query or str(title or ""), image_url)

    processed_beats = []
    if isinstance(beats, list) and beats:
        for raw_beat in beats:
            if not isinstance(raw_beat, dict):
                continue
            beat = dict(raw_beat)
            if str(beat.get("kind", "")).lower().strip() == "photo" and not beat.get("src"):
                b_src, _, b_credit = _fetch_photo_data_url(
                    str(beat.get("query") or beat.get("title") or clean_title),
                    str(beat.get("image_url") or ""),
                )
                beat["src"] = b_src
                if b_credit and not beat.get("credit"):
                    beat["credit"] = b_credit
            processed_beats.append(beat)

    win_rect = None
    try:
        from tools.vision_tools import get_active_window_geometry
        _, geom = get_active_window_geometry()
        if geom:
            win_rect = [int(geom["left"]), int(geom["top"]), int(geom["width"]), int(geom["height"])]
    except Exception:
        pass

    rect = _compute_visual_rect(
        place,
        preferred_w=520 if (clean_kind in ("flow", "mindmap", "table", "model3d", "timeline", "photo", "map", "graph") or processed_beats) else 440,
        preferred_h=440 if (clean_kind in ("flow", "mindmap", "model3d", "photo", "map", "graph") or processed_beats) else 360,
    )

    resolved_view = _parse_float_seq(view, 4)
    if resolved_view is None and clean_kind == "map":
        resolved_view = _compute_map_view(pins)

    payload = {
        "kind": clean_kind,
        "title": clean_title,
        "say": str(say or "")[:160],
        "text": str(text or "")[:1200],
        "items": list(items)[:10] if items else [],
        "nodes": list(nodes)[:10] if nodes else [],
        "links": list(links)[:16] if links else [],
        "columns": list(columns)[:5] if columns else [],
        "rows": list(rows)[:8] if rows else [],
        "bars": list(bars)[:8] if bars else [],
        "events": list(events)[:10] if events else [],
        "parts": list(parts)[:24] if parts else [],
        "plots": list(plots)[:8] if plots else [],
        "dots": list(dots)[:20] if dots else [],
        "sources": list(sources)[:8] if sources else [],
        "view": resolved_view,
        "pins": list(pins)[:20] if pins else [],
        "routes": list(routes)[:20] if routes else [],
        "x_range": _parse_float_seq(x_range, 2),
        "y_range": _parse_float_seq(y_range, 2),
        "src": src,
        "credit": credit,
        "labels": list(labels)[:12] if labels else [],
        "beats": processed_beats,
        "win": win_rect,
        "accent": str(accent),
        "duration_ms": int(duration * 1000),
        **rect,
    }
    if not _emit("draw_visual", payload):
        return _UNAVAILABLE_MSG
    return f"Displayed animated {clean_kind} '{clean_title}' on screen for {duration} seconds."
