#!/usr/bin/env python3
"""PR の情報と差分を gh で取ってきて、作業ディレクトリに書き出す。

使い方:
    python3 fetch_pr.py <PR URL> <作業ディレクトリ>

書き出すもの:
    pr.json             PR のメタデータ（タイトル、本文、head SHA など）
    diff.json           差分をファイルと hunk に分けたもの（build.py が読む）
    diff_annotated.txt  hunk ごとに ID（H1, H2, ...）を付けた差分。plan.json を書くときに読む
    context/            ベースブランチの README と CLAUDE.md / AGENTS.md（あれば）
"""
import json
import re
import subprocess
import sys
from pathlib import Path

PR_URL_RE = re.compile(r"https?://github\.com/([^/]+)/([^/]+)/pull/(\d+)")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def parse_diff(text: str) -> list[dict]:
    files: list[dict] = []
    cur = None
    hunk = None
    o = n = 0
    hid = 0
    for raw in text.split("\n"):
        if raw.startswith("diff --git "):
            m = re.match(r"diff --git a/(.*) b/(.*)$", raw)
            cur = {
                "path": m.group(2) if m else raw[11:],
                "oldPath": m.group(1) if m else None,
                "status": "modified",
                "binary": False,
                "additions": 0,
                "deletions": 0,
                "hunks": [],
            }
            files.append(cur)
            hunk = None
            continue
        if cur is None:
            continue
        if hunk is None:
            if raw.startswith("new file mode"):
                cur["status"] = "added"
                continue
            if raw.startswith("deleted file mode"):
                cur["status"] = "deleted"
                continue
            if raw.startswith("rename from "):
                cur["status"] = "renamed"
                cur["oldPath"] = raw[len("rename from "):]
                continue
            if raw.startswith("rename to "):
                cur["path"] = raw[len("rename to "):]
                continue
            if raw.startswith("Binary files"):
                cur["binary"] = True
                continue
            if raw.startswith("--- ") or raw.startswith("+++ ") or raw.startswith("index ") \
                    or raw.startswith("similarity index") or raw.startswith("old mode") \
                    or raw.startswith("new mode"):
                continue
        m = HUNK_RE.match(raw)
        if m:
            hid += 1
            o, n = int(m.group(1)), int(m.group(3))
            hunk = {
                "id": f"H{hid}",
                "header": raw,
                "context": m.group(5),
                "lines": [],
            }
            cur["hunks"].append(hunk)
            continue
        if hunk is None or raw == "":
            continue
        t = raw[0]
        s = raw[1:]
        if t == "+":
            hunk["lines"].append({"t": "+", "n": n, "s": s})
            n += 1
            cur["additions"] += 1
        elif t == "-":
            hunk["lines"].append({"t": "-", "o": o, "s": s})
            o += 1
            cur["deletions"] += 1
        elif t == " ":
            hunk["lines"].append({"t": " ", "o": o, "n": n, "s": s})
            o += 1
            n += 1
        elif t == "\\":
            hunk["lines"].append({"t": "\\", "s": s.strip()})
    for f in files:
        if f["status"] == "renamed" and f["oldPath"] == f["path"]:
            f["status"] = "modified"
        if f["status"] == "modified" and f["oldPath"] == f["path"]:
            f["oldPath"] = None
    return files


def annotate(files: list[dict]) -> str:
    out = []
    for f in files:
        label = f["status"]
        if f["oldPath"] and f["oldPath"] != f["path"]:
            label += f" from {f['oldPath']}"
        out.append(f"=== FILE {f['path']} ({label}, +{f['additions']} -{f['deletions']})")
        if f["binary"]:
            out.append("  (binary)")
        for h in f["hunks"]:
            out.append(f"--- [{h['id']}] {h['header']}  ({len(h['lines'])} lines)")
            for ln in h["lines"]:
                out.append(f"{ln['t']}{ln['s']}")
        out.append("")
    return "\n".join(out)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    url, workdir = sys.argv[1], Path(sys.argv[2])
    m = PR_URL_RE.match(url)
    if not m:
        sys.exit(f"PR の URL として読めません: {url}")
    owner, repo, number = m.group(1), m.group(2), int(m.group(3))
    workdir.mkdir(parents=True, exist_ok=True)

    meta = json.loads(gh(
        "pr", "view", url, "--json",
        "title,body,author,url,number,headRefName,baseRefName,headRefOid,baseRefOid,"
        "additions,deletions,changedFiles,commits,labels,state,isDraft",
    ))
    meta["owner"], meta["repo"] = owner, repo
    meta["commits"] = [
        {"oid": c["oid"][:7], "headline": c["messageHeadline"], "body": c.get("messageBody", "")}
        for c in meta.get("commits", [])
    ]
    meta["author"] = (meta.get("author") or {}).get("login")
    meta["labels"] = [lb["name"] for lb in meta.get("labels", [])]

    diff_text = gh("pr", "diff", url)
    files = parse_diff(diff_text)

    (workdir / "pr.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    (workdir / "diff.json").write_text(json.dumps(files, ensure_ascii=False))
    (workdir / "diff_annotated.txt").write_text(annotate(files))

    ctx = workdir / "context"
    ctx.mkdir(exist_ok=True)
    base = meta.get("baseRefOid") or meta.get("baseRefName")
    for name in ("README.md", "CLAUDE.md", "AGENTS.md"):
        try:
            body = subprocess.run(
                ["gh", "api", f"repos/{owner}/{repo}/contents/{name}?ref={base}",
                 "-H", "Accept: application/vnd.github.raw"],
                check=True, capture_output=True, text=True,
            ).stdout
            (ctx / name).write_text(body)
        except subprocess.CalledProcessError:
            pass

    n_hunks = sum(len(f["hunks"]) for f in files)
    print(f"{owner}/{repo}#{number}: {meta['title']}")
    print(f"files={len(files)} hunks={n_hunks} +{meta['additions']} -{meta['deletions']}")
    print(f"wrote {workdir}/pr.json, diff.json, diff_annotated.txt, context/")


if __name__ == "__main__":
    main()
