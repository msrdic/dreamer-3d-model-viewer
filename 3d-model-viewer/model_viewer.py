"""3D Model Viewer: the 3D models of the project you are working in, and one of them in 3D.

A Dreamer process app (docs/app-protocol.md in Dreamer). It follows the pane
you work in (the active pane of the session's active window), finds the
.stl, .3mf and .obj files of that pane's project, and lists them in a native
list, as an outline of their folders. The selected model is drawn by web/index.html, which this program
serves on the loopback address with the model files. Python's standard
library only.
"""

import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

sys.dont_write_bytecode = True  # no cache files in the installed package
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dreamer_theme  # noqa: E402

APP_ID = "msrdic.3d-model-viewer"
PORT = 47630
ORIGIN = "http://127.0.0.1:%d" % PORT
HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
EXTENSIONS = (".stl", ".3mf", ".obj")
FOLLOW_S = 2  # how often to look at the pane you work in, and its models
WALK_DEPTH = 5  # outside git: how deep to look
WALK_LIMIT = 20000  # outside git: files looked at, at most
SKIP_DIRS = {"node_modules", "__pycache__", "target", "dist", "build", "venv", ".venv"}

# ---- Talking to the host (Dreamer) ----------------------------------------------

out_lock = threading.Lock()
calls = {}
call_ids = [0]


def send(message):
    with out_lock:
        sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def call(method, params=None):
    """One API method's result; raises when it is refused or unanswered."""
    with out_lock:
        call_ids[0] += 1
        n = call_ids[0]
    waiting = calls[n] = [threading.Event(), None]
    send({"type": "call", "id": n, "method": method, "params": params or {}})
    answered = waiting[0].wait(5)
    calls.pop(n, None)
    answer = waiting[1] or {}
    if not answered:
        raise RuntimeError("Dreamer did not answer %s" % method)
    if answer.get("error"):
        raise RuntimeError(answer["error"].get("message") or "%s was refused" % method)
    return answer.get("result") or {}


# ---- Finding the project and its models -----------------------------------------

def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def project_of(folder, use_git=True):
    """The repo a folder is in, else the folder itself."""
    if use_git:
        top = (git(folder, "rev-parse", "--show-toplevel") or "").strip()
        if top:
            return top, True
    return folder, False


