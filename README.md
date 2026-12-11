# dreamer-models

Apps for the [Dreamer](https://github.com/probablyrobot/dreamer) terminal.
Each folder with an `app.toml` is one app.

| Folder | App | What it is |
| --- | --- | --- |
| `models/` | `msrdic.models` | The 3D models of the project you work in, beside you, with the one you choose in 3D |

## Models

<img src="docs/models-sidebar.png" width="300" align="right" alt="The Models side pane: a list of a project's STL files, and the chosen one, a board stand, in 3D with its size in mm, its triangle count and its OpenSCAD source">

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

### Install

With Dreamer 0.20 or later:

```sh
dream app install https://github.com/msrdic/dreamer-models --app models
```

From a checkout: `dream app install models`.

To keep it at the side of every window, pin it in `dreamer.yaml`:

```yaml
pinned:
  - app: msrdic.models
    side: right
    size: 50          # columns
    existing: true    # also the windows already open
```

Or open it beside a pane: `dream app launch msrdic.models --beside %3`.

### What it may do

`dream app check models` prints the grant: `tmux.topology` and
`terminal.list` on every pane, to know which pane you work in and its folder.
It runs `python3 models.py` (the standard library only) and `git`.

The 3D view is a page, `web/index.html`, that `models.py` serves on
`http://127.0.0.1:47630`, together with the model files: a page inside an app
cannot read your files itself. The server answers only requests addressed to
`127.0.0.1:47630`, and only for `.stl`, `.3mf` and `.obj` files in your home
folder (or the app's own samples). Several copies of the app share one
server: its pages are the same.

## Work on it

```sh
dream app check models          # validate it, and read the design advice
dream app test models           # replay fixtures/events.jsonl against fixtures/expect
dream app preview models --text --size 50x30
dream app install models        # raise `version` in app.toml first
```

The tests use `fixtures/sample/`, a small project inside the package (a cube
with its `.scad` source, and a bracket), named by `fixtures/calls.json`. After
a deliberate change to what the list shows, `dream app test models --update`
records the screens again: read what it wrote before you commit it.

Raise `version` in `app.toml` with every change you commit: a version names
one exact set of files, and `dream app update` refuses a changed app whose
version did not move.

## Third-party code

`models/web/vendor/three/` is [three.js](https://threejs.org) 0.187.0
(`three.module.js`, `three.core.js`, and the STL, OBJ and 3MF loaders, the
orbit controls, fflate and BufferGeometryUtils from its addons), unchanged,
from the npm package checked against its published sha512. It keeps its MIT
license: [LICENSE](models/web/vendor/three/LICENSE).
