#!/usr/bin/env python3
"""Tavily Search API caller with multi-key rotation.

- Standard library only.
- POST https://api.tavily.com/search
- Reads keys from:
  1) ~/.config/tavily-rotator-skill/keys.json
  2) env TAVILY_API_KEYS (comma-separated, optional override)
- Persists state to: ~/.cache/tavily-rotator-skill/state.json (last_index)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


API_URL = "https://api.tavily.com/search"
CONFIG_KEYS_PATH = os.path.expanduser("~/.config/tavily-rotator-skill/keys.json")
STATE_PATH = os.path.expanduser("~/.cache/tavily-rotator-skill/state.json")


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


def _ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def load_keys() -> List[str]:
    # Primary: config file.
    data: Any = None
    try:
        with open(CONFIG_KEYS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = None
    except json.JSONDecodeError as ex:
        raise RuntimeError(f"Invalid JSON in {CONFIG_KEYS_PATH}: {ex}")

    keys_from_file: List[str] = []
    if data is not None:
        if isinstance(data, dict) and "api_keys" in data and isinstance(data["api_keys"], list):
            keys_from_file = [str(x).strip() for x in data["api_keys"] if str(x).strip()]
        elif isinstance(data, list):
            # Allow bare list format: ["tvly-...", ...]
            keys_from_file = [str(x).strip() for x in data if str(x).strip()]
        else:
            raise RuntimeError(
                f"Unsupported keys.json format in {CONFIG_KEYS_PATH}. Expected {'{'}\"api_keys\"{'{'}: [...] {'}'} or a JSON list."
            )

    # Optional override: env var.
    env = os.environ.get("TAVILY_API_KEYS", "").strip()
    if env:
        keys = [k.strip() for k in env.split(",") if k.strip()]
        if keys:
            return keys

    return keys_from_file


def load_state() -> Dict[str, Any]:
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        return {}
    return {}


def save_state(state: Dict[str, Any]) -> None:
    _ensure_parent_dir(STATE_PATH)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, STATE_PATH)


def next_start_index(num_keys: int, last_index: int) -> int:
    if num_keys <= 0:
        return 0
    return (last_index + 1) % num_keys


def parse_bool(s: str) -> bool:
    v = s.strip().lower()
    if v in ("1", "true", "t", "yes", "y", "on"):
        return True
    if v in ("0", "false", "f", "no", "n", "off"):
        return False
    raise argparse.ArgumentTypeError(f"Invalid boolean value: {s}")


def build_payload(args: argparse.Namespace, api_key: Optional[str]) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "api_key": api_key or "",
        "query": args.query,
        "max_results": args.max_results,
        "search_depth": args.search_depth,
        "include_answer": args.include_answer,
        "include_raw_content": args.include_raw_content,
    }
    return payload


def do_request(payload: Dict[str, Any], timeout: float) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "tavily-rotator-skill/1.0 (python-stdlib)",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace")
            headers = {k.lower(): v for k, v in resp.headers.items()}
            try:
                data = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                data = {"_raw": raw}
            return status, data, headers
    except urllib.error.HTTPError as e:
        status = int(getattr(e, "code", 0) or 0)
        raw = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else ""
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            data = {"_raw": raw}
        headers = {k.lower(): v for k, v in getattr(e, "headers", {}).items()} if getattr(e, "headers", None) else {}
        return status, data, headers


def backoff_seconds(attempt_index: int) -> float:
    # attempt_index: 0,1,2,...
    return float(2 ** attempt_index)


def pick_title(item: Dict[str, Any]) -> str:
    for k in ("title", "name"):
        if k in item and isinstance(item[k], str):
            return item[k]
    return "(no title)"


def pick_url(item: Dict[str, Any]) -> str:
    for k in ("url", "link"):
        if k in item and isinstance(item[k], str):
            return item[k]
    return ""


def pick_snippet(item: Dict[str, Any]) -> str:
    for k in ("content", "snippet", "raw_content"):
        if k in item and isinstance(item[k], str) and item[k].strip():
            return item[k].strip()
    return ""


def to_markdown(resp: Dict[str, Any]) -> str:
    lines: List[str] = []
    answer = resp.get("answer")
    if isinstance(answer, str) and answer.strip():
        lines.append(answer.strip())
        lines.append("")

    results = resp.get("results")
    if not isinstance(results, list):
        results = []

    if not results:
        lines.append("(no results)")
        return "\n".join(lines).rstrip() + "\n"

    for r in results:
        if not isinstance(r, dict):
            continue
        title = pick_title(r)
        url = pick_url(r)
        snippet = pick_snippet(r)
        snippet_one_line = " ".join(snippet.split())
        if len(snippet_one_line) > 240:
            snippet_one_line = snippet_one_line[:237] + "..."

        if url:
            lines.append(f"- [{title}]({url})" + (f" — {snippet_one_line}" if snippet_one_line else ""))
        else:
            lines.append(f"- {title}" + (f" — {snippet_one_line}" if snippet_one_line else ""))

    return "\n".join(lines).rstrip() + "\n"


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description="Tavily Search API caller with key rotation")
    p.add_argument("--query", required=True, help="Search query")
    p.add_argument("--max-results", type=int, default=5, dest="max_results", help="Max results (default: 5)")
    p.add_argument(
        "--search-depth",
        choices=["basic", "advanced"],
        default="basic",
        dest="search_depth",
        help="Search depth (basic|advanced)",
    )
    p.add_argument(
        "--include-answer",
        type=parse_bool,
        default=False,
        dest="include_answer",
        help="Include answer field (true|false)",
    )
    p.add_argument(
        "--include-raw-content",
        type=parse_bool,
        default=False,
        dest="include_raw_content",
        help="Include raw_content field (true|false)",
    )
    p.add_argument("--format", choices=["json", "md"], default="json", help="Output format")
    p.add_argument("--timeout", type=float, default=30.0, help="Request timeout seconds (default: 30)")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Do not send request; print the JSON payload that would be sent",
    )

    args = p.parse_args(argv)

    keys = load_keys()

    # Dry-run: allow running without keys.
    if args.dry_run:
        payload = build_payload(args, api_key=(keys[0] if keys else None))
        if payload.get("api_key"):
            payload["api_key"] = "***masked***"
        else:
            payload["api_key"] = "<missing>"
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not keys:
        eprint(
            "ERROR: No Tavily API keys found. Set env TAVILY_API_KEYS (comma-separated) or create "
            f"{CONFIG_KEYS_PATH}."
        )
        eprint("Tip: --dry-run works without keys.")
        return 2

    state = load_state()
    last_index = int(state.get("last_index", -1))

    num_keys = len(keys)
    start = next_start_index(num_keys, last_index)

    last_error: Optional[str] = None

    for attempt in range(num_keys):
        key_index = (start + attempt) % num_keys
        api_key = keys[key_index]

        # Update state immediately so next run continues round-robin even if we crash mid-try.
        state["last_index"] = key_index
        save_state(state)

        payload = build_payload(args, api_key=api_key)

        status, data, headers = (0, {}, {})
        try:
            status, data, headers = do_request(payload, timeout=args.timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as ex:
            last_error = f"network error with key[{key_index}]: {ex}"
            continue

        if 200 <= status < 300:
            if args.format == "md":
                sys.stdout.write(to_markdown(data))
            else:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0

        # Non-success HTTP status.
        if status == 429:
            # Simple exponential backoff, respect Retry-After if present and parseable.
            ra = headers.get("retry-after", "").strip()
            sleep_s: Optional[float] = None
            if ra:
                try:
                    sleep_s = float(ra)
                except ValueError:
                    sleep_s = None
            if sleep_s is None:
                sleep_s = backoff_seconds(attempt)
            time.sleep(max(0.0, sleep_s))
            last_error = f"HTTP 429 with key[{key_index}]"
            continue

        if 500 <= status <= 599:
            last_error = f"HTTP {status} with key[{key_index}]"
            continue

        # For other 4xx (401/403/400...), do not rotate endlessly: try next key anyway,
        # but keep the server response for debugging.
        err_body = data
        last_error = f"HTTP {status} with key[{key_index}]: {json.dumps(err_body, ensure_ascii=False)[:500]}"
        continue

    eprint("ERROR: All API keys failed.")
    if last_error:
        eprint(f"Last error: {last_error}")
    return 3


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
