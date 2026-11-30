#!/usr/bin/env python3
"""PR の差分と plan.json から、レビュー用の artifact（HTML）を組み立てる。

使い方:
    python3 build.py <作業ディレクトリ> --annotate
        pr.diff を hunk に分け、hunk ごとに ID（H1, H2, ...）を付けた diff_annotated.txt を書き出す。
        plan.json はこれを読んで書く
    python3 build.py <作業ディレクトリ> [--plan plan.json] [--review review.json] [--out review.html] [--no-review]
        pr.json・pr.diff・plan.json から artifact を組み立てる。review.json（Claude のレビュー）があれば、
        その指摘を差分の行・ファイル・変更点・PR 全体にコメントとして入れる。--no-review を付けると読み込まない

作業ディレクトリに置くもの:
    pr.json   PR のメタデータ。url, owner, repo, number, title, body, author, head, base, headSha
              （gh pr view --json の headRefName・baseRefName・headRefOid、author.login の形でもよい）
    pr.diff   PR の差分（unified diff）

plan.json の形は references/plan-schema.md、review.json の形は references/review.md を参照。
どのスライドにも入っていない hunk は「その他の変更」スライドに自動で入れる。
"""
import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "assets" / "template.html"
I18N = ROOT / "assets" / "i18n"
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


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


def load_pr(wd: Path, files: list[dict]) -> dict:
    """pr.json を読む。gh pr view --json の項目名でも受け付ける"""
    f = wd / "pr.json"
    if not f.exists():
        fail(f"{f} がありません")
    pr = json.loads(f.read_text())
    author = pr.get("author")
    pr["author"] = author.get("login") if isinstance(author, dict) else author
    pr.setdefault("head", pr.get("headRefName"))
    pr.setdefault("base", pr.get("baseRefName"))
    pr.setdefault("headSha", pr.get("headRefOid"))
    m = re.match(r"https?://[^/]+/([^/]+)/([^/]+)/pull/(\d+)", pr.get("url") or "")
    if m:
        pr.setdefault("owner", m.group(1))
        pr.setdefault("repo", m.group(2))
        pr.setdefault("number", int(m.group(3)))
    missing = [k for k in ("url", "owner", "repo", "number", "title") if not pr.get(k)]
    if missing:
        fail(f"pr.json に {', '.join(missing)} がありません")
    pr.setdefault("additions", sum(x["additions"] for x in files))
    pr.setdefault("deletions", sum(x["deletions"] for x in files))
    pr.setdefault("changedFiles", len(files))
    return pr


def load_ui(plan: dict) -> tuple[str, dict]:
    """画面の文言を決める。plan.lang の言語ファイルがあればそれを使い、plan.ui で上書きする。
    言語ファイルがない言語では、plan.ui に en.json のすべてのキーの訳が要る。"""
    lang = plan.get("lang") or "en"
    base = json.loads((I18N / "en.json").read_text())
    for cand in (lang, lang.split("-")[0]):
        f = I18N / f"{cand}.json"
        if f.exists():
            ui = {**base, **json.loads(f.read_text())}
            break
    else:
        ui = None
    overrides = plan.get("ui") or {}
    if ui is None:
        missing = [k for k in base if k not in overrides]
        if missing:
            fail(f"assets/i18n/{lang}.json がありません。plan.json の ui に en.json の全キーの訳を入れてください。"
                 f"足りないキー: {', '.join(missing)}")
        ui = dict(base)
    unknown = [k for k in overrides if k not in base]
    if unknown:
        print(f"warning: ui の未知のキー: {', '.join(unknown)}")
    ui.update(overrides)
    return lang, ui


MERMAID_KINDS = ("flowchart", "graph", "sequenceDiagram", "stateDiagram", "stateDiagram-v2", "classDiagram", "erDiagram")


