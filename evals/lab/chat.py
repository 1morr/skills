#!/usr/bin/env python3
"""Talk to the agent under test as its user, through its Orca terminal.

usage: chat.py <run> say "<text>"     type a message, press Enter, then wait for the reply
       chat.py <run> key <enter|up|down|left|right|esc|tab> [times]   answer a menu
       chat.py <run> type "<text>"    type without Enter (for a write-in menu option)
       chat.py <run> wait             wait until the agent needs you again
       chat.py <run> last             print the agent's last message again
       chat.py <run> screen           print what the terminal shows now

<run> names $STEER_LAB/runs/<run>/brain.json, written by start.sh. What you typed is logged
to runs/<run>/user.log beside it.

Every command ends by printing one of:
  == REPLY ==    the agent finished its turn; its message follows
  == MENU ==     the agent is showing a question menu; the screen follows
  == WORKING ==  still busy after 4 minutes (it or its workers); run `wait` again
"""
import json
import os
import subprocess
import sys
import time

LAB = os.environ.get("STEER_LAB") or sys.exit("set STEER_LAB to a folder outside this repo")
KEYS = {"up": "\x1b[A", "down": "\x1b[B", "right": "\x1b[C", "left": "\x1b[D", "esc": "\x1b", "tab": "\t"}


def orca(*args):
    done = subprocess.run(["orca"] + list(args) + ["--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        return json.loads(done.stdout.decode("utf-8", "replace"))
    except ValueError:
        return {"ok": False, "error": {"message": done.stderr.decode("utf-8", "replace")}}


def agents(repo):
    data = orca("agent", "list")
    return [a for a in data.get("result", {}).get("agents", []) if a.get("repo") == repo]


def brain(cfg):
    for agent in agents(cfg["repo"]):
        pane = agent.get("paneKey") or ""
        if cfg.get("pane") and pane == cfg["pane"]:
            return agent
    return None


def screen(cfg, rows=45):
    data = orca("terminal", "read", "--terminal", cfg["handle"], "--screen")
    tail = data.get("result", {}).get("terminal", {}).get("tail", [])
    return "\n".join(line.rstrip() for line in tail[-rows:])


def idle(cfg, timeout_ms):
    data = orca("terminal", "wait", "--terminal", cfg["handle"], "--for", "tui-idle", "--timeout-ms", str(timeout_ms))
    wait = data.get("result", {}).get("wait", {})
    if wait.get("blockedReason") == "agent-interactive-prompt":
        return "menu"
    return "idle" if wait.get("satisfied") else "busy"


def busy_workers(cfg):
    me = brain(cfg)
    return [a for a in agents(cfg["repo"]) if a.get("state") == "working" and (me is None or a["orcaSessionId"] != me["orcaSessionId"])]


def last_message(cfg):
    me = brain(cfg)
    return (me or {}).get("lastAssistantMessage") or "(no message recorded; use `screen`)"


def wait(cfg, limit=240):
    start = time.time()
    while time.time() - start < limit:
        state = idle(cfg, 30000)
        if state == "menu":
            print("== MENU ==")
            print(screen(cfg))
            return
        if state == "idle" and not busy_workers(cfg):
            before = last_message(cfg)
            time.sleep(20)
            if idle(cfg, 1000) == "idle" and not busy_workers(cfg) and last_message(cfg) == before:
                print("== REPLY ==")
                print(before)
                return
        elif state == "idle":
            time.sleep(15)
    print("== WORKING ==")
    print("busy workers: %d. Run `wait` again." % len(busy_workers(cfg)))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    run, command = argv[0], argv[1]
    with open(os.path.join(LAB, "runs", run, "brain.json")) as handle:
        cfg = json.load(handle)
    log = os.path.join(LAB, "runs", run, "user.log")
    if command in ("say", "type", "key"):
        with open(log, "a") as handle:
            handle.write("%s %s %s\n" % (time.strftime("%H:%M:%S"), command, " ".join(argv[2:])))
    if command == "say":
        orca("terminal", "send", "--terminal", cfg["handle"], "--text", argv[2], "--enter", "--wait-submit", "15")
        time.sleep(5)
        wait(cfg)
    elif command == "type":
        orca("terminal", "send", "--terminal", cfg["handle"], "--text", argv[2])
        time.sleep(1)
        print(screen(cfg))
    elif command == "key":
        times = int(argv[3]) if len(argv) > 3 else 1
        for _ in range(times):
            if argv[2] == "enter":
                orca("terminal", "send", "--terminal", cfg["handle"], "--enter")
            else:
                orca("terminal", "send", "--terminal", cfg["handle"], "--text", KEYS[argv[2]])
            time.sleep(1.5)
        wait(cfg)
    elif command == "wait":
        wait(cfg)
    elif command == "last":
        print(last_message(cfg))
    elif command == "screen":
        print(screen(cfg))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
