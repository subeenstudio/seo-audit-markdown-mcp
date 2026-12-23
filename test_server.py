#!/usr/bin/env python3
"""End-to-end smoke test for server.py (MCP stdio, JSON-RPC 2.0).

Run:
    python3 test_server.py
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE / "server.py"
SAMPLE = HERE / "sample-article.md"
KEYWORD = "best noise cancelling headphones for open offices"


def send(proc, message):
    proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
    proc.stdin.flush()


def recv(proc):
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("server closed stdout")
    return json.loads(line)


def main():
    proc = subprocess.Popen(
        [sys.executable, str(SERVER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )

    # 1. initialize
    send(proc, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "smoke-test", "version": "1.0"}},
    })
    init = recv(proc)
    assert init["id"] == 1 and init["result"]["protocolVersion"] == "2025-06-18", init
    assert init["result"]["serverInfo"]["name"] == "seo-audit-markdown", init
    assert "tools" in init["result"]["capabilities"], init
    print("initialize: ok ->", init["result"]["serverInfo"])

    # notification (no response expected)
    send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})

    # 2. tools/list
    send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = recv(proc)
    names = [t["name"] for t in tools["result"]["tools"]]
    assert names == ["audit_markdown", "get_scoring_rubric"], names
    print("tools/list: ok ->", names)

    # 3. audit_markdown via path (sample article should score 100/A, 23 checks)
    send(proc, {
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "audit_markdown", "arguments": {"path": str(SAMPLE), "keyword": KEYWORD}},
    })
    res = recv(proc)["result"]
    assert res["isError"] is False, res
    data = json.loads(res["content"][0]["text"])
    assert data["score"] == 100 and data["grade"] == "A", data
    assert len(data["checks"]) == 23, len(data["checks"])
    assert data["fixes"] == {"P0": [], "P1": [], "P2": []}, data["fixes"]
    print("audit_markdown(path): ok ->", data["score"], data["grade"], len(data["checks"]), "checks")

    # 4. audit_markdown with inline markdown (missing meta/links -> low score + fixes)
    weak = "# A short post\n\nThis is a short piece about coffee."
    send(proc, {
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "audit_markdown",
                   "arguments": {"markdown": weak, "keyword": "coffee", "format": "text", "min_score": 75}},
    })
    res4 = recv(proc)["result"]
    assert res4["isError"] is False, res4
    text = res4["content"][0]["text"]
    assert "SEO Pre-Publish Audit" in text and "Threshold check" in text and "-> FAIL" in text, text[:500]
    print("audit_markdown(inline, text): ok ->", text.splitlines()[1])

    # 5. audit_markdown with unicode keyword + json min_score
    send(proc, {
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "audit_markdown",
                   "arguments": {"markdown": "# 제목\n\n커피 원두 고르는 법을 설명합니다. " * 20,
                                 "keyword": "커피 원두", "min_score": 60}},
    })
    res5 = recv(proc)["result"]
    d5 = json.loads(res5["content"][0]["text"])
    assert "meets_min_score" in d5 and d5["meets_min_score"] == (d5["score"] >= 60), d5
    print("audit_markdown(unicode): ok ->", d5["score"], d5["meets_min_score"])

    # 6. missing input -> tool-level error result (isError true, still a JSON-RPC result)
    send(proc, {
        "jsonrpc": "2.0", "id": 6, "method": "tools/call",
        "params": {"name": "audit_markdown", "arguments": {}},
    })
    res6 = recv(proc)["result"]
    assert res6["isError"] is True and "markdown" in res6["content"][0]["text"], res6
    print("audit_markdown(missing input): ok -> isError")

    # 7. get_scoring_rubric totals 100
    send(proc, {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                "params": {"name": "get_scoring_rubric", "arguments": {}}})
    d7 = json.loads(recv(proc)["result"]["content"][0]["text"])
    assert sum(c["max"] for c in d7["categories"]) == 100
    print("get_scoring_rubric: ok ->", sum(c["max"] for c in d7["categories"]), "points")

    # 8. unknown tool -> JSON-RPC error -32602
    send(proc, {"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                "params": {"name": "nope", "arguments": {}}})
    err8 = recv(proc)
    assert err8["error"]["code"] == -32602, err8
    print("unknown tool: ok -> -32602")

    # 9. unknown method -> -32601, ping -> {}
    send(proc, {"jsonrpc": "2.0", "id": 9, "method": "does/not/exist"})
    assert recv(proc)["error"]["code"] == -32601
    send(proc, {"jsonrpc": "2.0", "id": 10, "method": "ping"})
    assert recv(proc)["result"] == {}
    print("unknown method / ping: ok")

    proc.stdin.close()
    proc.wait(timeout=5)
    stderr = proc.stderr.read()
    assert proc.returncode == 0, (proc.returncode, stderr)
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
