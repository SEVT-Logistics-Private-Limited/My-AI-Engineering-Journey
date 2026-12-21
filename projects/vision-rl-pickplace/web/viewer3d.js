// The 3D view: the browser draws the robot, the cube and the goal itself, at the screen's own
// resolution, from the world poses the server streams (protocol v1, view "3d"). The server renders
// nothing for it, so the picture is as sharp as the display and costs ~25 KB/s instead of ~120.
//
// The simulation is z-up; three.js is y-up, so everything simulated lives in `world`, rotated -90°
// about x. Poses arrive 24 times a second; motion is interpolated between them, about one tick
// behind the newest, so it stays smooth at the display's frame rate.
import * as THREE from "./vendor/three/three.module.min.js";
import { GLTFLoader } from "./vendor/three/GLTFLoader.js";
import { RoomEnvironment } from "./vendor/three/RoomEnvironment.js";
import { RoundedBoxGeometry } from "./vendor/three/RoundedBoxGeometry.js";

const BACKGROUND = 0x0f1318;
const FLOOR_CENTRE = "#1f2731";      // the floor: a soft pool of light under the work area, fading to the background
const FLOOR_EDGE = "#0f1318";
const ESTIMATE = 0x7cc4ff;          // where the AI believes the cube is (style.css --ai)
const MAX_PIXEL_RATIO = 2;          // beyond 2x a phone looks the same and only gets hotter
const PIXEL_BUDGET = 3840 * 2160;   // at most a 4K picture: a big window on a 1x screen supersamples less
const FRAME_ASPECT = 4 / 3;         // the shape the camera (teleop.view_*) was framed for; any box keeps all of it in view
// A phone or tablet (touch first) draws at its screen's density; a desktop draws at 2x even on a 1x
// screen and the browser scales it down (supersampling: smooth edges on a 1080p laptop). The quality
// steps below take it back down if the device can't keep up.
const TOUCH = Boolean(window.matchMedia?.("(pointer: coarse)").matches);
const BUFFER = 12;                  // states kept for interpolation (half a second)
const DELAY_TICKS = 1;              // drawn one tick behind the newest state: smooth, still prompt
const SLOW_FRAME_MS = 20;
// Shadows as sharp as the device can afford: a phone keeps 2048 (a 4096 map alone is 64 MB of GPU memory).
const SHADOW_MAP = TOUCH ? 2048 : 4096;           // a frame slower than this: wait as long again before the next one
// Quality steps, best first: a device that can't keep up steps down (2 s at < 40 fps), and back up
// after 10 s at the display's rate. Shadows go last but one: they show the gripper's height.
const PRESETS = [
  { ratio: 2, shadows: true }, { ratio: 1.5, shadows: true }, { ratio: 1.25, shadows: true },
  { ratio: 1, shadows: true }, { ratio: 1, shadows: false }, { ratio: 0.75, shadows: false },
  { ratio: 0.5, shadows: false },
];
// Pacing (the `pace` option, for a page driven by held keys): the fps steps above react after 2 s per level,
// and without a GPU (software WebGL, a weak laptop or phone) the sharpest frames take 300 ms or more. Held-key
// messages (every 100 ms) wait behind them and the arm stops 300 ms after the last one. Paced, two slow frames
// in a row jump straight to the level whose frames fit (a frame's cost follows its pixel count), and
// onSettled() tells the page once frames are smooth. Frames are judged by the gap between animation frames,
// not the time inside one: WebGL hands the drawing to the GPU process, so a draw returns early and its cost
// shows up as the wait for the next frame, which is exactly how long the page could not send held keys.
export const FRAME_BUDGET_MS = 60;  // a longer frame delays the 100 ms held-key messages noticeably
const PACE_TARGET_MS = FRAME_BUDGET_MS / 2;
const SLOW_IN_A_ROW = 2;            // one slow frame can be a one-off (shader compile, a resize)
const WARMUP_FRAMES = 1;            // the first frame at a size compiles shaders and uploads meshes on every device
const SMOOTH_IN_A_ROW = 3;          // settled: this many frames in a row within the budget
const SETTLE_MAX_MS = 5000;         // or this long after the first frame, whatever the device: never locks anyone out

/** The level to jump to from `current` after a frame that took `cost` ms: the first expected under target. */
export function levelFor(presets, current, cost) {
  const pixels = (p) => p.ratio * p.ratio;
  for (let i = current + 1; i < presets.length; i += 1) {
    if (cost * (pixels(presets[i]) / pixels(presets[current])) <= PACE_TARGET_MS) return i;
  }
  return presets.length - 1;
}

