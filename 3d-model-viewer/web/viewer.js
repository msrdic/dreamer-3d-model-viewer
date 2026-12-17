// One model in 3D: the page's address names it (?path=&v=&source=).
// Drag to turn, scroll to zoom, right-drag to move. The camera is kept for
// each model across reloads, so a model exported again stays as you left it.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { ThreeMFLoader } from "three/addons/loaders/3MFLoader.js";

const params = new URLSearchParams(location.search);
const path = params.get("path") || "";
const source = params.get("source") || "";
const $ = (id) => document.getElementById(id);
const dark = matchMedia("(prefers-color-scheme: dark)");

function say(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

const stage = $("stage");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(devicePixelRatio);
stage.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 100000);
camera.up.set(0, 0, 1); // CAD files are Z-up
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 2.2));
const key = new THREE.DirectionalLight(0xffffff, 1.6);
scene.add(key);

const material = new THREE.MeshStandardMaterial({ color: 0x7aa2f7, roughness: 0.55, metalness: 0.05 });
let model = null;
let grid = null;
let size = new THREE.Vector3();

// Dark or light as Dreamer's window (model_viewer.py reads its theme), else
// as the system; the colours themselves from the theme, once it is read.
const isDark = () => {
  const s = document.documentElement.dataset.scheme;
  return s ? s === "dark" : dark.matches;
};

function colors() {
  const bg = getComputedStyle(document.body).getPropertyValue("--bg").trim();
  scene.background = new THREE.Color(bg);
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
  material.color.set(accent || (isDark() ? 0x7aa2f7 : 0x3b6fd8));
  if (grid) grid.material.opacity = isDark() ? 0.25 : 0.35;
}
dark.addEventListener("change", colors);

let painted = "";

// The terminal's text size, followed: Dreamer's font (Hasklig, JetBrains Mono)
// is 0.6 of its size wide, and this pane is `columns` characters wide, so the
// page's width says the size Cmd-= and Cmd-- have set. The name, facts and
// buttons are scaled to it; the model is not. Only a width and a column count
// measured together say the size: right after a resize the columns heard
// before are stale, so a resize asks again, and nothing changes until then.
let resizedAt = 0;
function fitText(columns, width, at) {
  if (!columns || !width || width !== innerWidth) return;
  if (!(at > resizedAt)) {  // read before the resize: ask again soon
    setTimeout(followScheme, 700);
    return;
  }
  // The page is drawn inside the app's frame: one column of it on each side.
  const zoom = Math.min(4, Math.max(0.5, width / Math.max(1, columns - 2) / 0.6 / 12)).toFixed(3);
  for (const id of ["info", "message", "tools"]) $(id).style.zoom = zoom;
}
let resized = null;
addEventListener("resize", () => {
  resizedAt = Date.now();
  clearTimeout(resized);
  resized = setTimeout(followScheme, 700);
});

/** The page's colours from Dreamer's theme (dreamer_theme.py's palette). */
function paint(t) {
  const root = document.documentElement.style;
  if (!t || !t.bg) {
    for (const v of ["--bg", "--fg", "--muted", "--panel", "--border", "--accent"]) root.removeProperty(v);
    return;
  }
  const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)).join(", ");
  root.setProperty("--bg", t.bg);
  root.setProperty("--fg", t.fg);
  root.setProperty("--muted", t.dim);
  root.setProperty("--panel", `rgba(${rgb(t.surface)}, 0.82)`);
  root.setProperty("--border", t.line);
  root.setProperty("--accent", t.accent);
}

async function followScheme() {
  try {
    const width = innerWidth;
    const r = await fetch("/scheme?pane=" + encodeURIComponent(params.get("pane") || ""), { cache: "no-store" });
    const s = r.ok ? await r.json() : null;
    const want = s && (s.scheme === "dark" || s.scheme === "light") ? s.scheme : "";
    if (s) fitText(s.columns, width, s.columns_at);
    const key = JSON.stringify(s && { ...s, columns: 0, columns_at: 0 });
    if (key !== painted) {
      painted = key;
      if (want) document.documentElement.dataset.scheme = want;
      else delete document.documentElement.dataset.scheme;
      paint(s);
      colors();
    }
  } catch {
    // The program is gone or restarting: keep what is shown.
  }
}
setInterval(followScheme, 5000);

function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  renderer.setSize(w, h, false);
  renderer.domElement.style.width = w + "px";
  renderer.domElement.style.height = h + "px";
  camera.aspect = w / Math.max(h, 1);
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);