def walk(root):
    """Files under a folder that is not a repo, nearest first, so a parent
    of many projects still finds the models near the top."""
    seen = 0
    level = [root]
    for _ in range(WALK_DEPTH + 1):
        below = []
        for d in level:
            try:
                entries = sorted(os.scandir(d), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if e.is_dir(follow_symlinks=False):
                    if not e.name.startswith(".") and e.name not in SKIP_DIRS:
                        below.append(e.path)
                elif e.name.lower().endswith(EXTENSIONS):
                    yield os.path.relpath(e.path, root)
                seen += 1
                if seen > WALK_LIMIT:
                    return
        level = below


def scan(root, in_git):
    """Every model in the project, by path, with its size, time and source."""
    if in_git:
        out = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard") or ""
        paths = [p for p in out.split("\0") if p]
    else:
        paths = list(walk(root))
    models = []
    for rel in sorted(set(paths)):
        if not rel.lower().endswith(EXTENSIONS):
            continue
        full = os.path.join(root, rel)
        try:
            st = os.stat(full)
        except OSError:
            continue  # listed by git, but deleted
        source = os.path.splitext(rel)[0] + ".scad"
        models.append({"rel": rel, "path": full, "size": st.st_size, "mtime": st.st_mtime,
                       "source": source if os.path.exists(os.path.join(root, source)) else None})
    return models


def path_of(cwd_url):
    # Panes report their folder as file://HOST/path.
    return urllib.parse.unquote(urllib.parse.urlparse(cwd_url).path) if cwd_url else ""


def folder_of_process(pid, cache={}):
    """The folder a process works in, from the system: for a pane whose
    program never said where it is (Claude Code), which Dreamer then does
    not know after it restarts. A file:// URL, like terminal.list's."""
    if not pid:
        return None
    hit = cache.get(pid)
    if hit and time.time() - hit[1] < 5:
        return hit[0]
    folder = None
    try:
        folder = os.readlink("/proc/%d/cwd" % pid)  # Linux
    except OSError:
        try:
            r = subprocess.run(["lsof", "-a", "-d", "cwd", "-p", str(pid), "-Fn"],
                               capture_output=True, timeout=3)
            folder = next((l[1:] for l in r.stdout.decode("utf-8", "replace").splitlines()
                           if l.startswith("n")), None)
        except (OSError, subprocess.TimeoutExpired):
            pass
    url = "file://" + urllib.parse.quote(folder) if folder else None
    cache[pid] = (url, time.time())
    return url


KEEP = "keep"  # the pane you work in is an app (this one, clicked): keep the project


followed = {"pane": None}  # the pane last followed in this viewer's window


def working_pane(have_project):
    """The pane you work in, in the window this viewer is in: its active
    pane, unless that is an app (this viewer, or a pinned sidebar you
    clicked); then the pane followed before, if it is still there, else
    the window's other pane that wrote last. With none, KEEP: the project
    shown stays.

    Each viewer follows its own window only, so one in another window does
    not change when you work here, and coming back to it finds its own
    project. A viewer alone in its window with no project yet, or not in
    a window (tests, previews), follows the session's active window."""
    topo = call("tmux.topology")
    terms = {t["pane"]: t for t in call("terminal.list").get("terminals") or []}
    panes = topo.get("panes") or []
    windows = {w["id"]: w for w in topo.get("windows") or []}
    pid_of = {p.get("id"): p.get("pid") for p in panes}

    def usable(t):
        if not t or t.get("command") == "dreamer-termapp" or t.get("dead"):
            return False
        if not t.get("cwd"):
            t["cwd"] = folder_of_process(pid_of.get(t.get("pane")))
        return bool(t["cwd"])
    me = next((p for p in panes if p.get("pid") == os.getppid()), None)
    own["pane"] = me["id"] if me else None
    own["widths"] = {p["id"]: p.get("width") for p in panes if p.get("id") is not None}
    own["at"] = time.time()
    if me is not None:
        mine = [p["id"] for p in panes if p.get("window") == me.get("window") and p["id"] != me["id"]]
        w = windows.get(me.get("window")) or {}
        active = w.get("active_pane")
        if active in mine and usable(terms.get(active)):
            followed["pane"] = active
            return terms[active]
        if followed["pane"] in mine and usable(terms.get(followed["pane"])):
            return terms[followed["pane"]]
        others = [terms[p] for p in mine if usable(terms.get(p))]
        if others:
            t = min(others, key=lambda t: t.get("quiet_ms") or 0)
            followed["pane"] = t["pane"]
            return t
        if have_project:
            return KEEP
        # A window of its own, and no project yet: look in the others.
    for s in topo.get("sessions") or []:
        if s.get("holding"):
            continue
        w = windows.get(s.get("active_window"))
        t = terms.get(w.get("active_pane")) if w else None
        if usable(t):
            return t
        if have_project:
            return KEEP
    others = [t for t in terms.values() if usable(t)]
    return min(others, key=lambda t: t.get("quiet_ms") or 0) if others else None


def too_wide(folder):
    """Your home folder, or one above it: not a project, and a walk of it
    finds models from anywhere (Downloads, ...)."""
    real = os.path.realpath(folder)
    return real == HOME or HOME.startswith(real.rstrip(os.sep) + os.sep) or real == os.sep


# ---- State -----------------------------------------------------------------------

state = {
    "root": None,  # the project's folder
    "sample": False,  # the project is this package's sample (tests, previews)
    "models": [],
    "selected": None,  # the model shown, by rel path: survives rescans
    "cursor": None,  # the row chosen in the list: a model's rel path, or a folder's ending in /
    "open": set(),  # the folders shown open, each ending in /
    "note": None,  # what went wrong, in words to act on
    "scanned_at": 0.0,
    "server": None,  # why the page cannot be served, or None
}
state_lock = threading.Lock()


def key_of(rel):
    return "m" + hashlib.sha1(rel.encode()).hexdigest()[:12]


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit) if n < 10 else "%d %s" % (n, unit))
        n /= 1024.0


def middle(text, most=26):
    """Cut a long path in the middle, keeping both ends (app-design.md)."""
    if len(text) <= most:
        return text
    head = (most - 1) // 3
    return text[:head] + "…" + text[-(most - 1 - head):]


