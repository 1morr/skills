#!/usr/bin/env python3
"""Dump what a session did, from the conversation its harness stored on this machine: which
files it opened, which commands it ran, what it wrote. Use it to check facts a reply cannot
show, such as whether a worker read the ticket's references.

usage: transcript.py <workspace-path-suffix | conversation-id> [min-length]

Looks in the stores of Claude Code (~/.claude/projects), Codex (~/.codex/sessions) and
Antigravity (~/.gemini/antigravity-cli) and takes the newest conversation that matches.
Prints "# conversation <id> <claude|codex|antigravity>", then for every step
"--- step <n> type <t>" followed by the readable strings of that step that are at least
min-length (default 40) characters long. For Claude Code and Codex <t> is user, assistant,
"tool <name>" (a call, with its arguments) or result; for Antigravity it is the stored step number.
With a path suffix the newest conversation in that workspace is used; a workspace that held
several sessions (worker, then reviewer) needs the conversation id: the file name of the log
for Claude Code and Codex, the id history.jsonl lists for Antigravity.
Changes nothing: Antigravity's database is read from a copy.
"""
import glob
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile

HOME = os.path.expanduser("~")
CLAUDE = os.path.join(HOME, ".claude", "projects")
CODEX = os.path.join(HOME, ".codex", "sessions")
AGY = os.path.join(HOME, ".gemini", "antigravity-cli")
CODEX_NEWEST = 300  # how many of the newest Codex logs are opened to look for the workspace


def strings(node):
    """Every string inside a decoded JSON value."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            for text in strings(value):
                yield text
    elif isinstance(node, list):
        for value in node:
            for text in strings(value):
                yield text


def rows(path):
    with open(path, errors="replace") as handle:
        for line in handle:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def find_claude(want):
    """(mtime, path) of the newest Claude Code log for this id or workspace, or None."""
    if not os.path.isdir(CLAUDE):
        return None
    by_id = glob.glob(os.path.join(CLAUDE, "*", want + ".jsonl")) if "/" not in want else []
    folder = re.sub(r"[/.]", "-", want if want.startswith("/") else "/" + want)
    logs = by_id or [log for d in os.listdir(CLAUDE) if d.endswith(folder) for log in glob.glob(os.path.join(CLAUDE, d, "*.jsonl"))]
    return max(((os.path.getmtime(log), log) for log in logs), default=None)


def find_codex(want):
    """(mtime, path) of the newest Codex log for this id or workspace, or None."""
    logs = sorted(glob.glob(os.path.join(CODEX, "*", "*", "*", "rollout-*.jsonl")), key=os.path.getmtime, reverse=True)
    for log in logs:
        if "/" not in want and os.path.basename(log)[:-6].endswith(want):
            return os.path.getmtime(log), log
    suffix = want if "/" in want else "/" + want
    for log in logs[:CODEX_NEWEST]:
        with open(log, errors="replace") as handle:
            for _ in range(40):
                cwd = re.search(r'"cwd":\s*"([^"]+)"', handle.readline())
                if cwd:
                    if cwd.group(1).endswith(suffix):
                        return os.path.getmtime(log), log
                    break
    return None


def find_agy(want):
    """(mtime, conversation id) of the Antigravity conversation for this id or workspace, or None."""
    folder = os.path.join(AGY, "conversations")
    if not os.path.isdir(folder):
        return None
    found = None
    history = os.path.join(AGY, "history.jsonl")
    if os.path.exists(history):
        for row in rows(history):
            conversation = row.get("conversationId")
            if conversation and (conversation == want or (row.get("workspace") or "").endswith(want)):
                found = conversation
    if not found:
        # history.jsonl only lists messages typed into a session; one that has only had its
        # launch prompt is not there yet, so look for the path inside the newest stored conversations.
        needle = (want if "/" in want else "/" + want).encode("utf-8")
        stored = sorted((f for f in os.listdir(folder) if f.endswith(".db")),
                        key=lambda f: os.path.getmtime(os.path.join(folder, f)), reverse=True)
        for name in stored[:12]:
            with open(os.path.join(folder, name), "rb") as handle:
                if needle in handle.read():
                    found = name[:-3]
                    break
    db = os.path.join(folder, (found or "") + ".db")
    return (os.path.getmtime(db), found) if found and os.path.exists(db) else None


def steps_claude(path):
    for row in rows(path):
        content = (row.get("message") or {}).get("content")
        if row.get("type") not in ("user", "assistant") or content is None:
            continue
        if isinstance(content, str):
            yield row["type"], [content]
            continue
        for part in content:
            kind = part.get("type")
            if kind == "text":
                yield row["type"], [part.get("text") or ""]
            elif kind == "tool_use":
                yield "tool " + (part.get("name") or ""), list(strings(part.get("input")))
            elif kind == "tool_result":
                yield "result", list(strings(part.get("content")))


def steps_codex(path):
    for row in rows(path):
        item = row.get("payload") or {}
        kind = item.get("type") or ""
        if row.get("type") != "response_item":
            continue
        if kind == "message" and item.get("role") in ("user", "assistant"):
            yield item["role"], list(strings(item.get("content")))
        elif kind.endswith("_call"):
            yield "tool " + (item.get("name") or ""), list(strings(item.get("input"))) + list(strings(item.get("arguments")))
        elif kind.endswith("_call_output"):
            yield "result", list(strings(item.get("output")))


def steps_agy(conversation):
    tmp = tempfile.mkdtemp(prefix="agy-conv-")
    try:
        for ext in (".db", ".db-wal", ".db-shm"):
            src = "%s/conversations/%s%s" % (AGY, conversation, ext)
            if os.path.exists(src):
                shutil.copy(src, os.path.join(tmp, "c" + ext))
        db = sqlite3.connect(os.path.join(tmp, "c.db"))
        for _, step_type, payload in db.execute("select idx, step_type, step_payload from steps order by idx"):
            text = (payload or b"").decode("utf-8", "ignore")
            yield step_type, re.split(r"[\x00-\x08\x0b-\x1f\x7f]+", text)
        db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    want = argv[0].rstrip("/")
    min_len = int(argv[1]) if len(argv) > 1 else 40
    found = [(hit[0], kind, hit[1]) for kind, hit in (("claude", find_claude(want)), ("codex", find_codex(want)), ("antigravity", find_agy(want))) if hit]
    if not found:
        print("no conversation for " + argv[0], file=sys.stderr)
        return 1
    _, kind, where = max(found)
    name = where if kind == "antigravity" else os.path.basename(where)[:-6]
    print("# conversation", name, kind)
    steps = {"claude": steps_claude, "codex": steps_codex, "antigravity": steps_agy}[kind](where)
    for idx, (step_type, parts) in enumerate(steps):
        seen, out = set(), []
        for part in parts:
            part = part.strip()
            if len(part) >= min_len and part not in seen:
                seen.add(part)
                out.append(part)
        if out:
            print("\n--- step %s type %s" % (idx, step_type))
            for part in out:
                print(part[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
