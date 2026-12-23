# SEO Audit (Markdown) — MCP Server

<!-- mcp-name: io.github.subeenstudio/seo-audit-markdown -->

An offline, dependency-free **MCP server** (stdio) that audits a Markdown article before you publish it — the same engine behind the `audit_markdown.py` script in *Solo Creator SEO & Content Pipeline OS*.

- **0–100 score + grade** (A 90+ · B 75–89 · C 60–74 · D < 60)
- **Category breakdown** — Title & Meta (15) · Keyword Usage (20) · Structure (20) · Readability (15) · Links & Media (15) · Trust & Schema (15)
- **23 checks** with pass/fail detail and prioritized **P0 / P1 / P2 fixes**
- Checks title & meta length, keyword placement and density, heading structure, paragraph length, Flesch reading ease, internal/external links, image alt text, JSON-LD schema, FAQ schema match, affiliate disclosure, author/date
- Runs locally and offline — **Python 3.9+ standard library only**, no network calls, no `pip install`

## Tools

| Tool | Input | Returns |
|---|---|---|
| `audit_markdown` | `markdown` (article text) or `path` (local file), optional `keyword`, `title`, `meta`, `slug`, `min_score`, `format` (`json` default, `text`) | `score`, `grade`, `word_count`, `categories`, `metrics`, `fixes` (P0/P1/P2), `checks` |
| `get_scoring_rubric` | — | categories, check ids/labels, max points, grade bands |

## Install

### MCP Bundle (.mcpb) — one-click

Download the latest `.mcpb` from [Releases](https://github.com/subeenstudio/seo-audit-markdown-mcp/releases/latest) and open it with an MCPB-capable desktop client (e.g. Claude Desktop on macOS / Windows).

### Manual — any MCP client with stdio support

```json
{
  "mcpServers": {
    "seo-audit-markdown": {
      "command": "python3",
      "args": ["/path/to/seo-audit-markdown-mcp/server.py"]
    }
  }
}
```

### Run from source

```bash
git clone https://github.com/subeenstudio/seo-audit-markdown-mcp.git
python3 seo-audit-markdown-mcp/server.py
```

## Example prompt

```text
Use audit_markdown on ~/posts/draft.md with keyword
"best noise cancelling headphones for open offices".
```

The result includes a `fixes` object grouped by priority:

```json
{
  "P0": ["[TS3] Affiliate disclosure before first affiliate link — ..."],
  "P1": ["[LM4] Every image has alt text — 1 image(s) missing alt"],
  "P2": ["[TM3] Slug lowercase, hyphenated, <= 60 chars — ..."]
}
```

## Registry

Official MCP Registry name: **`io.github.subeenstudio/seo-audit-markdown`** (see `server.json`).

## Glama

[![seo-audit-markdown MCP server](https://glama.ai/mcp/servers/subeenstudio/seo-audit-markdown-mcp/badges/score.svg)](https://glama.ai/mcp/servers/subeenstudio/seo-audit-markdown-mcp)

View the listing and quality score on [Glama](https://glama.ai/mcp/servers/subeenstudio/seo-audit-markdown-mcp), or test the server with [MCP Inspector](https://glama.ai/mcp/inspector).

## License

MIT — see [LICENSE](LICENSE).

## Related

- **Solo Creator SEO & Content Pipeline OS** ($39 — 3 Claude Skills, 2 n8n workflows, `audit_markdown.py`, 12-page setup guide): https://payhip.com/b/T3jpI
- Free Lite Claude Skill: https://github.com/subeenstudio/creator-seo-skill-lite
- SkillHQ listings: https://skillhq.dev/authors/subeenstudio
