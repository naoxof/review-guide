#!/usr/bin/env python3
"""artifact から書き出したレビューの JSON（type: review-guide/v1）を、GitHub の PR レビューにする。

使い方:
    python3 post_review.py <review.json>            # 送る内容を表示するだけ（既定）
    python3 post_review.py <review.json> --post     # 実際にレビューを送る
    オプション:
      --event COMMENT|APPROVE|REQUEST_CHANGES   JSON の verdict を上書きする
      --no-prefix                               本文の先頭に [質問] などを付けない

行コメントは書き出したときの head（pr.headSha）に付ける。いまの head と違えば警告する。
GitHub が行の位置を受け付けなかったときは、その行コメントをレビュー本文に移して送り直す。
"""
import argparse
import json
import subprocess
import sys
import tempfile

# 本文の先頭に付ける種類の名前。書き出した JSON の labels（artifact の言語）を使う。「良い点」には付けない
NO_PREFIX = {"good"}
LABELS: dict[str, str] = {}


def gh_json(args: list[str], payload: dict | None = None) -> dict:
    cmd = ["gh", "api", *args]
    tmp = None
    if payload is not None:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(payload, tmp, ensure_ascii=False)
        tmp.close()
        cmd += ["--input", tmp.name]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stdout + r.stderr)
    return json.loads(r.stdout or "{}")


def body_of(c: dict, prefix: bool) -> str:
    kind = c.get("kind")
    head = f"[{LABELS[kind]}] " if prefix and kind in LABELS and kind not in NO_PREFIX else ""
    return head + c["body"].strip()


def where(c: dict) -> str:
    side = "L-" if c.get("side") == "LEFT" else "L"
    if c.get("startLine") is not None and c.get("startLine") != c.get("line"):
        return f"{c['path']} {side}{c['startLine']}-{c['line']}"
    return f"{c['path']} {side}{c['line']}"


def build(data: dict, prefix: bool, event: str | None, moved: list[dict]) -> dict:
    parts = []
    if data.get("summary"):
        parts.append(data["summary"].strip())
    general = data.get("generalComments") or []
    if general:
        lines = []
        for g in general:
            head = f"**{g.get('slide')}**" if g.get("slide") else ""
            lines.append(f"- {head} {body_of(g, prefix)}".replace("\n", "\n  "))
        parts.append("\n".join(lines))
    if moved:
        lines = [LABELS.get("unplaced", "Comments that could not be attached to a line") + ":"]
        for c in moved:
            lines.append(f"- `{where(c)}` {body_of(c, prefix)}".replace("\n", "\n  "))
        parts.append("\n".join(lines))
    comments = []
    for c in data.get("comments") or []:
        if c in moved:
            continue
        item = {"path": c["path"], "line": c["line"], "side": c.get("side", "RIGHT"), "body": body_of(c, prefix)}
        if c.get("startLine") is not None and (c["startLine"], c.get("startSide")) != (c["line"], c.get("side")):
            item["start_line"] = c["startLine"]
            item["start_side"] = c.get("startSide", item["side"])
        comments.append(item)
    payload = {"event": event or data.get("verdict") or "COMMENT", "body": "\n\n".join(parts), "comments": comments}
    if data["pr"].get("headSha"):
        payload["commit_id"] = data["pr"]["headSha"]
    return payload


def preview(data: dict, payload: dict) -> None:
    pr = data["pr"]
    print(f"PR: {pr['owner']}/{pr['repo']}#{pr['number']}  event={payload['event']}  line_comments={len(payload['comments'])}")
    if payload["body"]:
        print("\n--- review body ---")
        print(payload["body"])
    if payload["comments"]:
        print("\n--- line comments ---")
        for c in payload["comments"]:
            rng = f"{c['start_line']}-" if "start_line" in c else ""
            side = "L-" if c["side"] == "LEFT" else "L"
            print(f"* {c['path']} {side}{rng}{c['line']}")
            for ln in c["body"].splitlines():
                print(f"    {ln}")
    qa = data.get("claudeQA") or []
    if qa:
        print(f"\n(claudeQA: {len(qa)} item(s), not posted)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("json_path")
    ap.add_argument("--post", action="store_true")
    ap.add_argument("--event", choices=["COMMENT", "APPROVE", "REQUEST_CHANGES"])
    ap.add_argument("--no-prefix", action="store_true")
    a = ap.parse_args()

    raw = sys.stdin.read() if a.json_path == "-" else open(a.json_path).read()
    data = json.loads(raw)
    if data.get("type") != "review-guide/v1":
        sys.exit("not a review-guide/v1 JSON")
    LABELS.update(data.get("labels") or {})
    pr = data["pr"]
    prefix = not a.no_prefix

    cur = gh_json([f"repos/{pr['owner']}/{pr['repo']}/pulls/{pr['number']}"])
    if pr.get("headSha") and cur.get("head", {}).get("sha") != pr["headSha"]:
        print(f"warning: the PR was updated after export (exported {pr['headSha'][:7]}, now {cur['head']['sha'][:7]}). "
              "Line comments will be attached to the exported commit.")
    me = gh_json(["user"]).get("login")
    event = a.event or data.get("verdict") or "COMMENT"
    if event != "COMMENT" and me and me == (cur.get("user") or {}).get("login"):
        print(f"warning: {event} is not allowed on your own PR; using COMMENT.")
        event = "COMMENT"

    moved: list[dict] = []
    payload = build(data, prefix, event, moved)
    if not payload["body"] and not payload["comments"]:
        sys.exit("nothing to post")
    preview(data, payload)
    if not a.post:
        print("\n(dry run: nothing was posted; use --post to post)")
        return

    path = f"repos/{pr['owner']}/{pr['repo']}/pulls/{pr['number']}/reviews"
    try:
        res = gh_json(["-X", "POST", path], payload)
    except RuntimeError as e:
        msg = str(e)
        if "line" not in msg.lower() and "position" not in msg.lower() and "422" not in msg:
            sys.exit(f"failed to post:\n{msg}")
        # どの行コメントが受け付けられないかはエラーから分からないので、1件ずつ下書きのレビューで試して消す
        bad = []
        for c in data.get("comments") or []:
            probe = build({**data, "summary": "", "generalComments": [], "comments": [c]}, prefix, "COMMENT", [])
            probe.pop("event")
            try:
                pending = gh_json(["-X", "POST", path], probe)  # event なし = 下書き（pending）
                gh_json(["-X", "DELETE", f"{path}/{pending['id']}"])
            except RuntimeError:
                bad.append(c)
        if not bad:
            sys.exit(f"failed to post:\n{msg}")
        print(f"warning: moved {len(bad)} line comment(s) into the review body: " + ", ".join(where(c) for c in bad))
        payload = build(data, prefix, event, bad)
        res = gh_json(["-X", "POST", path], payload)
    print(f"\nposted: {res.get('html_url')}")


if __name__ == "__main__":
    main()
