"""Open the 3D Model Viewer beside a pane when its project has models.

    python3 show_if_models.py --pane %3

For hooks that run as you: Claude Code's (SessionStart, Stop) and your shell's
(zsh chpwd). It finds the pane's project with the viewer's own rules, and when
the project has models and the pane's window shows no viewer, launches one
beside the pane, as wide as a side pane.

Closing the viewer is remembered: for that window and project it opens again
only when a model newer than the ones it last showed appears ("you made a new
model; here it is"). Quiet and quick: it prints nothing unless --verbose, and
exits 0 whatever happens, so a hook never fails because of it.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# No __pycache__ in the installed package: Dreamer would see it as edited.
sys.dont_write_bytecode = True
import model_viewer as mv  # the viewer's own rules for projects and models

APP = "msrdic.3d-model-viewer"
WIDTH = 50  # columns, as a side pane
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     APP, "shown.json")
DREAM = shutil.which("dream") or os.path.expanduser("~/.local/bin/dream")
TMUX = shutil.which("tmux") or "/opt/homebrew/bin/tmux"


def rpc(method, params=None):
    msg = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    out = subprocess.run([DREAM, "rpc"], input=msg, capture_output=True, text=True, timeout=5).stdout
    return json.loads(out).get("result") or {}


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f)
    os.replace(tmp, STATE)


def launch(pane_id, window, say):
    out = subprocess.run([DREAM, "app", "launch", APP, "--beside", "%%%d" % pane_id],
                         capture_output=True, text=True, timeout=15)
    if out.returncode != 0:
        say("launch failed: %s" % (out.stderr.strip() or out.stdout.strip()))
        return False
    # As wide as a side pane, not half the window.
    time.sleep(0.5)
    for p in rpc("tmux.topology").get("panes") or []:
        if p["window"] == window and (p.get("app") or {}).get("app_id") == APP:
            subprocess.run([TMUX, "-L", "dreamer", "resize-pane", "-t", "%%%d" % p["id"], "-x", str(WIDTH)],
                           capture_output=True, timeout=5)
    return True


def decide(pane_id, say, always=False):
    topo = rpc("tmux.topology")
    panes = {p["id"]: p for p in topo.get("panes") or []}
    me = panes.get(pane_id)
    if not me:
        return say("no pane %%%d" % pane_id)
    window = me["window"]
    if always:
        # Asked for: open it whatever the project holds, unless it is there.
        if any(p["window"] == window and (p.get("app") or {}).get("app_id") == APP for p in panes.values()):
            return say("already shown in window @%d" % window)
        return launch(pane_id, window, say) and say("opened beside %%%d" % pane_id)
    terms = {t["pane"]: t for t in rpc("terminal.list").get("terminals") or []}
    folder = mv.path_of((terms.get(pane_id) or {}).get("cwd"))
    if not folder or not os.path.isdir(folder):
        return say("pane %%%d has no folder" % pane_id)
    root, in_git = mv.project_of(folder)
    if not in_git and mv.too_wide(root):
        return say("%s is not a project" % root)
    models = mv.scan(root, in_git)
    if not models:
        return say("no models in %s" % root)
    newest = max(m["mtime"] for m in models)
    shown_here = any(p["window"] == window and (p.get("app") or {}).get("app_id") == APP
                     for p in panes.values())
    state = load_state()
    key = "@%d|%s" % (window, root)
    if shown_here:
        # Remember what it shows, so a close is told apart from "not yet".
        state[key] = max(newest, state.get(key, 0))
        save_state(state)
        return say("already shown in window @%d" % window)
    if key in state and newest <= state[key]:
        return say("closed in window @%d; no newer model since" % window)
    if not launch(pane_id, window, say):
        return
    state[key] = newest
    save_state(state)
    say("opened beside %%%d: %d models in %s" % (pane_id, len(models), root))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pane", default=os.environ.get("TMUX_PANE", ""), help="the pane, as %%N (default $TMUX_PANE)")
    ap.add_argument("--open", action="store_true",
                    help="open it now, models or not (for a command you type)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    say = (lambda m: print(m)) if (a.verbose or a.open) else (lambda m: None)
    try:
        if not a.pane.startswith("%"):
            return say("Not in a Dreamer pane: open Dreamer and run it there.")
        decide(int(a.pane[1:]), say, always=a.open)
    except Exception as e:  # a hook must never fail
        say("skipped: %s" % e)


if __name__ == "__main__":
    main()