// Room around the model, for the name box above it and the buttons below.
const MARGIN = 1.25;

function fit() {
  // The model's bounding sphere, whole in the narrower of the two angles: a
  // side pane is taller than wide, so there it is the horizontal one.
  const radius = Math.max(size.length() / 2, 1) * MARGIN;
  const vHalf = THREE.MathUtils.degToRad(camera.fov / 2);
  const hHalf = Math.atan(Math.tan(vHalf) * camera.aspect);
  const dist = radius / Math.sin(Math.min(vHalf, hHalf));
  camera.near = dist / 100;
  camera.far = dist * 100;
  camera.updateProjectionMatrix();
  controls.target.set(0, 0, size.z / 2);
  camera.position.set(dist * 0.6, -dist * 0.8, size.z / 2 + dist * 0.5);
  controls.update();
}

// The camera, kept per model in this app's own browser profile.
const viewKey = "view:" + path;
function saveView() {
  sessionStorage.setItem(viewKey, JSON.stringify({ p: camera.position.toArray(), t: controls.target.toArray() }));
}
function restoreView() {
  try {
    const v = JSON.parse(sessionStorage.getItem(viewKey));
    if (!v) return false;
    camera.position.fromArray(v.p);
    controls.target.fromArray(v.t);
    controls.update();
    return true;
  } catch {
    return false;
  }
}
controls.addEventListener("end", saveView);

function loaderFor(file) {
  const ext = file.toLowerCase().split(".").pop();
  if (ext === "stl") return (buf) => new THREE.Mesh(new STLLoader().parse(buf), material);
  if (ext === "obj") return (buf) => new OBJLoader().parse(new TextDecoder().decode(buf));
  if (ext === "3mf") return (buf) => new ThreeMFLoader().parse(buf);
  return null;
}

function place(object) {
  // One material for everything; sit the model on the floor, centred.
  let triangles = 0;
  object.traverse((o) => {
    if (o.isMesh) {
      o.material = material;
      const g = o.geometry;
      triangles += (g.index ? g.index.count : g.attributes.position.count) / 3;
    }
  });
  const box = new THREE.Box3().setFromObject(object);
  box.getSize(size);
  const centre = box.getCenter(new THREE.Vector3());
  object.position.sub(new THREE.Vector3(centre.x, centre.y, box.min.z));
  scene.add(object);
  const span = Math.max(size.x, size.y, 10) * 1.5;
  grid = new THREE.GridHelper(span, 10);
  grid.rotation.x = Math.PI / 2;
  grid.material.transparent = true;
  scene.add(grid);
  key.position.set(size.x * 2, -size.y * 2, size.z * 3 + 10);
  return triangles;
}

const mm = (n) => (n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2));

async function load() {
  await followScheme();
  colors();
  resize();
  if (!path) {
    say("Choose a model in the list.");
    return;
  }
  const name = path.split("/").pop();
  $("name").textContent = name;
  $("facts").textContent = "Reading " + name + "…";
  const parse = loaderFor(path);
  if (!parse) {
    say(name + " is not a model this viewer reads (.stl, .3mf, .obj).");
    return;
  }
  try {
    const r = await fetch("/model?path=" + encodeURIComponent(path), { cache: "no-store" });
    if (!r.ok) throw new Error(r.status === 404 ? "The file is gone. Rescan with r." : "Reading it failed (" + r.status + ").");
    model = parse(await r.arrayBuffer());
  } catch (e) {
    $("facts").textContent = "";
    say("Cannot show " + name + ". " + (e.message || e));
    return;
  }
  const triangles = place(model);
  const facts = [mm(size.x) + " × " + mm(size.y) + " × " + mm(size.z) + " mm", Math.round(triangles).toLocaleString() + " triangles"];
  if (source) facts.push("from " + source.split("/").pop());
  $("facts").textContent = facts.join(" · ");
  say("");
  colors();
  if (!restoreView()) fit();
}

$("fit").addEventListener("click", () => { fit(); saveView(); });
function toggleWire() {
  material.wireframe = !material.wireframe;
  $("wire").setAttribute("aria-pressed", String(material.wireframe));
}
$("wire").addEventListener("click", toggleWire);
addEventListener("keydown", (e) => {
  if (e.key === "f" || e.key === "F") { fit(); saveView(); }
  if (e.key === "w" || e.key === "W") toggleWire();
});

renderer.setAnimationLoop(() => {
  controls.update();
  renderer.render(scene, camera);
});
load();