def refresh():
    """Look at the pane you work in; rescan its project. Returns whether
    anything shown changed."""
    with state_lock:
        have_project = state["root"] is not None
    try:
        pane = working_pane(have_project)
    except RuntimeError as e:
        with state_lock:
            changed = state["note"] != str(e)
            state["note"] = "%s. The list shows the last project found." % e if state["root"] else str(e)
        return changed
    with state_lock:
        root, sample = state["root"], state["sample"]
    wide = None  # a folder too wide to be a project
    if pane and pane is not KEEP:
        folder = path_of(pane["cwd"])
        sample = False
        if not os.path.isdir(folder) and os.path.isdir(os.path.join(HERE, folder.lstrip("/"))):
            # Tests and previews: the fixtures name the sample project in this package.
            folder, sample = os.path.join(HERE, folder.lstrip("/")), True
        if os.path.isdir(folder):
            root, in_git = project_of(folder, use_git=not sample)
            if not in_git and too_wide(root):
                root, wide = None, folder
        else:
            root, in_git = None, False
    else:
        in_git = bool(root and not sample and git(root, "rev-parse", "--show-toplevel"))
    if wide:
        note = "Your home folder is not a project. Click a pane in a project's folder."
        with state_lock:
            changed = state["root"] is not None or state["note"] != note
            state.update(root=None, models=[], selected=None, cursor=None, open=set(), note=note,
                         scanned_at=time.time())
        return bool(changed)
    if not root:
        with state_lock:
            changed = state["root"] is not None or state["note"]
            state.update(root=None, models=[], selected=None, cursor=None, open=set(), note=None)
        return bool(changed)
    models = scan(root, in_git)
    with state_lock:
        moved = root != state["root"]
        old = {m["rel"]: m["mtime"] for m in state["models"]}
        new = {m["rel"]: m["mtime"] for m in models}
        selected = None if moved else state["selected"]
        if selected not in new:
            selected = None
        if moved or selected is None:
            # A new project: show its newest model (in a test, the first).
            if models:
                pick = models[0] if sample else max(models, key=lambda m: (m["mtime"], m["rel"]))
                selected = pick["rel"]
        else:
            # A model Claude (or you) just wrote or exported again: show it.
            fresh = [m for m in models if new[m["rel"]] != old.get(m["rel"]) and m["rel"] in old or m["rel"] not in old]
            if fresh:
                selected = max(fresh, key=lambda m: m["mtime"])["rel"]
        changed = moved or old != new or selected != state["selected"] or state["note"]
        if moved:
            state["open"], state["cursor"] = set(), None
        if selected and selected != state["selected"]:
            # A model chosen for you: open its folders, and choose its row.
            state["open"] |= folders_of(selected)
            state["cursor"] = selected
        state.update(root=root, models=models, selected=selected, note=None, sample=sample,
                     scanned_at=time.time())
    return bool(changed)


def folders_of(rel):
    """The folders a model is in, each ending in /: a/, a/b/, ..."""
    parts = rel.split("/")[:-1]
    return {"/".join(parts[:i + 1]) + "/" for i in range(len(parts))}


def outline(models, opened):
    """The rows of the list: the folders, each with what it holds below it
    when it is open, then the models beside them. A folder that holds only
    one folder is shown with it in one row (a/b/c/), as in an editor."""
    top = {"dirs": {}, "models": [], "count": 0}
    for m in models:
        node = top
        node["count"] += 1
        for part in m["rel"].split("/")[:-1]:
            node = node["dirs"].setdefault(part, {"dirs": {}, "models": [], "count": 0})
            node["count"] += 1
        node["models"].append(m)
    rows = []

    def add(node, prefix, depth, parent):
        for name in sorted(node["dirs"], key=lambda n: (n.lower(), n)):
            child, label = node["dirs"][name], name
            while not child["models"] and len(child["dirs"]) == 1:
                (sub, child), = child["dirs"].items()
                label += "/" + sub
            path = prefix + label + "/"
            is_open = path in opened
            rows.append({"id": path, "dir": True, "depth": depth, "label": label, "parent": parent,
                         "count": child["count"], "open": is_open})
            if is_open:
                add(child, path, depth + 1, path)
        for m in sorted(node["models"], key=lambda m: (m["rel"].lower(), m["rel"])):
            rows.append({"id": m["rel"], "dir": False, "depth": depth, "label": m["rel"].rsplit("/", 1)[-1],
                         "parent": parent, "model": m})

    add(top, "", 0, None)
    return rows


