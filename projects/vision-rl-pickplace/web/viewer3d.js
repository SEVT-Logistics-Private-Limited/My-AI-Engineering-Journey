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

const BACKGROUND = 0x11151b;
const FLOOR = 0x1a1f26;
const ESTIMATE = 0x7cc4ff;          // where the AI believes the cube is (style.css --ai)
const MAX_PIXEL_RATIO = 2;          // beyond 2x a phone looks the same and only gets hotter
const BUFFER = 12;                  // states kept for interpolation (half a second)
const DELAY_TICKS = 1;              // drawn one tick behind the newest state: smooth, still prompt
const SLOW_FRAME_MS = 20;           // a frame slower than this: wait as long again before the next one
// Quality steps, best first: a device that can't keep up steps down (2 s at < 40 fps), and back up
// after 10 s at the display's rate. Shadows go last but one: they show the gripper's height.
const PRESETS = [
  { ratio: 2, shadows: true }, { ratio: 1.5, shadows: true }, { ratio: 1.25, shadows: true },
  { ratio: 1, shadows: true }, { ratio: 1, shadows: false }, { ratio: 0.75, shadows: false },
  { ratio: 0.5, shadows: false },
];

const simToThree = ([x, y, z]) => new THREE.Vector3(x, z, -y);
const srgb = (rgba) => new THREE.Color().setRGB(rgba[0], rgba[1], rgba[2], THREE.SRGBColorSpace);

export class Viewer {
  /**
   * @param {HTMLElement} container  filled by the canvas (it keeps the page's 4:3 box)
   * @param {object} scene           the server's "scene" message
   * @param {object} hooks           onFirstFrame(), onDisplay(state), onRender(), onFail(error)
   * @param {string} quality         "auto" (adapts to the device), "high" or "low" (fixed)
   */
  constructor(container, scene, hooks = {}, quality = "auto") {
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
    const best = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
    this.presets = PRESETS.filter((p, i) => p.ratio <= best || i === PRESETS.length - 1);
    if (this.presets[0].ratio < best) this.presets.unshift({ ratio: best, shadows: true });
    this.mode = quality;
    this.preset = quality === "low" ? this.presets.length - 1 : 0;
    this.quality = { since: performance.now(), frames: 0, changed: 0 };
    this.nextFrameAt = 0;
    this.tmp = { p: new THREE.Vector3(), q: new THREE.Quaternion(), pa: new THREE.Vector3(),
                 pb: new THREE.Vector3(), qa: new THREE.Quaternion(), qb: new THREE.Quaternion() };
  }

  async load(onProgress = () => {}) {
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer = renderer;
    renderer.setPixelRatio(this.presets[this.preset].ratio);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NeutralToneMapping;   // keeps the cube red and the goal green (ACES washes them out)
    renderer.toneMappingExposure = 1.0;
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
    three.environmentIntensity = 0.55;
    pmrem.dispose();
    this.three = three;

    // Lights: soft sky fill, a key light that casts the shadows, a cool rim light from behind.
    three.add(new THREE.HemisphereLight(0xe4ecff, 0x20252c, 0.55));
    const key = new THREE.DirectionalLight(0xffffff, 2.4);
    key.position.copy(simToThree([1.1, 0.7, 1.7]));
    key.target.position.copy(simToThree([0.45, 0, 0]));
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -0.9, right: 0.9, top: 0.9, bottom: -0.9, near: 0.2, far: 4.5 });
    key.shadow.bias = -0.0003;
    key.shadow.normalBias = 0.015;
    key.castShadow = this.presets[this.preset].shadows;
    this.key = key;
    three.add(key, key.target);
    const rim = new THREE.DirectionalLight(0xbcd2ff, 0.7);
    rim.position.copy(simToThree([-1.2, -0.8, 1.0]));
    three.add(rim);

    // Floor with a 10 cm grid, faded into the background by the fog.
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(12, 12),
                                 new THREE.MeshStandardMaterial({ color: FLOOR, roughness: 0.95, metalness: 0 }));
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    three.add(floor);
    const grid = new THREE.GridHelper(4, 40, 0x3a4350, 0x2a313b);
    grid.material.transparent = true;
    grid.material.opacity = 0.55;
    grid.position.y = 0.0004;
    three.add(grid);

    const world = new THREE.Group();
    world.rotation.x = -Math.PI / 2;     // simulation coordinates from here on (z up)
    three.add(world);
    this.world = world;

    // Where the cube can start: a faint panel with an outline, so people know the play area.
    const [x0, x1] = s.workspace.x, [y0, y1] = s.workspace.y;
    const area = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0),
                                new THREE.MeshStandardMaterial({ color: 0x232b35, roughness: 0.9, transparent: true,
                                                                 opacity: 0.4 }));
    area.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0.0006);
    area.receiveShadow = true;
    world.add(area);
    const outline = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(x0, y0, 0.0008), new THREE.Vector3(x1, y0, 0.0008),
      new THREE.Vector3(x1, y1, 0.0008), new THREE.Vector3(x0, y1, 0.0008)]),
      new THREE.LineBasicMaterial({ color: 0x4a5767 }));
    world.add(outline);

    // Named zones (instructions): flat coloured squares on the floor, drawn from the scene message.
    for (const z of s.zones ?? []) {
      const patch = new THREE.Mesh(new THREE.PlaneGeometry(z.size[0], z.size[1]),
                                   new THREE.MeshStandardMaterial({ color: srgb(z.rgba).multiplyScalar(0.85), roughness: 0.8 }));
      patch.position.set(z.center[0], z.center[1], 0.001);
      patch.receiveShadow = true;
      world.add(patch);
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
    this.cube = new THREE.Mesh(new RoundedBoxGeometry(size, size, size, 3, size * 0.06),
                               new THREE.MeshStandardMaterial({ color: srgb(s.cube.rgba), roughness: 0.42 }));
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
      link.traverse((o) => { if (o.isMesh) o.castShadow = o.receiveShadow = true; });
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
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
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
    if (next === this.preset) return;
    q.changed = now;
    this.preset = next;
    const { ratio, shadows } = this.presets[next];
    this.key.castShadow = shadows;
    this.renderer.setPixelRatio(ratio);
    this.resize();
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