def check_diagram(dg, where: str):
    """diagram を {"code", "caption"} にそろえる。文字列だけのときは code とみなす。"""
    if dg is None:
        return None
    if isinstance(dg, str):
        dg = {"code": dg}
    if not isinstance(dg, dict) or not isinstance(dg.get("code"), str) or not dg["code"].strip():
        fail(f"{where}: diagram には Mermaid のコードを code に入れてください")
    code = dg["code"].strip()
    first = next((l.strip() for l in code.splitlines() if l.strip() and not l.strip().startswith("%%")), "")
    if not first.startswith(MERMAID_KINDS):
        print(f"warning: {where}: diagram の図の種類「{first.split()[0] if first else ''}」は想定外です"
              f"（{', '.join(MERMAID_KINDS)} のどれかを使ってください）")
    if code.count("\n") + 1 > 40:
        print(f"warning: {where}: diagram が {code.count(chr(10)) + 1} 行あります。要素を絞ってください")
    if re.search(r"^\s*(classDef|style|linkStyle)\b", code, re.M):
        print(f"warning: {where}: diagram に classDef・style・linkStyle があります。色は added・removed・changed のクラスで付けてください")
    out = {"code": code}
    if dg.get("caption"):
        out["caption"] = str(dg["caption"])
    return out


REVIEW_KINDS = ("question", "change", "suggest", "nit", "good")


def resolve_review(rv: dict, slides: list[dict], files: list[dict], warnings: list[str]) -> dict:
    """review.json の指摘を、表示する場所（行・ファイル・変更点・PR 全体）に割り当てる。"""
    if not isinstance(rv, dict):
        fail("review.json はオブジェクトにしてください")
    by_path = {f["path"]: f for f in files}
    items = []
    seen_ids: set[str] = set()
    for i, c in enumerate(rv.get("comments") or []):
        where = f"review.json の comments[{i}]"
        if not isinstance(c, dict) or not str(c.get("body") or "").strip():
            fail(f"{where}: body がありません")
        kind = c.get("kind")
        if kind not in REVIEW_KINDS:
            fail(f"{where}: kind は {', '.join(REVIEW_KINDS)} のどれかにしてください（{kind!r}）")
        # 採用の状態は閲覧者のブラウザに id で残るので、作り直しても同じ指摘は同じ id になるようにする
        rid = "r" + hashlib.sha1(json.dumps([kind, c.get("path"), c.get("line"), c["body"]], ensure_ascii=False).encode()).hexdigest()[:10]
        while rid in seen_ids:
            rid += "x"
        seen_ids.add(rid)
        item = {"id": rid, "kind": kind, "body": str(c["body"]).strip()}
        slide = None
        if c.get("slide") is not None:
            n = c["slide"]
            if not isinstance(n, int) or not 1 <= n <= len(slides):
                fail(f"{where}: slide は 1〜{len(slides)} の番号にしてください（{n!r}）")
            slide = slides[n - 1]
        path = c.get("path")
        if not path:
            if c.get("line") is not None:
                fail(f"{where}: line には path が要ります")
            item["scope"] = "slide" if slide else "pr"
            if slide:
                item["slide"] = slide["id"]
            items.append(item)
            continue
        if path not in by_path:
            fail(f"{where}: 差分にないファイル {path}")
        item["path"] = path
        line = c.get("line")
        hid = idx = None
        side = "LEFT" if str(c.get("side") or "RIGHT").upper() == "LEFT" else "RIGHT"
        if line is not None:
            if not isinstance(line, int):
                fail(f"{where}: line は数にしてください")
            key, types = ("o", "- ") if side == "LEFT" else ("n", "+ ")
            for h in by_path[path]["hunks"]:
                for j, ln in enumerate(h["lines"]):
                    if ln["t"] in types and ln.get(key) == line:
                        hid, idx = h["id"], j
                        break
                if hid:
                    break
            if hid is None:
                warnings.append(f"{where}: {path} の {'L-' if side == 'LEFT' else 'L'}{line} は差分にないため、ファイル全体への指摘にしました")
                item["line"] = line
                item["side"] = side
        if hid:
            start = idx
            sl = c.get("startLine")
            if sl is not None and sl != line:
                sside = "LEFT" if str(c.get("startSide") or side).upper() == "LEFT" else "RIGHT"
                skey, stypes = ("o", "- ") if sside == "LEFT" else ("n", "+ ")
                lines = next(h for h in by_path[path]["hunks"] if h["id"] == hid)["lines"]
                cand = [j for j, ln in enumerate(lines) if ln["t"] in stypes and ln.get(skey) == sl and j <= idx]
                if cand:
                    start = cand[0]
                else:
                    warnings.append(f"{where}: startLine {sl} が line と同じ hunk にないため、1行への指摘にしました")
            holders = [s for s in slides if any(hid in r["hunks"] for r in s["refs"])]
            target = slide if slide in holders else holders[0]
            item.update({"scope": "line", "slide": target["id"], "hid": hid, "a": start, "b": idx})
        else:
            holders = [s for s in slides if any(r["path"] == path for r in s["refs"])]
            target = slide if slide in holders else holders[0]
            item.update({"scope": "file", "slide": target["id"]})
        if slide and slide is not target:
            warnings.append(f"{where}: slide {c['slide']} に {path} がないため、{target['title']} に出します")
        items.append(item)
    out = {"items": items}
    for k in ("procedure", "summary"):
        if rv.get(k):
            out[k] = str(rv[k])
    return out


