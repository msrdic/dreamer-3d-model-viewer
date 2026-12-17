# dreamer-3d-model-viewer

An app for the [Dreamer](https://github.com/probablyrobot/dreamer) terminal:
the 3D models of the project you work in, beside you, with the one you choose
in 3D. The package is `3d-model-viewer/`; its id is `msrdic.3d-model-viewer`.

## 3D Model Viewer

<img src="docs/3d-model-viewer.png" width="300" align="right" alt="The 3D Model Viewer side pane: a list of a project's STL files, and the chosen one, a board stand, in 3D with its size in mm, its triangle count and its OpenSCAD source">

A side pane for projects where an agent makes 3D models. It follows the pane
you work in, in its own window (the window's active pane), finds the
`.stl`, `.3mf` and `.obj` files of that pane's project, and shows the one you
choose in 3D: drag to turn, scroll to zoom, right-drag to move, **F** to fit,
**W** for wireframe. A model that is written again (Claude exporting a new
version, say) is chosen and drawn again, keeping your view of it. A model with
an OpenSCAD source beside it (`stand.scad` for `stand.stl`) says so.

- **The project** is the git repository of the pane's folder, and git's
  ignore rules apply. Outside git, the folder itself, nearest files first,
  at most 5 folders deep. Never your home folder, nor one above it: there the
  viewer says it is not a project.
- **One viewer a window**: each viewer follows only the window it is in, so a
  viewer in another window keeps its own project while you work here.
- **While you use the viewer** (click it, turn a model) or a pinned app such
  as a sidebar, it keeps the pane it followed; it follows the next pane you
  click in its window.
- **The folder** of a pane is the one its program reports to Dreamer; when
  there is none (Claude Code reports none, and Dreamer forgets folders when
  it restarts), the viewer asks the system for the folder of the pane's process.
- **Folders**: the list is an outline of the project's folders, each with
  the number of models in it. Right or a click opens a folder, Left closes
  it (on a model, Left goes to its folder), Enter or Space opens or closes
  the one chosen. A folder that holds only one folder is shown with it in
  one row (`src/parts/`). The folders of the model shown are opened for you.
- **Keys** in the list: Up and Down choose, `r` looks again at once (it also
  looks every 2 seconds).
- **In a terminal** (`tmux attach`, SSH) the list works; the 3D view needs the
  Dreamer window.
- **In Dreamer's theme**, the one its window is drawn from (`dream themes`),
  not the system's: the background, text, panels and the model take the
  theme's colours, and a change of theme shows within a few seconds.
  `dreamer_theme.py` reads the swatch `dream themes` shows for the theme in
  force; the same file is in the Session Sidebar and Grunt, kept the same.
- **Its text follows the terminal's size**: Cmd-= and Cmd-- scale the
  name, facts and buttons with the terminal font (the pane is a number of
  characters wide, so the page's width says the size); the model is not
  scaled.

### Install

With Dreamer 0.20 or later:

```sh
dream app install https://github.com/msrdic/dreamer-3d-model-viewer --app 3d-model-viewer
```

From a checkout: `dream app install 3d-model-viewer`.

### Open it

Beside the pane you are in:

```sh
dream app launch msrdic.3d-model-viewer --beside $TMUX_PANE
```

It takes half the pane: drag the divider to make it a narrow side pane. Or in
a tab of its own: `dream app launch msrdic.3d-model-viewer`; alone in its window, it
starts from the pane you worked in last. `dream app list` lists the apps
installed. Close it with Ctrl-C in its list, or "Kill pane (ends its
program)…" in the palette.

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
with its `.scad` source, and a bracket in a folder), named by `fixtures/calls.json`. After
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