def cursor_at(rows, cursor, selected):
    """The index of the chosen row. A row no longer shown (its folder was
    closed, or it is gone) gives way to the nearest open folder holding it."""
    ids = [r["id"] for r in rows]
    for want in (cursor, selected):
        if want in ids:
            return ids.index(want)
        if want:
            holders = [i for i, r in enumerate(rows) if r["dir"] and want.startswith(r["id"])]
            if holders:
                return max(holders, key=lambda i: len(rows[i]["id"]))
    return 0 if rows else None


def rows_now():
    """The rows, and the chosen one's index; called with state_lock held."""
    rows = outline(state["models"], state["open"])
    return rows, cursor_at(rows, state["cursor"], state["selected"])


def choose(rows, at):
    """Choose a row; a model's row also shows that model."""
    row = rows[max(0, min(len(rows) - 1, at))]
    state["cursor"] = row["id"]
    if not row["dir"]:
        state["selected"] = row["id"]
    return row


def act(key=None, index=None):
    """A key or a click in the list. Up and Down choose, Right and Left open
    and close folders (Left on a model goes to its folder), Enter and Space
    open or close the folder chosen, a click on a folder opens or closes it.
    Returns whether anything shown changed."""
    with state_lock:
        rows, at = rows_now()
        if not rows:
            return False
        before = (state["cursor"], state["selected"], frozenset(state["open"]))
        row = rows[at]
        steps = {"Up": -1, "Down": 1, "PageUp": -10, "PageDown": 10}
        if index is not None:
            row = choose(rows, index)
            if row["dir"]:
                state["open"] ^= {row["id"]}
        elif key in steps:
            choose(rows, at + steps[key])
        elif key == "Home":
            choose(rows, 0)
        elif key == "End":
            choose(rows, len(rows) - 1)
        elif key in ("Enter", " ", "Space") and row["dir"]:
            state["cursor"] = row["id"]
            state["open"] ^= {row["id"]}
        elif key == "Right" and row["dir"]:
            state["cursor"] = row["id"]
            if not row["open"]:
                state["open"].add(row["id"])
            elif at + 1 < len(rows) and rows[at + 1]["parent"] == row["id"]:
                choose(rows, at + 1)
        elif key == "Left":
            if row["dir"] and row["open"]:
                state["cursor"] = row["id"]
                state["open"].discard(row["id"])
            elif row["parent"]:
                state["cursor"] = row["parent"]
        return (state["cursor"], state["selected"], frozenset(state["open"])) != before


# ---- Dreamer's theme: its colours, as Dreamer's window ---------------------------------

# This viewer's pane, and how many characters wide each pane is. One viewer
# serves the page for all of them, so the page names its pane (?pane=).
own = {"pane": None, "widths": {}, "at": 0.0}


def current_scheme():
    """Dreamer's theme in force, as dreamer_theme.palette gives it ("scheme" is
    dark or light, and its colours): Dreamer draws its window from the terminal
    theme, which can be dark while the system is light. None when it cannot be
    told: the page then follows the system."""
    return dreamer_theme.current()


# ---- The view -----------------------------------------------------------------------