def fail(msg: str) -> None:
    sys.exit(f"error: {msg}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--review", type=Path)
    ap.add_argument("--no-review", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--annotate", action="store_true")
    a = ap.parse_args()
    wd: Path = a.workdir
    plan_path = a.plan or wd / "plan.json"
    review_path = a.review or wd / "review.json"
    if a.review and not a.review.exists():
        fail(f"{a.review} がありません")
    out_path = a.out or wd / "review.html"

    diff_path = wd / "pr.diff"
    if not diff_path.exists():
        fail(f"{diff_path} がありません")
    files = parse_diff(diff_path.read_text())
    if not files:
        fail(f"{diff_path} に差分がありません")
    pr = load_pr(wd, files)
    if a.annotate:
        (wd / "diff_annotated.txt").write_text(annotate(files))
        n_hunks = sum(len(f["hunks"]) for f in files)
        print(f"{pr['owner']}/{pr['repo']}#{pr['number']}: {pr['title']}")
        print(f"files={len(files)} hunks={n_hunks} +{pr['additions']} -{pr['deletions']} -> {wd / 'diff_annotated.txt'}")
        return
    plan = json.loads(plan_path.read_text())
    lang, ui = load_ui(plan)

    hunk_file: dict[str, str] = {}
    hunks: dict[str, dict] = {}
    file_meta: dict[str, dict] = {}
    file_hunks: dict[str, list[str]] = {}
    for f in files:
        file_meta[f["path"]] = {k: f[k] for k in ("path", "oldPath", "status", "binary", "additions", "deletions")}
        file_hunks[f["path"]] = [h["id"] for h in f["hunks"]]
        for h in f["hunks"]:
            hunk_file[h["id"]] = f["path"]
            hunks[h["id"]] = {"path": f["path"], "header": h["header"], "context": h["context"], "lines": h["lines"]}

    if "slides" not in plan or not plan["slides"]:
        fail("plan.json に slides がありません")

    used: set[str] = set()
    used_files: set[str] = set()
    warnings: list[str] = []
    out_slides = []

    def resolve(slide: dict, idx: int) -> dict:
        ids: list[str] = []
        for hid in slide.get("hunks", []):
            if hid not in hunks:
                fail(f"スライド {idx + 1}「{slide.get('title')}」: 存在しない hunk {hid}")
            ids.append(hid)
        extra_files = []
        for p in slide.get("files", []):
            if p not in file_meta:
                fail(f"スライド {idx + 1}「{slide.get('title')}」: 差分にないファイル {p}")
            if file_hunks[p]:
                ids.extend(file_hunks[p])
            else:
                extra_files.append(p)
        seen = set()
        refs: list[dict] = []
        by_path: dict[str, dict] = {}
        for hid in ids:
            if hid in seen:
                continue
            seen.add(hid)
            if hid in used:
                warnings.append(f"{hid} が複数のスライドに入っています（スライド {idx + 1}）")
            used.add(hid)
            p = hunk_file[hid]
            if p not in by_path:
                by_path[p] = {"path": p, "hunks": []}
                refs.append(by_path[p])
            by_path[p]["hunks"].append(hid)
        for p in extra_files:
            used_files.add(p)
            if p not in by_path:
                by_path[p] = {"path": p, "hunks": []}
                refs.append(by_path[p])
        # ファイル内では hunk を元の順に並べる
        order = {hid: i for i, hid in enumerate(hunks)}
        for r in refs:
            r["hunks"].sort(key=order.__getitem__)
            used_files.add(r["path"])
        notes = slide.get("notes") or {}
        for k in notes:
            if k not in hunks and k not in file_meta:
                warnings.append(f"notes のキー {k} は hunk ID でもファイルでもありません")
        out = {
            "id": f"s{idx + 1}",
            "title": slide["title"],
            "summary": slide.get("summary", ""),
            "points": slide.get("points", []),
            "notes": notes,
            "collapsed": slide.get("collapsed", []),
            "refs": refs,
        }
        dg = check_diagram(slide.get("diagram"), f"スライド {idx + 1}「{slide.get('title')}」")
        if dg:
            out["diagram"] = dg
        return out

    for i, s in enumerate(plan["slides"]):
        if not s.get("title"):
            fail(f"スライド {i + 1} に title がありません")
        out_slides.append(resolve(s, i))

    rest = [hid for hid in hunks if hid not in used]
    rest_files = [p for p, m in file_meta.items() if not file_hunks[p] and p not in used_files]
    if rest or rest_files:
        warnings.append(f"どのスライドにもない hunk {len(rest)} 件、ファイル {len(rest_files)} 件を「その他の変更」に入れました: "
                        + ", ".join(rest + rest_files))
        out_slides.append(resolve({
            "title": ui["other.title"],
            "summary": ui["other.summary"],
            "hunks": rest,
            "files": rest_files,
        }, len(out_slides)))

    about = dict(plan.get("about", {}))
    if "diagram" in about:
        about["diagram"] = check_diagram(about["diagram"], "about")
        if not about["diagram"]:
            del about["diagram"]

    review = None
    if not a.no_review and review_path.exists():
        review = resolve_review(json.loads(review_path.read_text()), out_slides, files, warnings)

    data = {
        "version": 1,
        "lang": lang,
        "ui": ui,
        "pr": {
            "url": pr["url"], "owner": pr["owner"], "repo": pr["repo"], "number": pr["number"],
            "title": pr["title"], "body": pr.get("body", ""), "author": pr.get("author"),
            "head": pr.get("head"), "base": pr.get("base"), "headSha": pr.get("headSha"),
            "additions": pr.get("additions"), "deletions": pr.get("deletions"), "changedFiles": pr.get("changedFiles"),
        },
        "about": about,
        "slides": out_slides,
        "files": file_meta,
        "hunks": hunks,
    }
    if review:
        data["review"] = review

    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    page_title = plan.get("pageTitle") or f"{pr['repo']} #{pr['number']}"
    tpl = TEMPLATE.read_text()
    if "__DATA__" not in tpl or "__TITLE__" not in tpl:
        fail("template.html に __DATA__ / __TITLE__ がありません")
    page = tpl.replace("__TITLE__", html.escape(page_title)).replace("__DATA__", blob)
    out_path.write_text(page)

    for w in warnings:
        print(f"warning: {w}")
    rv = f" review={len(review['items'])}" if review else ""
    print(f"slides={len(out_slides)} hunks={len(hunks)}{rv} -> {out_path} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
