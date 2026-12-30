// The 3D view: the browser draws the house and the robot itself from the poses the server streams, so the picture is as
// sharp as the screen and the server renders nothing for it.
//
// The simulation is z-up and three.js is y-up, so everything simulated lives in `world`, rotated -90 degrees about x.
// Quality steps, pacing and interpolation follow projects/vision-rl-pickplace/web/viewer3d.js at a2a03a3.
import * as THREE from "./vendor/three/three.module.min.js";
import { GLTFLoader } from "./vendor/three/GLTFLoader.js";
import { RoomEnvironment } from "./vendor/three/RoomEnvironment.js";
import { RoundedBoxGeometry } from "./vendor/three/RoundedBoxGeometry.js";

const BACKGROUND = 0x11151a;
const CUT_M = 1.0;                  // walls and wardrobes are drawn up to here, so people can look in
const FADED = 0.13;                 // opacity of a wall that stands between the camera and the robot
const DELAY_MS = 45;                // drawn this much behind the newest pose: always between two known ones
const BUFFER = 16;
const TOUCH = Boolean(window.matchMedia?.("(pointer: coarse)").matches);
const MAX_RATIO = 2;
const PIXEL_BUDGET = 3840 * 2160;
const SHADOW_MAP = TOUCH ? 2048 : 4096;
const AIM_M = 0.045;                // half the opening of the fingers: the marker under the hand is as wide
const SLOW_FRAME_MS = 20;           // a frame slower than this: wait as long again before the next, input comes first

// Quality steps, best first. A device that cannot keep up steps down at once (two slow frames in a row), because
// held-key messages wait behind slow frames and the robot stops 300 ms after the last one (ABCD failure F25).
const PRESETS = [
  { ratio: 2, shadows: true }, { ratio: 1.5, shadows: true }, { ratio: 1, shadows: true }, { ratio: 1, shadows: false },
  { ratio: 0.75, shadows: false }, { ratio: 0.5, shadows: false }, { ratio: 0.35, shadows: false },
];
const FRAME_BUDGET_MS = 60;
const SMOOTH_IN_A_ROW = 3;
const SETTLE_MAX_MS = 5000;         // never lock anyone out of the controls for longer than this

