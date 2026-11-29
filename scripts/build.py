#!/usr/bin/env python3
"""fetch_pr.py の出力と plan.json から、レビュー用の artifact（HTML）を組み立てる。

使い方:
    python3 build.py <作業ディレクトリ> [--plan plan.json] [--out review.html]

plan.json の形は references/plan-schema.md を参照。
どのスライドにも入っていない hunk は「その他の変更」スライドに自動で入れる。
"""
import argparse
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "assets" / "template.html"
I18N = ROOT / "assets" / "i18n"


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


def fail(msg: str) -> None:
    sys.exit(f"error: {msg}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    wd: Path = a.workdir
    plan_path = a.plan or wd / "plan.json"
    out_path = a.out or wd / "review.html"

    pr = json.loads((wd / "pr.json").read_text())
    files = json.loads((wd / "diff.json").read_text())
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
        return {
            "id": f"s{idx + 1}",
            "title": slide["title"],
            "summary": slide.get("summary", ""),
            "points": slide.get("points", []),
            "notes": notes,
            "collapsed": slide.get("collapsed", []),
            "refs": refs,
        }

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

    data = {
        "version": 1,
        "lang": lang,
        "ui": ui,
        "pr": {
            "url": pr["url"], "owner": pr["owner"], "repo": pr["repo"], "number": pr["number"],
            "title": pr["title"], "body": pr.get("body", ""), "author": pr.get("author"),
            "head": pr.get("headRefName"), "base": pr.get("baseRefName"), "headSha": pr.get("headRefOid"),
            "additions": pr.get("additions"), "deletions": pr.get("deletions"),
            "changedFiles": pr.get("changedFiles"), "commits": pr.get("commits", []),
        },
        "about": plan.get("about", {}),
        "slides": out_slides,
        "files": file_meta,
        "hunks": hunks,
    }

    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    page_title = plan.get("pageTitle") or f"{pr['repo']} #{pr['number']}"
    tpl = TEMPLATE.read_text()
    if "__DATA__" not in tpl or "__TITLE__" not in tpl:
        fail("template.html に __DATA__ / __TITLE__ がありません")
    page = tpl.replace("__TITLE__", html.escape(page_title)).replace("__DATA__", blob)
    out_path.write_text(page)

    for w in warnings:
        print(f"warning: {w}")
    print(f"slides={len(out_slides)} hunks={len(hunks)} -> {out_path} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
