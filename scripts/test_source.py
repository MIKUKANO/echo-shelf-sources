#!/usr/bin/env python3
"""Local live-API smoke test runner for declarative EchoShelf audio sources.

Reads optional credentials exclusively from environment variables (`ECHO_SHELF_COOKIE`
or `LRTS_COOKIE`) and never stores or prints raw cookies/tokens.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"


def _get_by_dot_path(obj: Any, path: str) -> Any:
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def _extract_field(item: Any, expr: str) -> Any:
    if not expr:
        return None
    if "," in expr and "|" not in expr:
        parts = []
        for sub in expr.split(","):
            val = _get_by_dot_path(item, sub.strip())
            if val is not None and str(val).strip():
                parts.append(str(val).strip())
        return parts
    for alt in expr.split("|"):
        val = _get_by_dot_path(item, alt.strip())
        if val is not None and str(val).strip() != "":
            return val
    return None


def _map_fields(item: Any, field_map: dict[str, str]) -> dict[str, Any]:
    fields = {"id": "id", "title": "title", **field_map}
    return {k: _extract_field(item, expr) for k, expr in fields.items()}


def _account_fields(payload: dict, fields: dict[str, str]) -> dict[str, Any]:
    values = {key: _extract_field(payload, path) for key, path in fields.items()}
    if "userId" in fields:
        uid = values["userId"]
        if (type(uid) not in (str, int) or str(uid).strip() == "null"
                or (str(uid).strip().lstrip("-").isdigit() and int(uid) <= 0)):
            raise RuntimeError("Missing user ID or guest session")
    return {k: v for k, v in values.items() if v is not None}


def _first_page(action: dict[str, Any]) -> dict[str, int]:
    size = min(action.get("pageSize", 20), action.get("maxPageSize", 50))
    return {"page": 1, "pageSize": size, "offset": 0}


def _render_url(base_url: str, path_tpl: str, params: dict[str, Any]) -> str:
    rendered = path_tpl
    for key, val in params.items():
        rendered = rendered.replace("{" + key + "}", urllib.parse.quote(str(val), safe=""))
    if rendered.startswith(("http://", "https://")):
        return rendered
    return base_url.rstrip("/") + "/" + rendered.lstrip("/")


def _http_get_json(url: str, headers: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object from {url}, got {type(data).__name__}")
    return data


def _check_response_status(payload: dict[str, Any], rules: dict[str, Any], label: str) -> None:
    status_field = rules.get("statusField")
    if not status_field:
        return
    status_val = _get_by_dot_path(payload, status_field)
    success_vals = rules.get("successValues") or [0, "0"]
    if status_val not in success_vals:
        msg_field = rules.get("messageField", "msg")
        msg = _get_by_dot_path(payload, msg_field) or ""
        raise RuntimeError(f"{label} failed: status={status_val!r}, msg={msg!r}")


def _build_headers(manifest: dict[str, Any], cookie: str) -> dict[str, str]:
    headers = dict(manifest.get("headers") or {})
    if cookie:
        auth = manifest.get("auth") or {}
        cookie_header = auth.get("cookieHeader") or "Cookie"
        headers[cookie_header] = cookie
    return headers


def _resolve_quality_param(playback: dict[str, Any], quality_id: str | None) -> str:
    qualities = playback.get("qualities") or []
    if not qualities:
        return quality_id or "1"
    target_id = quality_id or playback.get("defaultQuality")
    if target_id:
        for q in qualities:
            if q.get("id") == target_id:
                return str(q["paramValue"])
        available = [str(q.get("id")) for q in qualities]
        raise ValueError(f"Unknown quality id {target_id!r}, available: {available}")
    for q in qualities:
        if q.get("default"):
            return str(q["paramValue"])
    return str(qualities[0]["paramValue"])


def run_test(
    source_id: str,
    query: str,
    book_id_override: str | None,
    quality_id: str | None,
) -> int:
    manifest_path = SOURCES_DIR / source_id / "manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_url = manifest.get("baseUrl", "")
    rules = manifest.get("rules") or {}
    auth = manifest.get("auth") or {}
    playback = manifest.get("playback") or {}
    cookie = (os.environ.get("ECHO_SHELF_COOKIE") or os.environ.get("LRTS_COOKIE") or "").strip()
    headers = _build_headers(manifest, cookie)

    print(f"=== Testing source: {manifest['name']} ({source_id}) ===")
    print(f"Auth cookie provided: {'yes' if cookie else 'no (unauthenticated checks only)'}")

    icon_url = (manifest.get("iconUrl") or "").strip()
    if icon_url:
        icon_req = urllib.request.Request(icon_url, headers={"User-Agent": "Mozilla/5.0"}, method="GET")
        with urllib.request.urlopen(icon_req, timeout=15) as icon_resp:
            ct = icon_resp.headers.get("Content-Type", "")
            if icon_resp.status != 200 or not ct.lower().startswith("image/"):
                raise RuntimeError(f"iconUrl check failed: status={icon_resp.status}, Content-Type={ct!r}")
            print(f"[0/4] iconUrl OK: HTTP {icon_resp.status} ({ct})")

    # 1. Latest / browse
    latest_rule = rules["latest"]
    latest_url = _render_url(base_url, latest_rule["path"], _first_page(latest_rule))
    latest_json = _http_get_json(latest_url, headers)
    _check_response_status(latest_json, rules, "latest")
    latest_items = _get_by_dot_path(latest_json, latest_rule.get("itemsPath", "")) or []
    if not isinstance(latest_items, list) or not latest_items:
        raise RuntimeError("latest returned empty item list")

    mapped_latest = [_map_fields(item, latest_rule.get("fields") or {}) for item in latest_items]
    print(f"\n[1/4] latest OK: {len(mapped_latest)} items")
    for idx, book in enumerate(mapped_latest[:2], 1):
        print(
            f"  #{idx}: id={book.get('id')} | title={book.get('title')} | "
            f"author={book.get('author')} | narrator={book.get('narrator')} | "
            f"chapters={book.get('totalChapters')} | cover={bool(book.get('coverUrl'))}"
        )

    target_book_id = book_id_override or str(mapped_latest[0]["id"])

    # 2. Detail
    detail_rule = rules["detail"]
    detail_url = _render_url(base_url, detail_rule["path"], {"bookId": target_book_id})
    detail_json = _http_get_json(detail_url, headers)
    _check_response_status(detail_json, rules, "detail")
    detail_raw = _get_by_dot_path(detail_json, detail_rule.get("dataPath", ""))
    detail = _map_fields(detail_raw, detail_rule.get("fields") or {})
    if not detail.get("id") or not detail.get("title"):
        raise RuntimeError(f"detail missing id/title for bookId={target_book_id}")
    if "openingDurationMs" in detail or "endingDurationMs" in detail:
        open_sec = int(detail.get("openingDurationMs") or 0) // 1000
        end_sec = int(detail.get("endingDurationMs") or 0) // 1000
    else:
        open_sec = int(detail.get("openingDurationSec") or 0)
        end_sec = int(detail.get("endingDurationSec") or 0)
    print(
        f"\n[2/4] detail OK: id={detail.get('id')} | title={detail.get('title')} | "
        f"chapters={detail.get('totalChapters')} | tags={detail.get('tags')} | "
        f"skip=({open_sec}s/{end_sec}s)"
    )

    # 3. Chapters (page 1)
    chap_rule = rules["chapters"]
    chap_url = _render_url(base_url, chap_rule["path"], {"bookId": target_book_id, **_first_page(chap_rule)})
    chap_json = _http_get_json(chap_url, headers)
    _check_response_status(chap_json, rules, "chapters")
    chap_items = _get_by_dot_path(chap_json, chap_rule.get("itemsPath", "")) or []
    total_chapters = _get_by_dot_path(chap_json, chap_rule.get("totalPath", ""))
    if not isinstance(chap_items, list) or not chap_items:
        raise RuntimeError(f"chapters returned empty list for bookId={target_book_id}")
    mapped_chaps = [_map_fields(ch, chap_rule.get("fields") or {}) for ch in chap_items]
    print(f"\n[3/4] chapters OK: total={total_chapters}, page1_count={len(mapped_chaps)}")
    for idx, ch in enumerate(mapped_chaps[:3], 1):
        print(
            f"  ch#{idx}: id={ch.get('id')} | section={ch.get('section')} | "
            f"title={ch.get('title')} | duration={ch.get('durationSec')}s | "
            f"payType={ch.get('requiresAuthWhenPositive')}"
        )

    # 4. Authenticated checks (only when cookie is provided via env)
    if not cookie:
        print("\n[4/4] authenticated checks skipped (set ECHO_SHELF_COOKIE to test search & VIP stream).")
        return 0

    check_ep = auth.get("checkEndpoint")
    if check_ep:
        user_json = _http_get_json(_render_url(base_url, check_ep, {}), headers)
        _check_response_status(user_json, rules, "checkEndpoint")
        profile = _account_fields(user_json, auth.get("userInfoFields") or {})
        print(f"\n[4a] auth check OK: {len(profile)} profile fields present")

    search_rule = rules.get("search")
    if search_rule:
        search_url = _render_url(base_url, search_rule["path"], {"query": query, **_first_page(search_rule)})
        search_json = _http_get_json(search_url, headers)
        _check_response_status(search_json, rules, "search")
        search_items = _get_by_dot_path(search_json, search_rule.get("itemsPath", "")) or []
        total_search = _get_by_dot_path(search_json, search_rule.get("totalPath", ""))
        print(f"[4b] search OK (query={query!r}): total={total_search}, page1_count={len(search_items)}")

    stream_rule = rules.get("stream")
    if stream_rule:
        quality_param = _resolve_quality_param(playback, quality_id)
        # Prefer a VIP chapter if present in page 1, else fall back to chapter 1
        vip_candidates = [c for c in mapped_chaps if (c.get("requiresAuthWhenPositive") or 0) > 0]
        target_ch = vip_candidates[0] if vip_candidates else mapped_chaps[0]
        stream_url = _render_url(
            base_url,
            stream_rule["path"],
            {
                "bookId": target_book_id,
                "chapterId": target_ch["id"],
                "section": target_ch.get("section") or 1,
                "trackId": target_ch.get("trackId") or "",
                "quality": quality_param,
            },
        )
        stream_json = _http_get_json(stream_url, headers)
        _check_response_status(stream_json, rules, "stream")
        stream_raw = _get_by_dot_path(stream_json, stream_rule.get("dataPath", ""))
        stream_info = _map_fields(stream_raw, stream_rule.get("fields") or {})
        for req_empty in stream_rule.get("rejectIfNonEmpty") or []:
            if stream_info.get(req_empty):
                raise RuntimeError(f"stream rejected because '{req_empty}' is non-empty")

        media_url = str(stream_info.get("url") or "")
        if not media_url.startswith(("http://", "https://")):
            raise RuntimeError("stream did not return an HTTP(S) media URL")
        parsed_media = urllib.parse.urlparse(media_url)
        print(
            f"[4c] stream OK (section={target_ch.get('section')}, "
            f"payType={target_ch.get('requiresAuthWhenPositive')}): "
            f"host={parsed_media.netloc} path={parsed_media.path} "
            f"mime={stream_info.get('mimeType')} bitrate={stream_info.get('bitrate')} "
            f"len={stream_info.get('durationSec')}s"
        )

        # Verify range download without cookies
        stream_headers = dict(playback.get("streamHeaders") or {})
        stream_headers["Range"] = "bytes=0-1023"
        media_req = urllib.request.Request(media_url, headers=stream_headers, method="GET")
        with urllib.request.urlopen(media_req, timeout=20) as media_resp:
            chunk = media_resp.read(1024)
            print(
                f"[4d] direct media fetch OK: HTTP {media_resp.status} | "
                f"Content-Type={media_resp.headers.get('Content-Type')} | "
                f"Content-Length={media_resp.headers.get('Content-Length')} | "
                f"sample_bytes={len(chunk)}"
            )

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Live-test a declarative EchoShelf source manifest.")
    parser.add_argument("source_id", help="Directory name under sources/ (e.g. lrts)")
    parser.add_argument("--query", default="剑来", help="Search keyword when cookie is set")
    parser.add_argument("--book-id", default=None, help="Optional bookId override for detail/chapters/stream")
    parser.add_argument("--quality", default=None, help="Quality id defined in playback.qualities")
    args = parser.parse_args()

    try:
        return run_test(args.source_id, args.query, args.book_id, args.quality)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
