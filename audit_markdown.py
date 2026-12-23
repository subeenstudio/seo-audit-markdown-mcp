#!/usr/bin/env python3
"""
audit_markdown.py — pre-publish SEO & readability audit for Markdown articles.

Standard library only (Python 3.9+). No network, no third-party packages.

Usage:
    python3 audit_markdown.py article.md
    python3 audit_markdown.py article.md --keyword "best noise cancelling headphones"
    python3 audit_markdown.py article.md --keyword "..." --json
    python3 audit_markdown.py article.md --keyword "..." --min-score 75

Exit codes:
    0  audit completed (even if the score is low)
    1  the input file could not be read
    2  --min-score was given and the article scored below it

Optional metadata is read from YAML-style frontmatter between the first two
'---' lines: title, description, slug, keywords, author, date. Values can be
overridden with --title, --meta and --slug.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------- #
# Regex helpers
# --------------------------------------------------------------------------- #
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.I | re.S)
HTML_IMG_RE = re.compile(r"<img\b([^>]*?)/?>", re.I | re.S)
ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))"""
)
LD_JSON_RE = re.compile(
    r"""<script[^>]+type\s*=\s*["']application/ld\+json["'][^>]*>(.*?)</script\s*>""",
    re.I | re.S,
)
FENCE_RE = re.compile(r"(^|\n)(```|~~~)[^\n]*\n.*?\n\2[ \t]*(?=\n|$)", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
HTML_TAG_RE = re.compile(r"<[^>]+>")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\S")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")

VAGUE_ANCHORS = {
    "here", "click here", "this", "this link", "read more", "link",
    "click", "more", "this page", "read this",
}

