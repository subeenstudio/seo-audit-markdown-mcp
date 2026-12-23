#!/usr/bin/env python3
"""
seo-audit-markdown — a minimal, dependency-free MCP server (stdio) that wraps
audit_markdown.py: an offline 100-point pre-publish SEO & readability audit for
Markdown articles.

Protocol: Model Context Protocol (JSON-RPC 2.0 over stdio, newline-delimited).
Requires: Python 3.9+ only (standard library). No network access.

Run:
    python3 server.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audit_markdown as auditor  # noqa: E402  (local module, stdlib only)

SERVER_NAME = "seo-audit-markdown"
SERVER_VERSION = "1.0.0"
SERVER_TITLE = "SEO Audit (Markdown)"

SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION = "2025-06-18"

MAX_INPUT_CHARS = 2_000_000

INSTRUCTIONS = (
    "Audit a Markdown article before publishing. Call audit_markdown with the "
    "article text (markdown) or a local file path (path) and an optional primary "
    "keyword. Returns a 0-100 score, grade, category breakdown, metrics and "
    "prioritized P0/P1/P2 fixes. Everything runs locally and offline."
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "audit_markdown",
        "title": "Audit Markdown article (SEO + readability)",
        "description": (
            "Run an offline 100-point pre-publish SEO & readability audit on a "
            "Markdown article. Checks title and meta description length, keyword "
            "placement and density, heading structure, paragraph length, "
            "readability (Flesch), internal/external links, image alt text, "
            "JSON-LD schema, FAQ schema match, affiliate disclosure and author/date. "
            "Returns a score (0-100) with a letter grade, category breakdown, "
            "metrics, per-check results and prioritized P0/P1/P2 fixes. "
            "Provide either the article text as `markdown` or a local file path as "
            "`path`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "markdown": {
                    "type": "string",
                    "description": "Full Markdown article text, including optional YAML frontmatter (title, description, slug, keywords, author, date).",
                },
                "path": {
                    "type": "string",
                    "description": "Path to a local Markdown/text file to read (used when `markdown` is not provided).",
                },
                "keyword": {
                    "type": "string",
                    "description": "Primary keyword phrase. Defaults to the frontmatter `keywords` / `keyword` value.",
                },
                "title": {
                    "type": "string",
                    "description": "Override the title (default: frontmatter title or first H1).",
                },
                "meta": {
                    "type": "string",
                    "description": "Override the meta description (default: frontmatter description).",
                },
                "slug": {
                    "type": "string",
                    "description": "Override the URL slug (default: frontmatter slug or derived from the title).",
                },
                "min_score": {
                    "type": "integer",
                    "description": "Optional threshold (0-100). The result includes an explicit PASS/FAIL line against it.",
                },
                "format": {
                    "type": "string",
                    "enum": ["json", "text"],
                    "description": "Output format: `json` (default) returns the full structured result; `text` returns the human-readable report.",
                },
            },
        },
        "annotations": {
            "title": "Audit Markdown article (SEO + readability)",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_scoring_rubric",
        "title": "Get the audit scoring rubric",
        "description": (
            "Return the 100-point scoring rubric used by audit_markdown: each "
            "category and its maximum points, and the check ids, labels and "
            "priorities per category."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {
            "title": "Get the audit scoring rubric",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]

# Check ids used by audit_markdown.py, grouped by category (documents the rubric).
RUBRIC_CHECKS: dict[str, list[dict[str, Any]]] = {
    "Title & Meta": [
        {"id": "TM1", "label": "Title length 45-60 chars with keyword", "max": 6},
        {"id": "TM2", "label": "Meta description 140-155 chars with keyword", "max": 6},
        {"id": "TM3", "label": "Slug lowercase, hyphenated, <= 60 chars", "max": 3},
    ],
    "Keyword Usage": [
        {"id": "KW1", "label": "Keyword in H1 / title", "max": 3},
        {"id": "KW2", "label": "Keyword in first 100 words", "max": 4},
        {"id": "KW3", "label": "Keyword in at least one H2", "max": 3},
        {"id": "KW4", "label": "Keyword density 0.5-2.0%", "max": 6},
        {"id": "KW5", "label": "Not keyword-stuffed (<=2.5%, max 2 per paragraph)", "max": 4},
    ],
    "Structure": [
        {"id": "ST1", "label": "Exactly one H1", "max": 4},
        {"id": "ST2", "label": "Heading hierarchy has no skipped levels", "max": 4},
        {"id": "ST3", "label": "At least 2 H2 sections (4 when the article is 1,500+ words)", "max": 4},
        {"id": "ST4", "label": "Paragraphs mostly <= 4 sentences", "max": 4},
        {"id": "ST5", "label": "At least one list or table", "max": 4},
    ],
    "Readability": [
        {"id": "RD1", "label": "Average sentence <= 25 words", "max": 5},
        {"id": "RD2", "label": "Flesch Reading Ease 50-70", "max": 5},
        {"id": "RD3", "label": "No paragraph over 120 words", "max": 5},
    ],
    "Links & Media": [
        {"id": "LM1", "label": "2+ internal links with descriptive anchors", "max": 5},
        {"id": "LM3", "label": "External links carry rel attributes", "max": 5},
        {"id": "LM4", "label": "Every image has alt text", "max": 5},
    ],
    "Trust & Schema": [
        {"id": "TS1", "label": "Valid JSON-LD schema", "max": 5},
        {"id": "TS2", "label": "FAQ schema matches visible FAQ", "max": 3},
        {"id": "TS3", "label": "Affiliate disclosure before first affiliate link", "max": 4},
        {"id": "TS4", "label": "Author and date present", "max": 3},
    ],
}


# --------------------------------------------------------------------------- #
# Stdio JSON-RPC plumbing
# --------------------------------------------------------------------------- #
def _write_message(message: dict[str, Any]) -> None:
    data = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def _result(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": msg_id, "error": err}


def _text_content(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _tool_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [_text_content(text)], "isError": bool(is_error)}


# --------------------------------------------------------------------------- #
# Tool implementations
# --------------------------------------------------------------------------- #
def _read_article(args: dict[str, Any]) -> tuple[str, str]:
    """Return (text, filename) from `markdown` or `path` arguments."""
    markdown = args.get("markdown")
    path = args.get("path")
    if isinstance(markdown, str) and markdown.strip():
        if len(markdown) > MAX_INPUT_CHARS:
            raise ValueError(f"markdown is too large ({len(markdown)} chars > {MAX_INPUT_CHARS})")
        return markdown, str(args.get("filename") or "<inline>")
    if isinstance(path, str) and path.strip():
        p = Path(path).expanduser()
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"file not found: {path}")
        if p.stat().st_size > MAX_INPUT_CHARS:
            raise ValueError(f"file is too large (> {MAX_INPUT_CHARS} bytes): {path}")
        return p.read_text(encoding="utf-8", errors="replace"), p.name
    raise ValueError("Provide the article as `markdown` (text) or `path` (local file path).")


def _tool_audit_markdown(args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        return _tool_result("arguments must be an object", is_error=True)
    try:
        text, filename = _read_article(args)
    except Exception as exc:  # noqa: BLE001
        return _tool_result(f"error: {exc}", is_error=True)

    def _opt_str(key: str) -> Optional[str]:
        val = args.get(key)
        return val if isinstance(val, str) and val.strip() else None

    result = auditor.audit(
        text,
        filename,
        keyword_arg=_opt_str("keyword"),
        title_arg=_opt_str("title"),
        meta_arg=_opt_str("meta"),
        slug_arg=_opt_str("slug"),
    )

    fmt = args.get("format") or "json"
    if fmt == "text":
        out = auditor.render_text(result)
        min_score = args.get("min_score")
        if isinstance(min_score, int) and not isinstance(min_score, bool):
            verdict = "PASS" if result["score"] >= min_score else "FAIL"
            out += f"\n\nThreshold check: score {result['score']} vs min_score {min_score} -> {verdict}"
        return _tool_result(out)

    payload: dict[str, Any] = {
        "score": result["score"],
        "grade": result["grade"],
        "word_count": result["word_count"],
        "keyword": result["keyword"],
        "categories": result["categories"],
        "metrics": result["metrics"],
        "fixes": result["fixes"],
        "checks": result["checks"],
    }
    min_score = args.get("min_score")
    if isinstance(min_score, int) and not isinstance(min_score, bool):
        payload["min_score"] = min_score
        payload["meets_min_score"] = result["score"] >= min_score
    return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))


def _tool_get_scoring_rubric(_args: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "total_points": 100,
        "grades": {"A": "90+", "B": "75-89", "C": "60-74", "D": "< 60"},
        "categories": [
            {"name": name, "max": sum(c["max"] for c in RUBRIC_CHECKS[name]), "checks": RUBRIC_CHECKS[name]}
            for name in RUBRIC_CHECKS
        ],
        "note": "Checks are scored by audit_markdown (offline, standard library only). If no primary keyword is supplied, one KW0 check scores 0/20 in place of KW1-KW5. Fixes are grouped by priority: P0 blockers, P1 important, P2 polish.",
    }
    return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------- #
# Request dispatch
# --------------------------------------------------------------------------- #
def _negotiate_protocol(requested: Any) -> str:
    if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
        return requested
    return DEFAULT_PROTOCOL_VERSION


def _handle_request(message: dict[str, Any]) -> Optional[dict[str, Any]]:
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    # Notifications (no id) never get a response.
    if msg_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        return _result(
            msg_id,
            {
                "protocolVersion": _negotiate_protocol(requested),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": SERVER_TITLE, "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            },
        )

    if method == "ping":
        return _result(msg_id, {})

    if method == "tools/list":
        return _result(msg_id, {"tools": TOOLS})

    if method == "tools/call":
        if not isinstance(params, dict):
            return _error(msg_id, -32602, "Invalid params: expected an object")
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name == "audit_markdown":
            return _result(msg_id, _tool_audit_markdown(arguments))
        if name == "get_scoring_rubric":
            return _result(msg_id, _tool_get_scoring_rubric(arguments))
        return _error(msg_id, -32602, f"Unknown tool: {name}")

    # Unknown method
    if msg_id is None:
        return None
    return _error(msg_id, -32601, f"Method not found: {method}")


def main() -> int:
    for raw_line in sys.stdin.buffer:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_message(_error(None, -32700, f"Parse error: {exc}"))
            continue
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            _write_message(_error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request"))
            continue
        try:
            response = _handle_request(message)
        except Exception as exc:  # noqa: BLE001
            response = _error(message.get("id"), -32603, f"Internal error: {exc}")
        if response is not None:
            _write_message(response)
    return 0


if __name__ == "__main__":
    sys.exit(main())