export const toThree = (x, y, z) => new THREE.Vector3(x, z, -y);
const rgb = (c) => new THREE.Color().setRGB(c[0], c[1], c[2], THREE.SRGBColorSpace);
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function canvasTexture(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

// Floors: wooden planks in the living rooms, tiles where there is water. Drawn once, repeated at real size.
const FLOORS = {
  wood: { size: [1.44, 0.72], base: "#a58a6c", draw(g, w, h) {
    const rows = 4, tone = ["#a78c6e", "#9f8466", "#ad9274", "#a28769"];
    for (let r = 0; r < rows; r += 1) {
      const y = (r * h) / rows, shift = ((r * 0.37) % 1) * w;
      for (let k = -1; k < 2; k += 1) {
        g.fillStyle = tone[(r * 3 + k + 4) % 4];
        g.fillRect(shift + k * w, y, w, h / rows);
        g.fillStyle = "rgba(60,42,26,0.35)";
        g.fillRect(shift + k * w, y, 1.5, h / rows);
      }
      g.fillStyle = "rgba(60,42,26,0.30)";
      g.fillRect(0, y, w, 1.5);
    }
  } },
  tile: { size: [0.8, 0.8], base: "#b9bec2", draw(g, w, h) {
    g.fillStyle = "#b8bdc1";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#b1b7bb";
    g.fillRect(0, 0, w / 2, h / 2);
    g.fillRect(w / 2, h / 2, w / 2, h / 2);
    g.fillStyle = "rgba(90,98,106,0.45)";
    for (const k of [0, 0.5]) { g.fillRect(k * w, 0, 1.5, h); g.fillRect(0, k * h, w, 1.5); }
  } },
};
const FLOOR_OF = (room) => (/BATH|KITCHEN|UTILITY/.test(room) ? "tile" : "wood");
const ROOM_LABEL = { HALL: "Hall", KITCHEN: "Kitchen", BEDROOM_1: "Bedroom 1", BEDROOM_2: "Bedroom 2", PASSAGE: "", UTILITY: "Utility",
                     COMMON_BATH: "Bath", ATTACHED_BATH: "Bath" };

export class HouseView {
  /**
   * @param {HTMLElement} container  the box the canvas fills
   * @param {object} scene           the server's "scene" message
   * @param {object} hooks           onFirstFrame(), onShow(state), onFrame(camera), onSettled(), onFail(error)
   * @param {string} quality         "auto", "high" or "low"
   */
  constructor(container, scene, hooks = {}, quality = "auto") {
    this.container = container;
    this.info = scene;
    this.hooks = hooks;
    this.mode = quality;
    this.buffer = [];
    this.offset = null;                      // page time minus robot time, from the earliest arrivals
    this.shown = null;
    this.fading = [];                        // {mesh(es), box, opacity}
    this.focus = [4.4, 0.7];                 // where the robot is drawn now
    this.aiming = false;                     // mark where the fingers will come down (Arm mode)
    this.inset = null;                       // the element the robot's camera picture fills, or null
    this.above = null;                       // whose picture that is: the camera above this room, or the one on the wrist (null)
    this.disposed = false;
    const best = Math.min(TOUCH ? window.devicePixelRatio || 1 : Math.max(window.devicePixelRatio || 1, 2), MAX_RATIO);
    this.presets = PRESETS.filter((p, i) => p.ratio <= best || i === PRESETS.length - 1);
    this.preset = quality === "low" ? this.presets.length - 1 : 0;
    this.pace = { last: null, first: null, seen: 0, smooth: 0, slow: 0, settled: false, since: 0, frames: 0, changed: 0 };
    this.nextFrameAt = 0;
    this.tmp = { pa: new THREE.Vector3(), pb: new THREE.Vector3(), qa: new THREE.Quaternion(), qb: new THREE.Quaternion() };
  }

  async load(onProgress = () => {}) {
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer = renderer;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NeutralToneMapping;           // keeps red red and green green
    renderer.toneMappingExposure = 0.82;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.domElement.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      this.fail(new Error("the graphics context was lost; reload the page"));
    });
    this.three = new THREE.Scene();
    this.three.background = new THREE.Color(BACKGROUND);
    const pmrem = new THREE.PMREMGenerator(renderer);
    this.three.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.three.environmentIntensity = 0.55;
    pmrem.dispose();
    this.lights();
    this.world = new THREE.Group();
    this.world.rotation.x = -Math.PI / 2;                      // map coordinates from here on
    this.three.add(this.world);
    this.house();
    this.blocks = this.info.blocks.map((b) => {
      const s = this.info.block_size;
      const m = new THREE.Mesh(new RoundedBoxGeometry(s, s, s, 3, s * 0.07),
        new THREE.MeshPhysicalMaterial({ color: rgb(b.rgb), roughness: 0.4, clearcoat: 0.4, clearcoatRoughness: 0.3 }));
      m.castShadow = m.receiveShadow = true;
      m.visible = false;
      this.world.add(m);
      return m;
    });

    const gltf = await new GLTFLoader().loadAsync(`/static/${this.info.model}`, (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    });
    if (this.disposed) return;
    this.parts = this.info.parts.map((name) => {
      const part = gltf.scene.getObjectByName(name);
      if (!part) throw new Error(`the robot's model has no part ${name}`);
      part.traverse((o) => { if (o.isMesh) o.castShadow = o.receiveShadow = true; });
      part.visible = false;
      this.world.add(part);
      return part;
    });
    const w = this.info.wrist;
    this.wrist = new THREE.PerspectiveCamera(w.fov_deg, w.aspect, 0.02, 12);
    this.wrist.position.fromArray(w.pos);
    this.wrist.quaternion.fromArray(w.quat);
    this.parts[this.info.parts.indexOf(w.part)].add(this.wrist);   // both programs' cameras look along -z with y up

    this.ceiling = Object.fromEntries(this.info.ceiling.map((c) => {
      const eye = new THREE.PerspectiveCamera(c.fov_deg, c.aspect, 0.05, 12);
      eye.position.fromArray(c.at);                               // straight down, north up
      this.world.add(eye, this.dome(c.at));
      return [c.room, eye];
    }));
    this.goal = new THREE.Mesh(new THREE.RingGeometry(0.085, 0.1, 48), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9, depthWrite: false }));
    this.goal.visible = false;
    this.world.add(this.goal);

    this.grip = new THREE.Vector3().fromArray(w.grip);
    this.aim = this.marker();
    this.world.add(this.aim);

    this.camera = new THREE.PerspectiveCamera(45, 4 / 3, 0.05, 80);
    this.container.appendChild(renderer.domElement);
    this.resize();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(this.container);
    renderer.setAnimationLoop((now) => this.frame(now));
  }

  // ------------------------------------------------------------------------------------------------ what there is to see
  lights() {
    const t = this.three;
    t.add(new THREE.HemisphereLight(0xf1f4ff, 0x4a4238, 0.55));
    const sun = new THREE.DirectionalLight(0xfff0dd, 2.3);
    sun.castShadow = true;
    sun.shadow.mapSize.set(SHADOW_MAP, SHADOW_MAP);
    sun.shadow.bias = -0.0004;
    sun.shadow.normalBias = 0.015;
    sun.shadow.radius = 3;
    this.sun = sun;
    t.add(sun, sun.target);
    const fill = new THREE.DirectionalLight(0xcfdcff, 0.5);
    fill.position.set(-4, 5, 6);
    t.add(fill);
    this.shine(2.4);
  }

  /** Aim the shadow-casting light at a square this far around the robot: sharp near it, or the whole house from above. */
  shine(half) {
    const [x, y] = half > 4 ? [this.info.size[0] / 2, this.info.size[1] / 2] : this.focus;
    const sun = this.sun, at = toThree(x, y, 0);
    sun.target.position.copy(at);
    sun.position.copy(at).add(new THREE.Vector3(-2.4, 7, 3.2));
    const c = sun.shadow.camera;
    if (c.right !== half) {
      Object.assign(c, { left: -half, right: half, top: half, bottom: -half, near: 0.5, far: 18 });
      c.updateProjectionMatrix();
    }
  }

  house() {
    const s = this.info, group = this.world, half = 0.06;
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshStandardMaterial({ color: 0x171c22, roughness: 1 }));
    ground.position.set(s.size[0] / 2, s.size[1] / 2, -0.012);
    ground.receiveShadow = true;
    group.add(ground);
    const textures = Object.fromEntries(Object.entries(FLOORS).map(([k, f]) => [k, canvasTexture(512, 512 * f.size[1] / f.size[0], f.draw)]));
    for (const [name, [x0, y0, x1, y1]] of Object.entries(s.rooms)) {
      const kind = FLOOR_OF(name), size = FLOORS[kind].size, map = textures[kind].clone();
      map.wrapS = map.wrapT = THREE.RepeatWrapping;
      map.repeat.set((x1 - x0) / size[0], (y1 - y0) / size[1]);
      const floor = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0), new THREE.MeshStandardMaterial({ map, roughness: 0.82 }));
      floor.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0);
      floor.receiveShadow = true;
      group.add(floor);
      if (ROOM_LABEL[name]) {
        const width = Math.min(1.5, (x1 - x0) * 0.6);
        group.add(this.floorLabel(ROOM_LABEL[name], ...this.freeSpot([x0, y0, x1, y1], width), width));
      }
    }
    if (s.floor_pick) {
      const [x0, y0, x1, y1] = s.floor_pick;
      const rug = new THREE.Mesh(new RoundedBoxGeometry(x1 - x0, y1 - y0, 0.004, 2, 0.002),
                                 new THREE.MeshStandardMaterial({ color: 0x6d7480, roughness: 0.95 }));
      rug.position.set((x0 + x1) / 2, (y0 + y1) / 2, -0.0012);     // blocks lie on the floor itself: the rug is almost flush
      rug.receiveShadow = true;
      group.add(rug);
    }
    for (const m of s.markers) this.floorMarker(m);
    const wallTop = new THREE.Color(0x4a525c), wallSide = new THREE.Color(0xe9e6df);
    for (const box of s.walls) {
      const side = new THREE.MeshStandardMaterial({ color: wallSide, roughness: 0.9 });
      const top = new THREE.MeshStandardMaterial({ color: wallTop, roughness: 0.8 });
      const [x0, y0, x1, y1] = box, h = Math.min(CUT_M, s.wall_height);
      const m = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, y1 - y0, h), [side, side, side, side, top, side]);
      m.position.set((x0 + x1) / 2, (y0 + y1) / 2, h / 2);
      m.castShadow = m.receiveShadow = true;
      group.add(m);
      this.fading.push({ materials: [side, top], box, h, opacity: 1 });
    }
    for (const f of s.furniture) group.add(this.furniture(f, half));
    const slotAt = s.slot_height;
    s.slots.forEach(([x, y], i) => {
      const mark = new THREE.Mesh(new THREE.PlaneGeometry(0.105, 0.105), new THREE.MeshBasicMaterial({ transparent: true,
        depthWrite: false, map: canvasTexture(256, 256, (g, w) => {
          g.strokeStyle = "rgba(24,30,38,0.8)";
          g.lineWidth = 9;
          g.beginPath();
          g.roundRect(10, 10, w - 20, w - 20, 40);
          g.stroke();
          g.fillStyle = "rgba(24,30,38,0.85)";
          g.font = "600 120px system-ui, sans-serif";
          g.textAlign = "center";
          g.textBaseline = "middle";
          g.fillText(String(i + 1), w / 2, w / 2 + 8);
        }) }));
      mark.position.set(x, y, slotAt + 0.0012);
      mark.rotation.z = Math.PI / 2;                              // read from the west, where the robot stands
      group.add(mark);
    });
  }

  /** Where on a room's floor a label this wide keeps clear of furniture best, nearest the middle. */
  freeSpot([x0, y0, x1, y1], width) {
    let best = null;
    for (let x = x0 + width / 2; x <= x1 - width / 2 + 1e-6; x += 0.1) {
      for (let y = y0 + 0.3; y <= y1 - 0.3; y += 0.1) {
        const room = Math.min(0.5, ...this.info.furniture.map(({ box: b }) => Math.hypot(
          Math.max(b[0] - x - width / 2, x - width / 2 - b[2], 0), Math.max(b[1] - y - width / 8, y - width / 8 - b[3], 0))));
        const score = room - 0.1 * Math.hypot(x - (x0 + x1) / 2, y - (y0 + y1) / 2);
        if (!best || score > best.score) best = { score, x, y };
      }
    }
    return [best.x, best.y];
  }

  /** A marker the robot finds its place by, exactly as its own camera sees it. */
  floorMarker({ at: [x, y, heading], rows }) {
    const map = canvasTexture(256, 256, (g, w) => {
      const c = w / rows.length;
      rows.forEach((row, i) => row.forEach((on, j) => {
        g.fillStyle = on ? "#efece4" : "#1b1d20";
        g.fillRect(Math.floor(j * c), Math.floor(i * c), Math.ceil(c), Math.ceil(c));
      }));
    });
    const size = this.info.marker_size;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshStandardMaterial({ map, roughness: 0.9 }));
    m.position.set(x, y, 0.0025);
    m.rotation.z = heading;
    m.receiveShadow = true;
    this.world.add(m);
  }

  floorLabel(text, x, y, width) {
    const map = canvasTexture(1024, 256, (g, w, h) => {
      g.fillStyle = "rgba(40,30,20,0.75)";
      g.font = "650 132px system-ui, sans-serif";
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(text, w / 2, h / 2);
    });
    const m = new THREE.Mesh(new THREE.PlaneGeometry(width, width / 4),
      new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false, opacity: 0.55 }));
    m.position.set(x, y, 0.002);
    return m;
  }

  /** The box the robot keeps away from, dressed as what it is. Details never stand where a block can lie. */
  furniture(f) {
    const [x0, y0, x1, y1] = f.box, w = x1 - x0, d = y1 - y0, tall = f.h > CUT_M, h = tall ? CUT_M + 0.12 : f.h;
    const g = new THREE.Group(), base = rgb(f.colour);
    g.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0);
    const materials = [];
    const box = (sx, sy, sz, x, y, z, colour, { rough = 0.75, round = 0.008 } = {}) => {
      const material = new THREE.MeshStandardMaterial({ color: colour, roughness: rough });
      const r = Math.min(round, sx / 2.1, sy / 2.1, sz / 2.1);
      const m = new THREE.Mesh(new RoundedBoxGeometry(sx, sy, sz, 3, r), material);
      m.position.set(x, y, z);
      m.castShadow = m.receiveShadow = true;
      materials.push(material);
      g.add(m);
      return m;
    };
    const shade = (k) => base.clone().multiplyScalar(k), pale = (k) => base.clone().lerp(new THREE.Color(0xffffff), k);
    if (f.name.startsWith("bed_")) {
      box(w, d, 0.2, 0, 0, 0.1, shade(0.55), { round: 0.02 });
      box(w - 0.02, d - 0.02, h - 0.16, 0, 0, 0.16 + (h - 0.16) / 2, new THREE.Color(0xe8e4dc), { rough: 0.95, round: 0.05 });
      box(w - 0.005, d * 0.62, h - 0.2, 0, -d * 0.19 + 0.0025, 0.2 + (h - 0.2) / 2 + 0.0002, new THREE.Color(0x8e9aa8), { rough: 1, round: 0.05 });
      const n = w > 1.5 ? 2 : 1;                                   // pillows at the far end, out of the robot's reach
      for (let i = 0; i < n; i += 1) {
        box(Math.min(0.62, w / n - 0.14), 0.36, 0.1, (i - (n - 1) / 2) * (w / n), d / 2 - 0.27, h + 0.045, new THREE.Color(0xf4f1ea),
          { rough: 1, round: 0.045 });
      }
    } else if (f.name === "sofa") {
      box(w, d, h * 0.55, 0, 0, h * 0.275, shade(0.75), { rough: 1, round: 0.04 });
      for (const k of [-1, 1]) box(w * 0.78, d / 2 - 0.13, h * 0.47, w * 0.1, k * (d / 4 - 0.05), h * 0.765, shade(0.92), { rough: 1, round: 0.05 });
      box(w * 0.24, d, 0.34, -w * 0.38, 0, h + 0.12, shade(0.8), { rough: 1, round: 0.06 });
      for (const k of [-1, 1]) box(w, 0.13, h + 0.12, 0, k * (d / 2 - 0.065), (h + 0.12) / 2, shade(0.8), { rough: 1, round: 0.05 });
    } else {
      const slab = tall ? 0 : 0.035, inset = tall ? 0 : 0.012;
      box(w - 2 * inset, d - 2 * inset, h - slab, 0, 0, (h - slab) / 2, tall ? shade(0.9) : shade(0.78));
      if (slab) box(w, d, slab, 0, 0, h - slab / 2, f.name.startsWith("counter") ? new THREE.Color(0x737a82) : pale(0.16), { rough: 0.45 });
      if (tall) {
        const seam = box(0.006, 0.012, h - 0.12, 0, 0, h / 2, shade(0.45));     // the gap between two doors, facing the room
        const west = f.box[0] < 1;
        seam.rotation.z = Math.PI / 2;
        seam.position.set(west ? w / 2 : -w / 2, 0, h / 2);
      }
      if (f.name === "tv_unit") box(w * 0.72, 0.035, 0.58, 0, -d / 2 + 0.05, h + 0.32, new THREE.Color(0x14171b), { rough: 0.25, round: 0.012 });
    }
    if (tall) this.fading.push({ materials, box: f.box, h, opacity: 1 });
    return g;
  }

  /** A camera on the ceiling. Its body is above its lens, so it never sees itself. */
  dome([x, y, z]) {
    const g = new THREE.Group();
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.075, 0.035, 32).rotateX(Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0xf2f0ea, roughness: 0.5 }));
    const lens = new THREE.Mesh(new THREE.SphereGeometry(0.045, 24, 12), new THREE.MeshStandardMaterial({ color: 0x14171b, roughness: 0.2 }));
    body.position.z = 0.1;
    lens.position.z = 0.08;
    g.add(body, lens);
    g.position.set(x, y, z);
    return g;
  }

  /** Ring the block the robot is on its way to, where the camera above saw it; null: none. */
  ring(at) {
    if (!this.goal) return;                                       // the house is still loading
    this.goal.visible = Boolean(at);
    if (at) this.goal.position.set(at[0], at[1], at[2] - this.info.block_size + 0.004);
  }

  /** A ring under the hand with a tick at each finger, and a line up to the hand. */
  marker() {
    const g = new THREE.Group(), paint = () => new THREE.MeshBasicMaterial({ color: 0x101418, transparent: true, opacity: 0.75, depthWrite: false });
    const ring = new THREE.Mesh(new THREE.RingGeometry(AIM_M - 0.003, AIM_M, 48), paint());
    g.add(ring);
    for (const k of [-1, 1]) {
      const tick = new THREE.Mesh(new THREE.PlaneGeometry(0.016, 0.02), paint());
      tick.position.x = k * (AIM_M + 0.004);
      g.add(tick);
    }
    this.plumb = new THREE.Mesh(new THREE.CylinderGeometry(0.0012, 0.0012, 1, 6).rotateX(Math.PI / 2).translate(0, 0, 0.5), paint());
    this.plumb.material.opacity = 0.35;
    g.add(this.plumb);
    g.visible = false;
    return g;
  }

  aimAt() {
    const part = this.parts[this.info.parts.indexOf(this.info.wrist.part)];
    this.aim.visible = this.aiming && part.visible;
    if (!this.aim.visible) return;
    const at = this.tmp.pa.copy(this.grip).applyQuaternion(part.quaternion).add(part.position);
    const under = this.info.furniture.filter(({ box: b }) => at.x > b[0] && at.x < b[2] && at.y > b[1] && at.y < b[3]);
    const floor = Math.max(0, ...under.map((f) => f.h));
    const across = this.tmp.pb.set(1, 0, 0).applyQuaternion(part.quaternion);
    this.aim.position.set(at.x, at.y, floor + 0.002);
    this.aim.rotation.z = Math.atan2(across.y, across.x);
    this.plumb.scale.z = Math.max(0.001, at.z - floor);
  }

  // -------------------------------------------------------------------------------------------------------------- poses
  push(state) {
    const last = this.buffer[this.buffer.length - 1];
    if (last && state.t <= last.t) {
      if (state.t > last.t - 1000) return;
      this.restart();                                             // the robot's program started again
    }
    const seen = performance.now() - state.t;
    this.offset = this.offset == null ? seen : Math.min(seen, this.offset + 0.4);
    this.buffer.push(state);
    if (this.buffer.length > BUFFER) this.buffer.shift();
  }

  /** The world was reset: things jump, they do not fly to their new places. */
  restart() {
    this.buffer.length = 0;
    this.offset = null;
    this.shown = null;
  }

  frame(now) {
    this.keepPace(now);
    if (now < this.nextFrameAt) return;
    const began = performance.now(), buf = this.buffer;
    if (buf.length) {
      const t = began - this.offset - DELAY_MS;
      let i = buf.length - 1;
      while (i > 0 && buf[i - 1].t > t) i -= 1;
      const b = buf[i], a = i > 0 && b.t > t ? buf[i - 1] : b;
      this.place(a, b, a === b ? 0 : clamp((t - a.t) / (b.t - a.t), 0, 1));
      if (b !== this.shown) {
        const first = this.shown == null;
        this.shown = b;
        this.hooks.onShow?.(b);
        if (first) this.hooks.onFirstFrame?.();
      }
    }
    this.hooks.onFrame?.(this.camera);
    this.fade();
    this.draw();
    const cost = performance.now() - began;
    this.nextFrameAt = cost > SLOW_FRAME_MS ? began + 2 * cost : 0;
  }

  place(a, b, k) {
    const { pa, pb, qa, qb } = this.tmp;
    const put = (o, A, B) => {
      pa.fromArray(A);
      qa.fromArray(A, 3);
      if (A !== B) {
        pa.lerp(pb.fromArray(B), k);
        qa.slerp(qb.fromArray(B, 3), k);
      }
      o.position.copy(pa);
      o.quaternion.copy(qa);
      o.visible = true;
    };
    this.parts.forEach((o, i) => put(o, a.parts[i], b.parts[i]));
    this.blocks.forEach((o, i) => { put(o, a.blocks[i], b.blocks[i]); o.visible = b.blocks[i][0] > -1; });
    this.focus = [this.parts[0].position.x, this.parts[0].position.y];
    this.aimAt();
    this.hand = this.parts[this.info.parts.indexOf(this.info.wrist.part)].position;
  }

  /** Walls between the camera and the robot turn to glass. */
  fade() {
    const c = this.camera.position, eye = [c.x, -c.z, c.y];
    const to = [[this.focus[0], this.focus[1], 0.35], this.hand ? [this.hand.x, this.hand.y, this.hand.z] : null].filter(Boolean);
    for (const f of this.fading) {
      const goal = to.some((p) => crosses(eye, p, f.box, f.h)) ? FADED : 1;
      if (Math.abs(goal - f.opacity) < 0.01) continue;
      f.opacity += (goal - f.opacity) * 0.2;
      if (Math.abs(goal - f.opacity) < 0.02) f.opacity = goal;
      for (const m of f.materials) {
        const clear = f.opacity < 1;
        if (m.transparent !== clear) { m.transparent = clear; m.needsUpdate = true; }
        m.depthWrite = !clear;
        m.opacity = f.opacity;
      }
    }
  }

  draw() {
    const r = this.renderer;
    this.shine(this.camera.position.y > 6 ? 6.4 : 2.6);
    r.setScissorTest(false);
    r.setViewport(0, 0, this.size[0], this.size[1]);
    r.render(this.three, this.camera);
    if (!this.inset || !this.shown) return;
    const box = this.inset.getBoundingClientRect(), all = this.container.getBoundingClientRect();
    if (box.width < 8) return;
    const y = all.bottom - box.bottom, x = box.left - all.left;
    const eye = this.ceiling[this.above] ?? this.wrist, ring = this.goal.visible;
    r.shadowMap.autoUpdate = false;
    this.aim.visible = false;                                     // the wrist camera shows what is there
    this.goal.visible = ring && eye !== this.wrist;
    r.setScissorTest(true);
    r.setScissor(x, y, box.width, box.height);
    r.setViewport(x, y, box.width, box.height);
    r.render(this.three, eye);
    r.setScissorTest(false);
    r.shadowMap.autoUpdate = true;
    this.goal.visible = ring;
  }

  // ----------------------------------------------------------------------------------------------------- size and quality
  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    if (!w || !h) return;
    this.size = [w, h];
    this.renderer.setPixelRatio(Math.min(this.presets[this.preset].ratio, Math.sqrt(PIXEL_BUDGET / (w * h))));
    this.renderer.setSize(w, h, false);
    this.sun.castShadow = this.presets[this.preset].shadows;
    this.camera.aspect = w / h;
    this.camera.fov = w / h > 1 ? 45 : clamp(2 * Math.atan(Math.tan(Math.PI / 8) * Math.min(1.35, h / w)) * 180 / Math.PI, 45, 62);
    this.camera.updateProjectionMatrix();
  }

  /** Judged by the time between animation frames: that is how long the page could not send held keys. */
  keepPace(now) {
    const p = this.pace, gap = p.last == null ? 0 : now - p.last;
    p.last = now;
    if (document.hidden) return;
    p.first ??= now;
    p.since ||= now;
    p.seen += 1;
    p.frames += 1;
    const lowest = this.preset >= this.presets.length - 1;
    if (p.seen > 1) {                                             // the first frame at a size builds shaders everywhere
      const slow = gap > FRAME_BUDGET_MS;
      p.smooth = slow ? 0 : p.smooth + 1;
      p.slow = slow ? p.slow + 1 : 0;
      if (this.mode === "auto" && p.slow >= 2 && !lowest) {
        const cost = (q) => gap * (q.ratio / this.presets[this.preset].ratio) ** 2 * (q.shadows ? 1 : 0.8);
        let next = this.preset + 1;
        while (next < this.presets.length - 1 && cost(this.presets[next]) > FRAME_BUDGET_MS / 2) next += 1;
        return this.setPreset(next, now);
      }
    }
    if (!p.settled && (p.smooth >= SMOOTH_IN_A_ROW || (lowest && p.seen > SMOOTH_IN_A_ROW + 1) || now - p.first > SETTLE_MAX_MS)) {
      p.settled = true;
      this.hooks.onSettled?.();
    }
    if (now - p.since > 2000) {
      const fps = (1000 * p.frames) / (now - p.since);
      p.since = now;
      p.frames = 0;
      if (this.mode !== "auto") return;
      if (fps < 38 && !lowest) this.setPreset(this.preset + 1, now);
      else if (fps > 57 && this.preset > 0 && now - p.changed > 12000) this.setPreset(this.preset - 1, now);
    }
  }

  setPreset(n, now) {
    this.preset = n;
    Object.assign(this.pace, { changed: now, since: now, frames: 0, seen: 0, smooth: 0, slow: 0 });
    this.resize();
  }

  fail(error) {
    if (!this.disposed) this.hooks.onFail?.(error);
  }

  dispose() {
    this.disposed = true;
    this.observer?.disconnect();
    this.renderer?.setAnimationLoop(null);
    this.renderer?.domElement.remove();
    this.renderer?.dispose();
  }
}

/** Does the line from a to b pass through the box (floor to height h)? */
export function crosses(a, b, [x0, y0, x1, y1], h) {
  let t0 = 0, t1 = 1;
  for (const [k, lo, hi] of [[0, x0, x1], [1, y0, y1], [2, 0, h]]) {
    const d = b[k] - a[k];
    if (Math.abs(d) < 1e-9) {
      if (a[k] < lo || a[k] > hi) return false;
      continue;
    }
    const p = (lo - a[k]) / d, q = (hi - a[k]) / d;
    t0 = Math.max(t0, Math.min(p, q));
    t1 = Math.min(t1, Math.max(p, q));
  }
  return t0 < t1;
}