CATEGORY_MAX = {
    "Title & Meta": 15,
    "Keyword Usage": 20,
    "Structure": 20,
    "Readability": 15,
    "Links & Media": 15,
    "Trust & Schema": 15,
}


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
def split_frontmatter(text: str):
    """Return (frontmatter dict, body text)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    fm = {}
    if text.startswith("---"):
        lines = text.split("\n")
        if lines and lines[0].strip() == "---":
            end = None
            for i in range(1, len(lines)):
                if lines[i].strip() in ("---", "..."):
                    end = i
                    break
            if end is not None:
                for raw in lines[1:end]:
                    if not raw.strip() or raw.lstrip().startswith("#"):
                        continue
                    if ":" not in raw:
                        continue
                    key, val = raw.split(":", 1)
                    key = key.strip().lower()
                    val = val.strip()
                    if val.startswith("[") and val.endswith("]"):
                        val = val[1:-1]
                    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                        val = val[1:-1]
                    fm[key] = val.strip()
                body = "\n".join(lines[end + 1:])
                return fm, body
    return fm, text


def strip_fenced_code(text: str) -> str:
    return FENCE_RE.sub("\n", text)


def strip_md_for_text(text: str) -> str:
    """Reduce Markdown/HTML to plain text suitable for word & sentence counts."""
    t = text
    t = LD_JSON_RE.sub(" ", t)
    t = MD_IMG_RE.sub(" ", t)
    t = MD_LINK_RE.sub(r"\1", t)
    t = HTML_TAG_RE.sub(" ", t)
    t = INLINE_CODE_RE.sub(" ", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s{0,3}>\s?", "", t, flags=re.M)
    t = re.sub(r"^\s*\|.*\|\s*$", lambda m: m.group(0).replace("|", " "), t, flags=re.M)
    t = re.sub(r"[*_~]{1,3}", "", t)
    return t


def parse_attrs(attr_text: str) -> dict:
    out = {}
    for m in ATTR_RE.finditer(attr_text or ""):
        name = m.group(1).lower()
        val = m.group(2) if m.group(2) is not None else (
            m.group(3) if m.group(3) is not None else m.group(4)
        )
        out[name] = (val or "").strip()
    return out


def count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return s


def grade_for(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    return "D"


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #
def audit(text: str, filename: str, keyword_arg=None, title_arg=None,
          meta_arg=None, slug_arg=None) -> dict:
    fm, raw_body = split_frontmatter(text)
    ld_blocks_raw = [b.strip() for b in LD_JSON_RE.findall(raw_body)]
    # Remove JSON-LD blocks from the prose so schema text is not counted as words.
    prose_body = LD_JSON_RE.sub("\n", raw_body)
    body = strip_fenced_code(prose_body)
    plain = strip_md_for_text(body)
    plain_norm = clean_text(plain)

    # ---- metadata -------------------------------------------------------- #
    headings = []  # (level, text, line_no)
    for ln, line in enumerate(body.split("\n"), start=1):
        m = HEADING_RE.match(line)
        if m:
            headings.append((len(m.group(1)), clean_text(m.group(2)), ln))
    h1s = [h for h in headings if h[0] == 1]
    h2s = [h for h in headings if h[0] == 2]

    title = (title_arg or fm.get("title") or (h1s[0][1] if h1s else "")).strip()
    title_plain = clean_text(strip_md_for_text(title))
    description = (meta_arg or fm.get("description") or fm.get("meta_description") or "").strip()
    slug = (slug_arg or fm.get("slug") or "").strip()
    slug_derived = False
    if not slug and title_plain:
        slug = slugify(title_plain)
        slug_derived = True

    kw_raw = keyword_arg or fm.get("keyword") or fm.get("keywords") or fm.get("focus_keyword") or ""
    keyword = ""
    if kw_raw:
        keyword = kw_raw.split(",")[0].strip().strip("\"'")
    kw_words = WORD_RE.findall(keyword)
    kw_n = max(1, len(kw_words)) if keyword else 0

    # ---- counts ---------------------------------------------------------- #
    words = WORD_RE.findall(plain_norm)
    word_count = len(words)

    sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", plain_norm) if len(WORD_RE.findall(s)) >= 2]
    if not sentences and plain_norm:
        sentences = [plain_norm]
    n_sent = max(1, len(sentences))
    sent_word_counts = [len(WORD_RE.findall(s)) for s in sentences]
    avg_sentence = (sum(sent_word_counts) / n_sent) if sent_word_counts else 0.0
    syllables = sum(count_syllables(w) for w in words)
    flesch = 206.835 - 1.015 * avg_sentence - 84.6 * (syllables / max(1, word_count))

    # ---- paragraphs (from raw body lines, excluding headings/code/lists) -- #
    body_no_fence = body
    paragraphs = []
    buf = []

    def flush():
        nonlocal buf
        if buf:
            p = clean_text(" ".join(buf))
            if p:
                paragraphs.append(p)
            buf = []

    for line in body_no_fence.split("\n"):
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if (stripped.startswith("#") or stripped.startswith("|") or stripped.startswith(">")
                or stripped.startswith("<") or LIST_RE.match(line) or stripped.startswith("---")):
            flush()
            continue
        buf.append(stripped)
    flush()

    para_word_counts = []
    para_sent_counts = []
    for p in paragraphs:
        p_plain = clean_text(strip_md_for_text(p))
        if not p_plain:
            continue
        para_word_counts.append(len(WORD_RE.findall(p_plain)))
        para_sent_counts.append(max(1, len([s for s in re.split(r"(?<=[.!?])\s+", p_plain) if s.strip()])))
    long_paras = sum(1 for c in para_word_counts if c > 120)
    dense_paras = sum(1 for c in para_sent_counts if c > 4)
    dense_ratio = (dense_paras / len(para_sent_counts)) if para_sent_counts else 0.0

    # ---- keyword metrics -------------------------------------------------- #
    kw_lower = keyword.lower()
    kw_count = 0
    if kw_lower:
        pat = r"(?<![A-Za-z0-9])" + re.escape(kw_lower).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])"
        kw_count = len(re.findall(pat, plain_norm.lower()))
    density = (kw_count * kw_n / word_count * 100.0) if (keyword and word_count) else 0.0
    kw_in_title = bool(kw_lower) and kw_lower in title_plain.lower()
    first100 = " ".join(words[:100]).lower()
    kw_in_intro = bool(kw_lower) and kw_lower in first100
    kw_in_h2 = any(kw_lower in h[1].lower() for h in h2s) if kw_lower else False

    max_kw_per_para = 0
    if kw_lower:
        for p in paragraphs:
            p_plain = clean_text(strip_md_for_text(p)).lower()
            pat = r"(?<![A-Za-z0-9])" + re.escape(kw_lower).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])"
            max_kw_per_para = max(max_kw_per_para, len(re.findall(pat, p_plain)))

    # ---- heading structure ------------------------------------------------ #
    levels = [h[0] for h in headings]
    hierarchy_ok = True
    hier_note = ""
    prev = None
    for lvl, htext, lno in headings:
        if prev is not None and lvl > prev + 1:
            hierarchy_ok = False
            hier_note = f"H{prev} → H{lvl} at line {lno} ('{htext[:40]}')"
            break
        prev = lvl

    # ---- links ------------------------------------------------------------ #
    external_links = []   # dicts: href, rel, text, kind
    internal_links = []
    for m in MD_LINK_RE.finditer(body):
        text_, url = clean_text(m.group(1)), m.group(2).strip()
        if not url or url.startswith("#") or url.startswith("mailto:") or url.startswith("tel:"):
            continue
        if re.match(r"^https?://", url, re.I):
            external_links.append({"href": url, "rel": "", "text": text_, "kind": "markdown"})
        else:
            internal_links.append({"href": url, "text": text_})
    for m in HTML_A_RE.finditer(body):
        attrs = parse_attrs(m.group(1))
        href = attrs.get("href", "").strip()
        text_ = clean_text(HTML_TAG_RE.sub("", m.group(2)))
        if not href or href.startswith("#") or href.startswith("mailto:") or href.startswith("tel:"):
            continue
        if re.match(r"^https?://", href, re.I) or href.startswith("//"):
            external_links.append({"href": href, "rel": attrs.get("rel", ""), "text": text_, "kind": "html"})
        else:
            internal_links.append({"href": href, "text": text_})

    vague_links = [l for l in internal_links if clean_text(l["text"]).lower() in VAGUE_ANCHORS or not clean_text(l["text"])]
    ext_missing_rel = [l for l in external_links if not l["rel"] or "noopener" not in l["rel"].lower()]
    affiliate_links = [
        l for l in external_links
        if any(t in (l["rel"] or "").lower() for t in ("sponsored", "nofollow"))
        or any(t in l["href"].lower() for t in ("affiliate", "/ref/", "?ref=", "&ref="))
    ]

    # ---- images ----------------------------------------------------------- #
    images = []
    for m in MD_IMG_RE.finditer(body):
        images.append({"alt": clean_text(m.group(1)), "src": m.group(2)})
    for m in HTML_IMG_RE.finditer(body):
        attrs = parse_attrs(m.group(1))
        images.append({"alt": (attrs.get("alt") or "").strip(), "src": attrs.get("src", "")})
    images_missing_alt = [img for img in images if not img["alt"]]

    # ---- lists / tables --------------------------------------------------- #
    has_list = any(LIST_RE.match(ln) and not HEADING_RE.match(ln) for ln in body.split("\n"))
    has_table = any(TABLE_SEP_RE.match(ln) for ln in body.split("\n"))

    # ---- schema / FAQ / disclosure / author ------------------------------ #
    ld_blocks = ld_blocks_raw
    ld_valid = 0
    ld_errors = []
    schema_types = []
    faq_questions = 0
    for i, blk in enumerate(ld_blocks, start=1):
        try:
            data = json.loads(blk)
            ld_valid += 1
            items = data if isinstance(data, list) else [data]
            for it in items:
                if not isinstance(it, dict):
                    continue
                t = it.get("@type", "")
                types = t if isinstance(t, list) else [t]
                for tt in types:
                    if tt:
                        schema_types.append(tt)
                if "FAQPage" in types and isinstance(it.get("mainEntity"), list):
                    faq_questions += len(it["mainEntity"])
        except Exception as exc:  # noqa: BLE001
            ld_errors.append(f"block {i}: {exc}")

    # visible FAQ question headings (after an FAQ heading, if present)
    visible_faq = 0
    faq_idx = None
    for i, (lvl, ht, lno) in enumerate(h2s):
        if "faq" in ht.lower() or "frequently asked" in ht.lower():
            faq_idx = lno
            break
    if faq_idx is not None:
        for lvl, ht, lno in headings:
            if lno > faq_idx and lvl >= 2 and "?" in ht:
                visible_faq += 1
    if visible_faq == 0:
        visible_faq = sum(1 for (lvl, ht, lno) in headings if lvl in (2, 3) and "?" in ht)

    first400 = " ".join(words[:400]).lower()
    disclosure_re = re.compile(r"affiliate|commission|sponsored|disclosure|partner link|paid partnership")
    has_disclosure_early = bool(disclosure_re.search(first400))
    has_affiliate_program = bool(affiliate_links) or bool(re.search(r"\baffiliate\b", plain_norm.lower()))

    author = fm.get("author", "").strip()
    date = fm.get("date", "").strip() or fm.get("published", "").strip()
    has_author = bool(author) and "{{" not in author
    has_date = bool(date) and "{{" not in date

    # ---------------------------------------------------------------------- #
    # Scoring
    # ---------------------------------------------------------------------- #
    checks = []

    def add(cid, category, label, pts, mx, passed, detail="", priority=None, partial=0.0):
        earned = float(pts) + float(partial)
        earned = max(0.0, min(earned, float(mx)))
        status = "pass" if earned >= mx - 1e-9 else ("partial" if earned > 0 else "fail")
        checks.append({
            "id": cid, "category": category, "label": label,
            "points": round(earned, 2), "max": mx, "status": status,
            "detail": detail, "priority": priority if status != "pass" else None,
        })

    # 1. Title & Meta (15)
    if not title_plain:
        add("TM1", "Title & Meta", "Title length 45-60 chars with keyword", 0, 6, False,
            "no title found (add frontmatter 'title' or an H1)", "P0")
    else:
        tl = len(title_plain)
        length_ok = 45 <= tl <= 60
        near = 30 <= tl <= 70
        base = 6 if length_ok else (3.6 if near else 0)
        if not kw_lower:
            kw_pts = 0  # cannot verify without keyword
            detail = f"{tl} chars; no keyword given to verify"
        else:
            kw_pts = base if kw_in_title else base * 0.5
            detail = f"{tl} chars; keyword {'found' if kw_in_title else 'MISSING'}"
        add("TM1", "Title & Meta", "Title length 45-60 chars with keyword", kw_pts, 6, length_ok and kw_in_title,
            detail, "P0" if not kw_in_title else "P1")

    if not description:
        add("TM2", "Title & Meta", "Meta description 140-155 chars with keyword", 0, 6, False,
            "no meta description found (frontmatter 'description' or --meta)", "P0")
    else:
        dl = len(description)
        ok_len = 140 <= dl <= 155
        near_len = 110 <= dl <= 175
        base = 6 if ok_len else (3.6 if near_len else 0)
        if not kw_lower:
            kw_pts, kstatus = 0, "no keyword given"
        else:
            kw_ok = kw_lower in description.lower()
            kw_pts = base if kw_ok else base * 0.5
            kstatus = f"keyword {'found' if kw_ok else 'MISSING'}"
        add("TM2", "Title & Meta", "Meta description 140-155 chars with keyword", kw_pts, 6,
            ok_len and kw_lower in description.lower(), f"{dl} chars; {kstatus}", "P1")

    slug_ok = bool(slug) and slug == slug.lower() and " " not in slug and len(slug) <= 60 and re.match(r"^[a-z0-9-]+$", slug) is not None
    add("TM3", "Title & Meta", "Slug lowercase, hyphenated, <= 60 chars", 3 if slug_ok else (1.8 if slug else 0), 3,
        slug_ok, (f"{slug} ({len(slug)} chars" + (", derived from title" if slug_derived else "") + ")"), "P2")

    # 2. Keyword usage (20)
    if not kw_lower:
        add("KW0", "Keyword Usage", "Primary keyword supplied", 0, 20, False,
            "no keyword given: pass --keyword \"...\" or add 'keywords:' to frontmatter", "P0")
    else:
        add("KW1", "Keyword Usage", "Keyword in H1 / title", 3 if kw_in_title else 0, 3, kw_in_title,
            "found" if kw_in_title else "keyword not in title", "P0")
        add("KW2", "Keyword Usage", "Keyword in first 100 words", 4 if kw_in_intro else 0, 4, kw_in_intro,
            "found" if kw_in_intro else "keyword not in the opening 100 words", "P1")
        add("KW3", "Keyword Usage", "Keyword in at least one H2", 3 if kw_in_h2 else 0, 3, kw_in_h2,
            "found" if kw_in_h2 else "keyword not in any H2 heading", "P1")
        dens_ok = 0.5 <= density <= 2.0
        dens_near = 0.3 <= density <= 2.5
        add("KW4", "Keyword Usage", "Keyword density 0.5-2.0%", 6 if dens_ok else (3.6 if dens_near else 0), 6,
            dens_ok, f"{kw_count} occurrence(s), {density:.2f}% of {word_count} words", "P1")
        not_stuffed = density <= 2.5 and max_kw_per_para <= 2
        add("KW5", "Keyword Usage", "Not keyword-stuffed (<=2.5%, max 2 per paragraph)", 4 if not_stuffed else 0, 4,
            not_stuffed, f"max {max_kw_per_para} occurrence(s) in a single paragraph", "P1")

    # 3. Structure (20)
    h1_ok = len(h1s) == 1
    add("ST1", "Structure", "Exactly one H1", 4 if h1_ok else 0, 4, h1_ok,
        f"{len(h1s)} H1 heading(s) found", "P0")
    add("ST2", "Structure", "Heading hierarchy has no skipped levels", 4 if hierarchy_ok else 0, 4, hierarchy_ok,
        hier_note or "no skipped heading levels", "P1")
    need_h2 = 4 if word_count >= 1500 else 2
    h2_ok = len(h2s) >= need_h2
    add("ST3", "Structure", f"At least {need_h2} H2 sections", 4 if h2_ok else (2 if len(h2s) >= 1 else 0), 4,
        h2_ok, f"{len(h2s)} H2 section(s) in {word_count} words", "P2")
    para_ok = dense_ratio <= 0.10
    add("ST4", "Structure", "Paragraphs mostly <= 4 sentences", 4 if para_ok else (2 if dense_ratio <= 0.25 else 0), 4,
        para_ok, f"{dense_paras} of {len(para_sent_counts)} paragraphs exceed 4 sentences", "P1")
    lt_ok = has_list or has_table
    add("ST5", "Structure", "At least one list or table", 4 if lt_ok else 0, 4, lt_ok,
        ("list" if has_list else "") + (" + table" if has_table else "") if lt_ok else "no lists or tables found", "P2")

    # 4. Readability (15)
    as_ok = avg_sentence <= 25
    add("RD1", "Readability", "Average sentence <= 25 words", 5 if as_ok else (3 if avg_sentence <= 32 else 0), 5,
        as_ok, f"avg {avg_sentence:.1f} words/sentence ({n_sent} sentences)", "P2")
    fr_ok = 50 <= flesch <= 70
    fr_near = 40 <= flesch <= 80
    add("RD2", "Readability", "Flesch Reading Ease 50-70", 5 if fr_ok else (3 if fr_near else 0), 5, fr_ok,
        f"Flesch {flesch:.1f}", "P2")
    lp_ok = long_paras == 0
    add("RD3", "Readability", "No paragraph over 120 words", 5 if lp_ok else (2.5 if long_paras <= 1 else 0), 5,
        lp_ok, f"{long_paras} paragraph(s) over 120 words", "P1")

    # 5. Links & Media (15)
    il_ok = len(internal_links) >= 2
    if il_ok and not vague_links:
        lm1_pts, lm1_detail = 5, f"{len(internal_links)} internal link(s), anchors descriptive"
    elif il_ok:
        lm1_pts, lm1_detail = 3, f"{len(internal_links)} internal link(s); vague anchor(s): " + ", ".join(
            f"'{l['text']}'" for l in vague_links[:3])
    elif len(internal_links) == 1:
        lm1_pts, lm1_detail = 2, "1 internal link (2+ recommended)"
    else:
        lm1_pts, lm1_detail = 0, "no internal links found"
    add("LM1", "Links & Media", "2+ internal links with descriptive anchors", lm1_pts, 5, il_ok and not vague_links,
        lm1_detail, "P1")

    if not external_links:
        lm3_pts, lm3_ok, lm3_detail = 5, True, "no external links to check"
    elif not ext_missing_rel:
        lm3_pts, lm3_ok, lm3_detail = 5, True, f"all {len(external_links)} external link(s) carry rel"
    else:
        lm3_ok = False
        ratio = 1 - len(ext_missing_rel) / len(external_links)
        lm3_pts = round(5 * ratio, 2)
        sample = ext_missing_rel[0]["href"][:60]
        lm3_detail = f"{len(ext_missing_rel)} of {len(external_links)} external link(s) missing rel=\"noopener\" (e.g. {sample})"
    add("LM3", "Links & Media", "External links carry rel attributes", lm3_pts, 5, lm3_ok, lm3_detail, "P1")

    if not images:
        lm4_pts, lm4_ok, lm4_detail = 5, True, "no images to check"
    elif not images_missing_alt:
        lm4_pts, lm4_ok, lm4_detail = 5, True, f"all {len(images)} image(s) have alt text"
    else:
        lm4_ok = False
        lm4_pts = round(5 * (1 - len(images_missing_alt) / len(images)), 2)
        lm4_detail = f"{len(images_missing_alt)} of {len(images)} image(s) missing alt text"
    add("LM4", "Links & Media", "Every image has alt text", lm4_pts, 5, lm4_ok, lm4_detail, "P1")

    # 6. Trust & Schema (15)
    if ld_blocks and ld_valid == len(ld_blocks):
        ts1_pts, ts1_ok, ts1_detail = 5, True, f"{ld_valid} JSON-LD block(s) valid: " + ", ".join(sorted(set(schema_types)))
    elif ld_blocks:
        ts1_pts, ts1_ok, ts1_detail = 0, False, "invalid JSON-LD: " + "; ".join(ld_errors[:2])
    else:
        ts1_pts, ts1_ok, ts1_detail = 0, False, "no JSON-LD schema block found"
    add("TS1", "Trust & Schema", "Valid JSON-LD schema", ts1_pts, 5, ts1_ok, ts1_detail, "P0" if ld_blocks else "P1")

    if faq_questions == 0:
        ts2_pts, ts2_ok, ts2_detail = 0, False, "no FAQPage schema with mainEntity found"
    elif faq_questions == visible_faq:
        ts2_pts, ts2_ok, ts2_detail = 3, True, f"FAQPage has {faq_questions} questions; visible FAQ has {visible_faq}"
    else:
        ts2_pts, ts2_ok, ts2_detail = (1.5 if visible_faq else 0), False, f"FAQPage has {faq_questions} questions but visible FAQ has {visible_faq}"
    add("TS2", "Trust & Schema", "FAQ schema matches visible FAQ", ts2_pts, 3, ts2_ok, ts2_detail, "P0" if faq_questions or visible_faq else "P1")

    if not has_affiliate_program:
        ts3_pts, ts3_ok, ts3_detail = 4, True, "no affiliate links detected"
    elif has_disclosure_early:
        ts3_pts, ts3_ok, ts3_detail = 4, True, "disclosure found in the first 400 words"
    else:
        ts3_pts, ts3_ok, ts3_detail = 0, False, "affiliate link present but no disclosure in the first 400 words"
    add("TS3", "Trust & Schema", "Affiliate disclosure before first affiliate link", ts3_pts, 4, ts3_ok, ts3_detail, "P0")

    if has_author and has_date:
        ts4_pts, ts4_ok, ts4_detail = 3, True, f"author: {author[:40]}; date: {date[:20]}"
    elif has_author or has_date:
        ts4_pts, ts4_ok, ts4_detail = 1.5, False, "only one of author/date present"
    else:
        ts4_pts, ts4_ok, ts4_detail = 0, False, "author and date missing (frontmatter 'author', 'date')"
    add("TS4", "Trust & Schema", "Author and date present", ts4_pts, 3, ts4_ok, ts4_detail, "P2")

    # ---------------------------------------------------------------------- #
    # Totals
    # ---------------------------------------------------------------------- #
    cat_scores = {k: 0.0 for k in CATEGORY_MAX}
    for c in checks:
        if c["category"] in cat_scores:
            cat_scores[c["category"]] += c["points"]
    total = round(sum(cat_scores.values()))
    total = max(0, min(100, total))

    fixes = {"P0": [], "P1": [], "P2": []}
    for c in checks:
        if c["priority"] and c["status"] != "pass":
            fixes[c["priority"]].append(f"[{c['id']}] {c['label']} — {c['detail']}")

    return {
        "file": filename,
        "keyword": keyword,
        "word_count": word_count,
        "score": int(total),
        "grade": grade_for(int(total)),
        "categories": [
            {"name": k, "score": round(cat_scores[k], 1), "max": v}
            for k, v in CATEGORY_MAX.items()
        ],
        "metrics": {
            "title_length": len(title_plain),
            "meta_length": len(description),
            "slug": slug,
            "h1_count": len(h1s),
            "h2_count": len(h2s),
            "keyword_occurrences": kw_count,
            "keyword_density_pct": round(density, 2),
            "avg_sentence_words": round(avg_sentence, 1),
            "flesch_reading_ease": round(flesch, 1),
            "internal_links": len(internal_links),
            "external_links": len(external_links),
            "images": len(images),
            "images_missing_alt": len(images_missing_alt),
            "faq_schema_questions": faq_questions,
            "visible_faq_questions": visible_faq,
            "schema_types": sorted(set(schema_types)),
        },
        "checks": checks,
        "fixes": fixes,
    }


def render_text(r: dict) -> str:
    lines = []
    lines.append(f"SEO Pre-Publish Audit — {r['file']}")
    lines.append(f"Keyword: \"{r['keyword']}\"  ·  Words: {r['word_count']}  ·  Score: {r['score']}/100  Grade: {r['grade']}")
    lines.append("")
    lines.append("Category breakdown")
    for c in r["categories"]:
        lines.append(f"  {c['name']:<16} {c['score']:>5} / {c['max']}")
    lines.append("")
    m = r["metrics"]
    lines.append("Metrics")
    lines.append(f"  title {m['title_length']} chars · meta {m['meta_length']} chars · slug '{m['slug']}'")
    lines.append(f"  keyword {m['keyword_occurrences']}x ({m['keyword_density_pct']}%) · H1 {m['h1_count']} · H2 {m['h2_count']}")
    lines.append(f"  avg sentence {m['avg_sentence_words']} words · Flesch {m['flesch_reading_ease']}")
    lines.append(f"  internal links {m['internal_links']} · external links {m['external_links']} · images {m['images']} (missing alt: {m['images_missing_alt']})")
    lines.append(f"  FAQ schema {m['faq_schema_questions']} questions · visible FAQ {m['visible_faq_questions']} · schema: {', '.join(m['schema_types']) or 'none'}")
    lines.append("")
    for pri in ("P0", "P1", "P2"):
        items = r["fixes"][pri]
        if items:
            lines.append(f"{pri} fixes")
            for it in items:
                lines.append(f"  - {it}")
            lines.append("")
    passed = [c for c in r["checks"] if c["status"] == "pass"]
    lines.append(f"Passed checks: {len(passed)} / {len(r['checks'])}")
    for c in passed:
        lines.append(f"  ✓ [{c['id']}] {c['label']} — {c['detail']}")
    if not any(r["fixes"].values()):
        lines.append("")
        lines.append("No fixes needed — this article is ready to publish.")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Pre-publish SEO and readability audit for a Markdown article."
    )
    p.add_argument("file", help="Path to the Markdown (or text) article")
    p.add_argument("--keyword", help="Primary keyword phrase")
    p.add_argument("--title", help="Override title (default: frontmatter title or first H1)")
    p.add_argument("--meta", help="Override meta description (default: frontmatter description)")
    p.add_argument("--slug", help="Override slug (default: frontmatter slug or derived from title)")
    p.add_argument("--min-score", type=int, default=None, help="Exit with code 2 if the score is below this value")
    p.add_argument("--json", action="store_true", help="Print the full result as JSON")
    args = p.parse_args(argv)

    path = Path(args.file)
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read '{args.file}': {exc}", file=sys.stderr)
        return 1

    result = audit(text, path.name, keyword_arg=args.keyword, title_arg=args.title,
                   meta_arg=args.meta, slug_arg=args.slug)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render_text(result))

    if args.min_score is not None and result["score"] < args.min_score:
        if not args.json:
            print(f"\nFAIL: score {result['score']} is below --min-score {args.min_score}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
