// The camera over the house. "Follow" stays behind the robot and turns with it; dragging looks around; Top is the house map;
// a room view stands over that room. Angles are map angles (radians): `azimuth` is where the camera stands around what it looks at,
// so it looks along azimuth + pi. That heading goes with the held keys: "forward" always moves into the screen.
import { toThree } from "./viewer.js";

const DEG = Math.PI / 180;
const DRIVE = { elevation: 36 * DEG, distance: 2.9, ahead: 0.35, height: 0.35 };
const ARM = { elevation: 50 * DEG, distance: 1.75, ahead: 0.45, height: 0.55, side: 32 * DEG };   // beside the arm, so it hides nothing
const ELEVATION = [6 * DEG, 89.5 * DEG];
const DISTANCE = [0.8, 16];
const GLIDE_S = 0.35;

const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v));

export function createCamera(el, { onChange = () => {} } = {}) {
  const now = { azimuth: Math.PI, elevation: DRIVE.elevation, distance: 6, x: 4.4, y: 0.7, z: 0.35 };
  const goal = { ...now, distance: DRIVE.distance };
  let view = "follow", turned = false, arm = false, robot = { x: 4.4, y: 0.7, yaw: 0 }, info = null, last = performance.now(), aspect = 1.5;
  const pointers = new Map();
  let pinch = null;

  function aim() {
    if (view === "follow") {
      const p = arm ? ARM : DRIVE, c = Math.cos(robot.yaw), s = Math.sin(robot.yaw);
      if (!turned) goal.azimuth = robot.yaw + Math.PI + (arm ? ARM.side : 0);
      Object.assign(goal, { x: robot.x + p.ahead * c, y: robot.y + p.ahead * s, z: p.height });
    }
  }

  function apply(camera) {
    const t = performance.now(), dt = Math.min(0.6, (t - last) / 1000);
    last = t;
    aspect = camera.aspect;
    aim();
    const k = 1 - Math.exp(-dt / GLIDE_S), fast = 1 - Math.exp(-dt / 0.12);
    now.azimuth = wrap(now.azimuth + wrap(goal.azimuth - now.azimuth) * k);
    for (const q of ["elevation", "distance", "z"]) now[q] += (goal[q] - now[q]) * k;
    for (const q of ["x", "y"]) now[q] += (goal[q] - now[q]) * (Math.hypot(goal.x - now.x, goal.y - now.y) > 0.6 ? k : fast);
    const flat = now.distance * Math.cos(now.elevation);
    camera.position.copy(toThree(now.x + flat * Math.cos(now.azimuth), now.y + flat * Math.sin(now.azimuth),
                                 now.z + now.distance * Math.sin(now.elevation)));
    camera.lookAt(toThree(now.x, now.y, now.z));
  }

  function look(dx, dy) {
    now.azimuth = goal.azimuth = wrap(now.azimuth - dx * 0.007);
    if (dy) now.elevation = goal.elevation = clamp(now.elevation + dy * 0.005, ELEVATION);
    if (!turned) { turned = true; onChange(); }
  }
  const zoom = (by) => { goal.distance = clamp(goal.distance * by, DISTANCE); };

  el.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, mouse: e.pointerType === "mouse" });
    try { el.setPointerCapture(e.pointerId); } catch { /* it still follows this pointer */ }
    el.classList.add("grabbing");
    pinch = null;
  });
  el.addEventListener("pointermove", (e) => {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y;
    p.x = e.clientX;
    p.y = e.clientY;
    if (pointers.size === 1) return look(dx, p.mouse ? dy : 0);           // one finger up and down scrolls the page
    const [a, b] = [...pointers.values()], d = Math.hypot(a.x - b.x, a.y - b.y), y = (a.y + b.y) / 2;
    if (pinch) {
      if (d > 0 && pinch.d > 0) zoom(pinch.d / d);
      look(0, y - pinch.y);
    }
    pinch = { d, y };
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    el.addEventListener(type, (e) => {
      pointers.delete(e.pointerId);
      pinch = null;
      if (!pointers.size) el.classList.remove("grabbing");
    });
  }
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoom(Math.exp(clamp(e.deltaY / 400, [-1, 1]) * 0.4));
  }, { passive: false });
  el.addEventListener("dblclick", () => api.show("follow"));

  /** The distance at which a w by d patch of floor fits the picture. */
  function fitting(w, d) {
    const half = Math.tan(22.5 * DEG);
    return 1.06 * Math.max(d / 2 / half, w / 2 / half / Math.max(aspect, 0.5));
  }

  const api = {
    apply,
    heading: () => wrap(now.azimuth + Math.PI),
    get view() { return view; },
    get turned() { return turned; },
    setHouse(scene) { info = scene; },
    setRobot([x, y, yaw]) { robot = { x, y, yaw }; },
    /** Closer and beside the hand in arm mode, back behind the robot when driving. */
    setArm(on) {
      if (on === arm) return;
      arm = on;
      if (view === "follow") {
        const p = arm ? ARM : DRIVE;
        turned = false;
        Object.assign(goal, { distance: p.distance, elevation: p.elevation });
      }
    },
    show(name) {
      const room = info?.rooms[name];
      if (name !== "follow" && name !== "top" && !room) return;
      view = name;
      turned = false;
      if (name === "follow") {
        const p = arm ? ARM : DRIVE;
        Object.assign(goal, { distance: p.distance, elevation: p.elevation });
      } else if (name === "top") {
        const [w, d] = info.size;
        Object.assign(goal, { azimuth: -Math.PI / 2, elevation: ELEVATION[1], distance: fitting(w + 0.4, d + 0.4), x: w / 2, y: d / 2, z: 0 });
      } else {
        const [x0, y0, x1, y1] = room;
        Object.assign(goal, { azimuth: -Math.PI / 2, elevation: 58 * DEG, distance: Math.min(9, fitting(x1 - x0, y1 - y0) + 1),
                              x: (x0 + x1) / 2, y: (y0 + y1) / 2, z: 0.3 });
      }
      onChange();
    },
  };
  return api;
}
