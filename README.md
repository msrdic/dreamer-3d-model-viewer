# dreamer-3d-model-viewer

Apps for the [Dreamer](https://github.com/probablyrobot/dreamer) terminal.
Each folder with an `app.toml` is one app.

| Folder | App | What it is |
| --- | --- | --- |
| `3d-model-viewer/` | `msrdic.3d-model-viewer` | The 3D models of the project you work in, beside you, with the one you choose in 3D |

## 3D Model Viewer

<img src="docs/3d-model-viewer.png" width="300" align="right" alt="The 3D Model Viewer side pane: a list of a project's STL files, and the chosen one, a board stand, in 3D with its size in mm, its triangle count and its OpenSCAD source">

A side pane for projects where an agent makes 3D models. It follows the pane
you work in (the active pane of the session's active window), finds the
`.stl`, `.3mf` and `.obj` files of that pane's project, and shows the one you
choose in 3D: drag to turn, scroll to zoom, right-drag to move, **F** to fit,
**W** for wireframe. A model that is written again (Claude exporting a new
version, say) is chosen and drawn again, keeping your view of it. A model with
an OpenSCAD source beside it (`stand.scad` for `stand.stl`) says so.

- **The project** is the git repository of the pane's folder, and git's
  ignore rules apply. Outside git, the folder itself, nearest files first,
  at most 5 folders deep.
- **Keys** in the list: Up and Down choose, `r` looks again at once (it also
  looks every 2 seconds).
- **In a terminal** (`tmux attach`, SSH) the list works; the 3D view needs the
  Dreamer window.
- **Dark or light** as Dreamer's window, which is drawn from the terminal
  theme (`dream themes`), not from the system: a dark theme on a light Mac
  gives a dark view. It follows a change of theme within a few seconds.

### Install

With Dreamer 0.20 or later:

```sh
dream app install https://github.com/msrdic/dreamer-3d-model-viewer --app 3d-model-viewer
```

From a checkout: `dream app install 3d-model-viewer`.

### Open it when you want it

`show_if_models.py --open`, installed with the app, opens the viewer beside
the pane you are in, as wide as a side pane. As a command of your own, in
`~/.zshrc`:

```zsh
alias models='python3 ~/.config/dreamer/apps/msrdic.3d-model-viewer/show_if_models.py --open'
```

Close it with Ctrl-C in its list, or "Kill pane" in the palette.
`dream app list` shows the apps installed.

### Only where there are models

`show_if_models.py`, installed with the app, opens the viewer beside a pane
when the pane's project has models and its window shows no viewer yet. Run it
from hooks that run as you, and the viewer turns up by itself, nowhere else:

- **Claude Code**: at the start of a session and the end of each turn, so it
  appears when Claude exports a model. In each profile's `settings.json`
  (`~/.claude`, or the `CLAUDE_CONFIG_DIR` of each profile), under `hooks`:

  ```json
  "SessionStart": [{ "hooks": [{ "type": "command", "timeout": 5,
    "command": "(python3 \"$HOME/.config/dreamer/apps/msrdic.3d-model-viewer/show_if_models.py\" >/dev/null 2>&1 &)" }] }],
  "Stop": [{ "hooks": [{ "type": "command", "timeout": 5,
    "command": "(python3 \"$HOME/.config/dreamer/apps/msrdic.3d-model-viewer/show_if_models.py\" >/dev/null 2>&1 &)" }] }]
  ```

  (Add the two entries to lists already there, rather than replacing them.)

- **zsh**: when you `cd` into a project. In `~/.zshrc`:

  ```zsh
  # 3D Model Viewer: beside this pane when the project has models.
  _dreamer_models() {
    [[ -n $TMUX_PANE ]] && (python3 ~/.config/dreamer/apps/msrdic.3d-model-viewer/show_if_models.py >/dev/null 2>&1 &)
  }
  autoload -Uz add-zsh-hook && add-zsh-hook chpwd _dreamer_models
  ```

Both run it in the background: they never wait for it. Outside Dreamer
(`$TMUX_PANE` unset) it does nothing. Closing the viewer is remembered for
that window and project: it comes back only when a newer model appears.
`python3 show_if_models.py --verbose` says what it decided and why.

### Always

To keep it at the side of every window instead, pin it in `dreamer.yaml`:

```yaml
pinned:
  - app: msrdic.3d-model-viewer
    side: right
    size: 50          # columns
    existing: true    # also the windows already open
```

Or open it beside a pane: `dream app launch msrdic.3d-model-viewer --beside %3`.

### What it may do

`dream app check 3d-model-viewer` prints the grant: `tmux.topology` and
`terminal.list` on every pane, to know which pane you work in and its folder.
It runs `python3 model_viewer.py` (the standard library only) and `git`.

The 3D view is a page, `web/index.html`, that `model_viewer.py` serves on
`http://127.0.0.1:47630`, together with the model files: a page inside an app
cannot read your files itself. The server answers only requests addressed to
`127.0.0.1:47630`, and only for `.stl`, `.3mf` and `.obj` files in your home
folder (or the app's own samples). Several copies of the app share one
server: its pages are the same.

## Work on it

```sh
dream app check 3d-model-viewer # validate it, and read the design advice
dream app test 3d-model-viewer  # replay fixtures/events.jsonl against fixtures/expect
dream app preview 3d-model-viewer --text --size 50x30
dream app install 3d-model-viewer # raise `version` in app.toml first
```

The tests use `fixtures/sample/`, a small project inside the package (a cube
with its `.scad` source, and a bracket), named by `fixtures/calls.json`. After
a deliberate change to what the list shows, `dream app test 3d-model-viewer --update`
records the screens again: read what it wrote before you commit it.

Raise `version` in `app.toml` with every change you commit: a version names
one exact set of files, and `dream app update` refuses a changed app whose
version did not move.

## Third-party code

`3d-model-viewer/web/vendor/three/` is [three.js](https://threejs.org) 0.187.0
(`three.module.js`, `three.core.js`, and the STL, OBJ and 3MF loaders, the
orbit controls, fflate and BufferGeometryUtils from its addons), unchanged,
from the npm package checked against its published sha512. It keeps its MIT
license: [LICENSE](3d-model-viewer/web/vendor/three/LICENSE).
