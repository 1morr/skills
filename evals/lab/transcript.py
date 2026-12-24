#!/usr/bin/env python3
"""Dump what an Antigravity (neon) session did, from the conversation it stored on this machine:
which files it opened, which commands it ran, what it wrote. Use it to check facts a reply
cannot show, such as whether a worker read the ticket's references.

usage: transcript.py <workspace-path-suffix | conversation-id> [min-length]

Prints "# conversation <id>", then for every step "--- step <n> type <t>" followed by the
readable strings of that step that are at least min-length (default 40) characters long.
With a path suffix the newest conversation in that workspace is used; a workspace that held
several sessions (worker, then reviewer) needs the conversation id, which history.jsonl lists.
A session nobody has typed into yet is found by searching the twelve newest conversations for the path.
Reads ~/.gemini/antigravity-cli; it works on a copy of the database and changes nothing.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile

BASE = os.path.expanduser("~/.gemini/antigravity-cli")


def find(want):
    found = None
    with open(os.path.join(BASE, "history.jsonl"), errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            conversation = row.get("conversationId")
            if conversation and (conversation == want or (row.get("workspace") or "").endswith(want)):
                found = conversation
    if found:
        return found
    # history.jsonl only lists messages typed into a session; one that has only had its
    # launch prompt is not there yet, so look for the path inside the newest stored conversations.
    needle = (want if "/" in want else "/" + want).encode("utf-8")
    folder = os.path.join(BASE, "conversations")
    stored = sorted((f for f in os.listdir(folder) if f.endswith(".db")),
                    key=lambda f: os.path.getmtime(os.path.join(folder, f)), reverse=True)
    for name in stored[:12]:
        with open(os.path.join(folder, name), "rb") as handle:
            if needle in handle.read():
                return name[:-3]
    return None


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    min_len = int(argv[1]) if len(argv) > 1 else 40
    conversation = find(argv[0])
    if not conversation:
        print("no conversation for " + argv[0], file=sys.stderr)
        return 1
    print("# conversation", conversation)
    tmp = tempfile.mkdtemp(prefix="agy-conv-")
    try:
        for ext in (".db", ".db-wal", ".db-shm"):
            src = "%s/conversations/%s%s" % (BASE, conversation, ext)
            if os.path.exists(src):
                shutil.copy(src, os.path.join(tmp, "c" + ext))
        db = sqlite3.connect(os.path.join(tmp, "c.db"))
        for idx, step_type, payload in db.execute("select idx, step_type, step_payload from steps order by idx"):
            text = (payload or b"").decode("utf-8", "ignore")
            seen, out = set(), []
            for part in re.split(r"[\x00-\x08\x0b-\x1f\x7f]+", text):
                part = part.strip()
                if len(part) >= min_len and part not in seen:
                    seen.add(part)
                    out.append(part)
            if out:
                print("\n--- step %d type %d" % (idx, step_type))
                for part in out:
                    print(part[:6000])
        db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