def tree():
    with state_lock:
        s = dict(state)
    root, models = s["root"], s["models"]
    name = os.path.basename(root.rstrip("/")) if root else None
    if s["server"]:
        headline = s["server"]
    elif s["note"]:
        headline = s["note"]
    elif root is None:
        headline = "Looking for the pane you work in…" if s["scanned_at"] == 0 else \
            "No project here. Click a shell or an agent in a project folder."
    elif not models:
        headline = "No models in %s. Export an .stl, .3mf or .obj file there and it shows here." % name
    else:
        headline = "%s · %d model%s" % (name, len(models), "" if len(models) == 1 else "s")
    children = [{"key": "where", "type": "text", "text": headline}]
    if models:
        sel = next((m for m in models if m["rel"] == s["selected"]), None)
        with state_lock:
            outlined, at = rows_now()
        # One column: in a narrow side pane the name gets the whole width.
        # A folder: its disclosure sign, name and the models in it; what
        # it holds is indented below it.
        rows = []
        for r in outlined:
            indent = "  " * r["depth"]
            if r["dir"]:
                text = "%s%s %s/  %d model%s" % (indent, "▾" if r["open"] else "▸", middle(r["label"]),
                                                 r["count"], "" if r["count"] == 1 else "s")
            else:
                text = "%s  %s  %s" % (indent, middle(r["label"]), human_size(r["model"]["size"]))
            rows.append({"key": "d" + key_of(r["id"])[1:] if r["dir"] else key_of(r["id"]),
                         "type": "item", "cells": [text]})
        table = {"key": "models", "type": "list", "title": "Models",
                 "selected": rows[at]["key"] if at is not None else None, "children": rows}
        if sel and not s["server"]:
            # v makes the page load again when the file changes; a test's
            # screens stay the same without it.
            q = {"path": short_path(sel["path"])}
            if sel["source"]:
                q["source"] = sel["source"]
            if not s["sample"]:
                q["v"] = "%d" % sel["mtime"]
            if own["pane"] is not None and not s["sample"]:
                q["pane"] = own["pane"]
            q = urllib.parse.urlencode(q)
            view = {"key": "view", "type": "web", "src": "%s/?%s" % (ORIGIN, q)}
            children.append({"key": "body", "type": "split", "direction": "column", "sizes": [30, 70],
                             "children": [table, view]})
        else:
            children.append(table)
    status = "↑↓ Choose · ←→ Folders · r Rescan" if models else "r Rescan"
    return {"title": "3D Model Viewer", "status": status, "focus": "models" if models else None,
            "root": {"key": "main", "type": "column", "children": children}}


NODE_FIELDS = ("key", "title", "children", "bind")


def kind(node):
    return {k: v for k, v in node.items() if k not in NODE_FIELDS}


def diff(old, new, path, ops):
    """Patch ops from `old` to `new`, two nodes with the same key."""
    if kind(old) != kind(new) or old.get("title") != new.get("title"):
        ops.append({"op": "props", "path": path, "title": new.get("title"), "kind": kind(new)})
    before = {c["key"]: c for c in old.get("children") or []}
    after = new.get("children") or []
    keys = [c["key"] for c in after]
    if keys != [c["key"] for c in old.get("children") or []]:
        ops.append({"op": "children", "path": path, "keys": keys,
                    "added": [c for c in after if c["key"] not in before]})
    for c in after:
        if c["key"] in before:
            diff(before[c["key"]], c, path + [c["key"]], ops)


shown = [None]  # the tree the host holds


def publish(whole=False):
    new = tree()
    with out_lock:
        old = shown[0]
        shown[0] = new
    if whole or old is None:
        send({"type": "view", "tree": new})
        return
    ops = []
    if (old["title"], old["status"], old.get("focus")) != (new["title"], new["status"], new.get("focus")):
        ops.append({"op": "frame", "title": new["title"], "status": new["status"], "focus": new.get("focus")})
    if old["root"]["key"] != new["root"]["key"]:
        ops.append({"op": "root", "node": new["root"]})
    else:
        diff(old["root"], new["root"], [new["root"]["key"]], ops)
    if ops:
        send({"type": "patch", "ops": ops})


# ---- The page and the model files, on the loopback address --------------------------

HOME = os.path.realpath(os.path.expanduser("~"))


def short_path(path):
    """A model's path for the page: inside this app's folder (the samples)
    `@app/...`, inside your home `~/...`. The same on every machine."""
    real = os.path.realpath(path)
    for base, mark in ((os.path.realpath(HERE), "@app"), (HOME, "~")):
        if real.startswith(base + os.sep):
            return mark + real[len(base):]
    return real


def full_path(short):
    for mark, base in (("@app/", os.path.realpath(HERE)), ("~/", HOME)):
        if short.startswith(mark):
            return os.path.join(base, short[len(mark):])
    return short


TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # stdout is the protocol; stay quiet

    def reply(self, code, body, ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # Only pages asked for by this address: no DNS rebinding.
        if self.headers.get("Host") != "127.0.0.1:%d" % PORT:
            return self.reply(403, b"wrong host")
        url = urllib.parse.urlparse(self.path)
        if url.path == "/health":
            return self.reply(200, json.dumps({"app": APP_ID}).encode(), "application/json")
        if url.path == "/scheme":
            # The theme, and the pane's width in characters: the page's width
            # over it gives the terminal's text size (Cmd-= and Cmd--).
            try:
                pane = int(urllib.parse.parse_qs(url.query).get("pane", [""])[0])
            except ValueError:
                pane = None
            answer = dict(current_scheme() or {}, columns=own["widths"].get(pane),
                          columns_at=int(own["at"] * 1000))
            return self.reply(200, json.dumps(answer).encode(), "application/json")
        if url.path == "/model":
            return self.model(urllib.parse.parse_qs(url.query).get("path", [""])[0])
        rel = "index.html" if url.path in ("", "/") else url.path.lstrip("/")
        full = os.path.realpath(os.path.join(WEB, rel))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self.reply(404, b"not found")
        with open(full, "rb") as f:
            self.reply(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

    def model(self, path):
        # Model files in your home folder (or this app's samples), and nothing else.
        full = os.path.realpath(full_path(path))
        ok = full.lower().endswith(EXTENSIONS) and (full.startswith(HOME + os.sep) or full.startswith(HERE + os.sep))
        if not ok or not os.path.isfile(full):
            return self.reply(404, b"not a model")
        with open(full, "rb") as f:
            self.reply(200, f.read(), "application/octet-stream")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def ours_on_port():
    try:
        with urllib.request.urlopen(ORIGIN + "/health", timeout=1) as r:
            return json.loads(r.read()).get("app") == APP_ID
    except (OSError, ValueError):
        return False


def serve():
    """Serve the page. Another copy of this app may serve it already: its
    pages and files are the same, so that is as good."""
    while True:
        try:
            srv = Server(("127.0.0.1", PORT), Page)
        except OSError:
            problem = None if ours_on_port() else \
                "Port %d is used by another program. Close it to see models in 3D." % PORT
            with state_lock:
                changed = state["server"] != problem
                state["server"] = problem
            if changed:
                publish()
            time.sleep(3)
            continue
        with state_lock:
            changed = state["server"] is not None
            state["server"] = None
        if changed:
            publish()
        srv.serve_forever()


# ---- Main -----------------------------------------------------------------------------

def follower(wake):
    while True:
        if refresh():
            publish()
        wake.wait(FOLLOW_S)
        wake.clear()


def reader(inbox):
    """Answers to calls go to whoever waits for them; everything else to main.
    Reading on a thread of its own lets main wait for an answer."""
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if m.get("type") == "result":
            w = calls.get(m.get("id"))
            if w:
                w[1] = m
                w[0].set()
        else:
            inbox.put(m)
    inbox.put({"type": "quit"})


def main():
    import queue
    hello = json.loads(sys.stdin.readline() or "{}")
    if hello.get("type") != "hello":
        sys.exit("expected hello first")
    send({"type": "hello", "protocol": 1, "name": "3d-model-viewer"})
    inbox = queue.Queue()
    threading.Thread(target=reader, args=(inbox,), daemon=True).start()
    wake = threading.Event()
    refresh()  # quick; the first view then has the models (and a test its data)
    publish(whole=True)
    threading.Thread(target=serve, daemon=True).start()
    threading.Thread(target=follower, args=(wake,), daemon=True).start()
    while True:
        m = inbox.get()
        t = m.get("type")
        if t == "quit":
            break
        elif t == "resync":
            publish(whole=True)
        elif t == "event":
            e = m.get("event") or {}
            k, changed = e.get("key"), False
            if e.get("kind") == "key" and k in ("Up", "Down", "Home", "End", "PageUp", "PageDown",
                                                 "Left", "Right", "Enter", " ", "Space"):
                changed = act(key=k)
            elif e.get("kind") == "select" and e.get("node", "models") == "models":
                changed = act(index=e.get("index", 0))
            elif e.get("kind") == "key" and k == "r":
                changed = refresh()
            if changed:
                publish()


if __name__ == "__main__":
    main()