const simToThree = ([x, y, z]) => new THREE.Vector3(x, z, -y);

// A square texture with a radial gradient from `inner` (centre) to `outer`, alpha `a0` to `a1`: flat
// `inner` out to `from` (a fraction of the radius), then fading until `to`, flat `outer` beyond.
function radialTexture(inner, outer, a0 = 1, a1 = 1, from = 0, to = 1, size = 512) {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  const rgba = (hex, a) => {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  };
  grad.addColorStop(from, rgba(inner, a0));
  grad.addColorStop(from + 0.35 * (to - from), rgba(inner, a0 * 0.8 + a1 * 0.2));
  grad.addColorStop(to, rgba(outer, a1));
  if (to < 1) grad.addColorStop(1, rgba(outer, a1));
  g.fillStyle = grad;
  g.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// The robot's finish: its white shell as glossy lacquered plastic, the dark parts satin. The model's
// own colours are kept; only how they take the light changes.
const FINISH = {
  white: { roughness: 0.26, clearcoat: 0.7, clearcoatRoughness: 0.18 },
  grey: { roughness: 0.45, clearcoat: 0.2, clearcoatRoughness: 0.4 },
  dark: { roughness: 0.5, clearcoat: 0.15, clearcoatRoughness: 0.45 },
};
const finishes = new Map();
function finish(material) {
  const f = FINISH[material.name];
  if (!f) return material;
  if (!finishes.has(material.name)) {
    finishes.set(material.name, new THREE.MeshPhysicalMaterial({
      name: material.name, color: material.color, metalness: 0, emissive: material.emissive, ...f }));
  }
  return finishes.get(material.name);
}
const srgb = (rgba) => new THREE.Color().setRGB(rgba[0], rgba[1], rgba[2], THREE.SRGBColorSpace);

export class Viewer {
  /**
   * @param {HTMLElement} container  filled by the canvas: the page's view box, of any shape
   * @param {object} scene           the server's "scene" message
   * @param {object} hooks           onFirstFrame(), onDisplay(state), onRender(), onFail(error), onSettled()
   * @param {string} quality         "auto" (adapts to the device), "high" or "low" (fixed)
   * @param {object} options         pace: true to drop at once to a picture the device draws smoothly (see above)
   */
  constructor(container, scene, hooks = {}, quality = "auto", { pace = false } = {}) {
    this.container = container;
    this.scene = scene;
    this.hooks = hooks;
    this.periodMs = 1000 * (scene.period_s || 1 / 24);
    this.buffer = [];
    this.offset = null;              // performance.now() of tick 0, from the earliest arrivals
    this.shown = null;               // the newest state already on screen
    this.links = [];
    this.disposed = false;
    this.frames = 0;
    const native = window.devicePixelRatio || 1;
    const best = Math.min(TOUCH ? native : Math.max(native, 2), MAX_PIXEL_RATIO);
    this.presets = PRESETS.filter((p, i) => p.ratio <= best || i === PRESETS.length - 1);
    if (this.presets[0].ratio < best) this.presets.unshift({ ratio: best, shadows: true });
    this.mode = quality;
    this.preset = quality === "low" ? this.presets.length - 1 : 0;
    this.quality = { since: performance.now(), frames: 0, changed: 0 };
    this.nextFrameAt = 0;
    this.pacing = pace ? { last: null, first: null, seen: 0, smooth: 0, slow: 0, settled: false } : null;
    this.tmp = { p: new THREE.Vector3(), q: new THREE.Quaternion(), pa: new THREE.Vector3(),
                 pb: new THREE.Vector3(), qa: new THREE.Quaternion(), qb: new THREE.Quaternion() };
  }

  async load(onProgress = () => {}) {
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer = renderer;
    renderer.setPixelRatio(this.presets[this.preset].ratio);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NeutralToneMapping;   // keeps the cube red and the goal green (ACES washes them out)
    renderer.toneMappingExposure = 1.05;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.domElement.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      this.fail(new Error("WebGL context lost"));
    });

    const s = this.scene;
    const three = new THREE.Scene();
    three.background = new THREE.Color(BACKGROUND);
    three.fog = new THREE.Fog(BACKGROUND, 2.6, 6.5);
    const pmrem = new THREE.PMREMGenerator(renderer);
    three.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    three.environmentIntensity = 0.85;        // studio reflections: the robot's white shell reads as glossy plastic
    pmrem.dispose();
    this.three = three;

    // Lights, a three-point studio: soft sky fill, a warm key light that casts the shadows, a cool rim
    // light from behind that outlines the arm against the dark background.
    three.add(new THREE.HemisphereLight(0xe4ecff, 0x1a1f26, 0.45));
    const key = new THREE.DirectionalLight(0xfff3e6, 2.7);
    key.position.copy(simToThree([1.1, 0.7, 1.7]));
    key.target.position.copy(simToThree([0.4, 0, 0]));
    key.castShadow = true;
    key.shadow.mapSize.set(SHADOW_MAP, SHADOW_MAP);
    Object.assign(key.shadow.camera, { left: -0.75, right: 0.75, top: 0.85, bottom: -0.75, near: 0.5, far: 3.6 });
    key.shadow.bias = -0.0002;
    key.shadow.normalBias = 0.01;
    key.castShadow = this.presets[this.preset].shadows;
    this.key = key;
    three.add(key, key.target);
    const rim = new THREE.DirectionalLight(0xb8ccff, 1.1);
    rim.position.copy(simToThree([-1.2, -0.8, 1.0]));
    three.add(rim);
    const fill = new THREE.DirectionalLight(0xdfe8ff, 0.35);        // lifts the shaded side of the arm
    fill.position.copy(simToThree([0.9, -1.3, 0.6]));
    three.add(fill);

    // Floor: a pool of light under the robot and the work area, fading into the background, with a
    // 10 cm grid that ends inside it and fades into the fog (no hard horizon line).
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(10, 10),
                                 new THREE.MeshStandardMaterial({ map: radialTexture(FLOOR_CENTRE, FLOOR_EDGE, 1, 1, 0.03, 0.2),
                                                                  roughness: 0.9, metalness: 0 }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.set(0.35, 0, 0);                    // centred between the robot's base and the work area
    floor.receiveShadow = true;
    three.add(floor);
    const grid = new THREE.GridHelper(2.2, 22, 0x3e4855, 0x2f3740);
    grid.material.transparent = true;
    grid.material.opacity = 0.5;
    grid.position.set(0.35, 0.0004, 0);
    three.add(grid);
    // A soft contact shadow under the robot's base, so it stands on the floor instead of floating.
    const contact = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.5),
                                   new THREE.MeshBasicMaterial({ map: radialTexture("#000000", "#000000", 0.6, 0, 0, 1),
                                                                 transparent: true, depthWrite: false }));
    contact.rotation.x = -Math.PI / 2;
    contact.position.y = 0.0006;
    three.add(contact);

    const world = new THREE.Group();
    world.rotation.x = -Math.PI / 2;     // simulation coordinates from here on (z up)
    three.add(world);
    this.world = world;

    // Where the cube can start: a faint panel with an outline, so people know the play area.
    const [x0, x1] = s.workspace.x, [y0, y1] = s.workspace.y;
    const area = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0),
                                new THREE.MeshStandardMaterial({ color: 0x323b47, roughness: 0.85, transparent: true,
                                                                 opacity: 0.45 }));
    area.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0.0006);
    area.receiveShadow = true;
    world.add(area);
    const outline = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(x0, y0, 0.0008), new THREE.Vector3(x1, y0, 0.0008),
      new THREE.Vector3(x1, y1, 0.0008), new THREE.Vector3(x0, y1, 0.0008)]),
      new THREE.LineBasicMaterial({ color: 0x5d6b7d, transparent: true, opacity: 0.8 }));
    world.add(outline);

    // Named zones (instructions): thin coloured tiles on the floor with a lit edge, from the scene message.
    // The tile is 1.5 mm thick: a block resting in the zone sinks into it by that much, which is invisible.
    for (const z of s.zones ?? []) {
      const colour = srgb(z.rgba);
      const tile = new THREE.Mesh(new RoundedBoxGeometry(z.size[0], z.size[1], 0.003, 2, 0.0015),
                                  new THREE.MeshStandardMaterial({ color: colour.clone().multiplyScalar(0.8), roughness: 0.5,
                                                                   emissive: colour, emissiveIntensity: 0.06 }));
      tile.position.set(z.center[0], z.center[1], 0);
      tile.receiveShadow = true;
      world.add(tile);
      const [hx, hy] = [z.size[0] / 2 - 0.002, z.size[1] / 2 - 0.002];
      const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(-hx, -hy, 0), new THREE.Vector3(hx, -hy, 0), new THREE.Vector3(hx, hy, 0), new THREE.Vector3(-hx, hy, 0)]),
        new THREE.LineBasicMaterial({ color: colour.clone().lerp(new THREE.Color(0xffffff), 0.45), transparent: true, opacity: 0.9 }));
      edge.position.set(z.center[0], z.center[1], 0.0016);
      world.add(edge);
    }

    if (s.goal) {
      const disc = new THREE.CylinderGeometry(s.goal.radius, s.goal.radius, 0.0012, 64);
      disc.rotateX(Math.PI / 2);                       // the cylinder's axis: three's y -> simulation z
      const green = srgb(s.goal.rgba).multiplyScalar(0.8);    // a touch deeper: under bright light it reads neon
      this.goal = new THREE.Mesh(disc, new THREE.MeshStandardMaterial({ color: green, roughness: 0.65 }));
      this.goal.receiveShadow = true;
      this.goal.visible = false;
      world.add(this.goal);
    }

    const size = s.cube.size;
    this.cube = new THREE.Mesh(new RoundedBoxGeometry(size, size, size, 4, size * 0.08),
                               new THREE.MeshPhysicalMaterial({ color: srgb(s.cube.rgba), roughness: 0.35,
                                                                clearcoat: 0.6, clearcoatRoughness: 0.25 }));
    this.cube.castShadow = this.cube.receiveShadow = true;
    world.add(this.cube);

    // "Watch the AI": where its camera puts the cube, drawn through the arm (no depth test) so the
    // estimate stays in view while the hand hides the cube. A faint fill makes 1 px edges readable.
    const box = new THREE.BoxGeometry(size * 1.1, size * 1.1, size * 1.1);
    this.estimate = new THREE.Group();
    this.estimate.add(
      new THREE.Mesh(box, new THREE.MeshBasicMaterial({ color: ESTIMATE, transparent: true, opacity: 0.14,
                                                        depthTest: false, depthWrite: false })),
      new THREE.LineSegments(new THREE.EdgesGeometry(box),
                             new THREE.LineBasicMaterial({ color: ESTIMATE, transparent: true, opacity: 0.95,
                                                           depthTest: false })));
    this.estimate.renderOrder = 10;
    this.estimate.traverse((o) => { o.renderOrder = 10; });
    this.estimate.visible = false;
    world.add(this.estimate);

    const gltf = await new GLTFLoader().loadAsync(s.model, (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    });
    if (this.disposed) return;
    for (const name of s.links) {
      const link = gltf.scene.getObjectByName(name);
      if (!link) throw new Error(`the robot model has no link ${name}`);
      link.traverse((o) => {
        if (!o.isMesh) return;
        o.castShadow = o.receiveShadow = true;
        o.material = finish(o.material);
      });
      link.visible = false;                            // until its first pose arrives
      world.add(link);
      this.links.push(link);
    }

    this.camera = new THREE.PerspectiveCamera(s.camera.fov_deg, 4 / 3, s.camera.near, s.camera.far);
    this.camera.position.copy(simToThree(s.camera.eye));
    this.camera.lookAt(simToThree(s.camera.target));

    this.container.appendChild(renderer.domElement);
    this.resize();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(this.container);
    renderer.setAnimationLoop((now) => this.frame(now));
  }

  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(this.presets[this.preset].ratio, Math.sqrt(PIXEL_BUDGET / (w * h)));
    if (this.renderer.getPixelRatio() !== ratio) this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(w, h, false);
    // The framing just holds the hand's whole reachable box from top to bottom, so it is never cropped:
    // a wider box shows more of the room at the sides, a narrower one more above and below.
    const aspect = w / h;
    const halfHeight = Math.tan(THREE.MathUtils.degToRad(this.scene.camera.fov_deg) / 2) * Math.max(1, FRAME_ASPECT / aspect);
    this.camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(halfHeight));
    this.camera.aspect = aspect;
    this.camera.updateProjectionMatrix();
  }

  /** A state from the server: keep its poses for interpolation. */
  push(state) {
    if (!state.links || state.tick == null) return;
    const last = this.buffer[this.buffer.length - 1];
    if (last && state.tick <= last.tick) {
      if (state.tick < last.tick - 4) this.restart();  // a new simulation: its ticks start over
      else return;                                     // a duplicate or late state
    }
    const est = performance.now() - state.tick * this.periodMs;
    this.offset = this.offset == null ? est : Math.min(est, this.offset + 0.5);   // creeps up if the link slows
    this.buffer.push(state);
    if (this.buffer.length > BUFFER) this.buffer.shift();
  }

  restart() {
    this.buffer.length = 0;
    this.offset = null;
    this.shown = null;
  }

  frame(now) {
    if (this.pacing) this.pace(now);
    // After a slow frame, skip frames for as long as it took: drawing never takes more than half
    // the page's main thread, so messages (and their acks) and input always get their turn.
    if (now < this.nextFrameAt) return;
    const started = performance.now();
    const buf = this.buffer;
    if (buf.length) {
      const t = (performance.now() - this.offset) / this.periodMs - DELAY_TICKS;
      let a = buf[0], b = a, alpha = 0;
      if (t >= buf[buf.length - 1].tick) {
        a = b = buf[buf.length - 1];
      } else if (t > buf[0].tick) {
        let i = buf.length - 1;
        while (i > 0 && buf[i - 1].tick > t) i -= 1;
        a = buf[i - 1];
        b = buf[i];
        alpha = (t - a.tick) / (b.tick - a.tick);
      }
      this.apply(a, b, alpha);
      if (a !== this.shown) {
        const first = this.shown == null;
        this.shown = a;
        this.hooks.onDisplay?.(a);
        if (first) this.hooks.onFirstFrame?.();
      }
    }
    this.renderer.render(this.three, this.camera);
    const cost = performance.now() - started;
    this.nextFrameAt = cost > SLOW_FRAME_MS ? started + 2 * cost : 0;
    this.hooks.onRender?.();
    this.adapt();
  }

  apply(a, b, alpha) {
    const { pa, pb, qa, qb } = this.tmp;
    const place = (obj, A, B) => {
      pa.fromArray(A, 0); qa.fromArray(A, 3);
      if (A !== B) {
        pb.fromArray(B, 0); qb.fromArray(B, 3);
        pa.lerp(pb, alpha);
        qa.slerp(qb, alpha);
      }
      obj.position.copy(pa);
      obj.quaternion.copy(qa);
      obj.visible = true;
    };
    for (let i = 0; i < this.links.length; i += 1) place(this.links[i], a.links[i], b.links[i]);
    if (a.cube_pose) place(this.cube, a.cube_pose, b.cube_pose ?? a.cube_pose);
    const ea = a.ai?.estimate, eb = b.ai?.estimate;
    this.estimate.visible = Boolean(ea);
    if (ea) {
      pa.fromArray(ea, 0);
      if (eb && b !== a) pa.lerp(pb.fromArray(eb, 0), alpha);
      this.estimate.position.copy(pa);
    }
    if (this.goal) {
      const goal = b.goal ?? a.goal;
      this.goal.visible = Boolean(goal);
      if (goal) this.goal.position.set(goal[0], goal[1], 0.0007);
    }
  }

  /** Step quality down while the device can't keep up; back up once it has headroom. */
  adapt() {
    const q = this.quality, now = performance.now();
    q.frames += 1;
    if (now - q.since < 2000) return;
    const fps = (1000 * q.frames) / (now - q.since);
    q.since = now;
    q.frames = 0;
    if (document.hidden || this.mode !== "auto") return;
    let next = this.preset;
    if (fps < 40 && next < this.presets.length - 1) next += 1;
    else if (fps > 57 && next > 0 && now - q.changed > 10000) next -= 1;
    if (next !== this.preset) this.setPreset(next);
  }

  setPreset(next) {
    this.quality.changed = performance.now();         // steps back up only after 10 s at the display's rate
    this.preset = next;
    this.key.castShadow = this.presets[next].shadows;
    this.resize();                                     // takes the new pixel ratio
  }

  /** Paced: judge the gap since the last animation frame; jump down after two slow ones; report when settled. */
  pace(now) {
    const p = this.pacing;
    const gap = p.last == null ? 0 : now - p.last;
    p.last = now;
    if (document.hidden) return;
    p.first ??= now;
    p.seen += 1;
    if (p.seen > WARMUP_FRAMES) {
      const slow = gap > FRAME_BUDGET_MS;
      p.smooth = slow ? 0 : p.smooth + 1;
      p.slow = slow ? p.slow + 1 : 0;
      if (this.mode === "auto" && p.slow >= SLOW_IN_A_ROW && this.preset < this.presets.length - 1) {
        p.slow = p.smooth = p.seen = 0;                // the new size gets its own warm-up
        this.setPreset(levelFor(this.presets, this.preset, gap));
      }
    }
    const lowest = this.preset >= this.presets.length - 1 && p.seen > WARMUP_FRAMES + SMOOTH_IN_A_ROW;
    if (!p.settled && (p.smooth >= SMOOTH_IN_A_ROW || lowest || now - p.first > SETTLE_MAX_MS)) {
      p.settled = true;
      this.hooks.onSettled?.();
    }
  }

  fail(error) {
    if (this.disposed) return;
    this.hooks.onFail?.(error);
  }

  dispose() {
    this.disposed = true;
    this.observer?.disconnect();
    if (this.renderer) {
      this.renderer.setAnimationLoop(null);
      this.renderer.domElement.remove();
      this.renderer.dispose();
    }
  }
}
