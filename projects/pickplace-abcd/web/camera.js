// Orbit camera for the ABCD page: drag to orbit, scroll or pinch to zoom, presets, and "follow" (the camera
// turns with the arm). It moves the live viewer's public camera only; the viewer itself is unchanged.
//
// Angles are in the simulation's world frame (z up, radians): ``azimuth`` is where the camera stands around the
// robot (0: on +x, the default view across the front stations), so the camera looks along ``azimuth + pi``.
// That forward heading is what the page sends with the controls: "forward" moves the hand into the screen.

const DEFAULT = { azimuth: 0, elevation: Math.atan2(1.5, 1.5), distance: Math.hypot(1.5, 1.5) };
const TARGET_OFFSET = -0.05;                      // the default view looks at (-0.05, 0, 0): a little behind the base
const TARGET_HEIGHT = 0.0;
const ELEVATION = [8, 89].map((d) => (d * Math.PI) / 180);
const DISTANCE = [0.9, 3.6];
const SMOOTH_S = 0.28;                            // time constant of the glide to the goal view
const SNAP_RAD = (30 * Math.PI) / 180;            // follow: the arm within this of a station faces that station
const DRAG_RAD_PER_PX = 0.008;
const TILT_RAD_PER_PX = 0.006;

const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v));

/** Yaw of a link pose ``[px, py, pz, qx, qy, qz, qw]`` about world z. */
export function linkYaw(pose) {
  const [, , , x, y, z, w] = pose;
  return Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z));
}

/** ``getCamera()``: the live viewer's camera now (the page makes a new viewer when the scene changes). */
export function createOrbit(getCamera, el, { onChange } = {}) {
  const goal = { ...DEFAULT };
  const now = { ...DEFAULT };
  let follow = true, armYaw = 0, stations = [], last = performance.now(), pointers = new Map(), pinch = null;

  // ------------------------------------------------------------------ follow
  /** The direction the arm faces: the nearest station when the arm is within ``SNAP_RAD`` of one (so the hand
   *  moving about inside a station's box does not sway the view), else the arm's own heading (mid-turn). */
  function armHeading() {
    let best = null, bestD = SNAP_RAD;
    for (const s of stations) {
      const d = Math.abs(wrap(s.angle - armYaw));
      if (d <= bestD) { best = s.angle; bestD = d; }
    }
    return best ?? armYaw;
  }

  // ------------------------------------------------------------------ frame
  function apply() {
    const t = performance.now();
    const dt = Math.min(0.1, (t - last) / 1000);
    last = t;
    if (follow) goal.azimuth = now.azimuth + wrap(armHeading() - now.azimuth);
    const k = 1 - Math.exp(-dt / SMOOTH_S);
    now.azimuth += wrap(goal.azimuth - now.azimuth) * k;
    now.elevation += (goal.elevation - now.elevation) * k;
    now.distance += (goal.distance - now.distance) * k;
    const cam = getCamera();
    if (!cam) return;
    const ca = Math.cos(now.azimuth), sa = Math.sin(now.azimuth), ce = Math.cos(now.elevation);
    const tx = TARGET_OFFSET * ca, ty = TARGET_OFFSET * sa;
    const ex = tx + now.distance * ce * ca, ey = ty + now.distance * ce * sa;
    const ez = TARGET_HEIGHT + now.distance * Math.sin(now.elevation);
    cam.position.set(ex, ez, -ey);                // sim (x, y, z) -> three (x, z, -y), as the viewer draws
    cam.lookAt(tx, TARGET_HEIGHT, -ty);
  }

  // ------------------------------------------------------------------ input
  function userMoved() {
    if (follow) { follow = false; onChange?.(); }
  }
  function orbit(dx, dy) {
    goal.azimuth = now.azimuth - dx * DRAG_RAD_PER_PX;
    now.azimuth = goal.azimuth;
    if (dy) {
      goal.elevation = clamp(now.elevation + dy * TILT_RAD_PER_PX, ELEVATION);
      now.elevation = goal.elevation;
    }
    userMoved();
  }
  function zoom(factor) {
    goal.distance = clamp(goal.distance * factor, DISTANCE);
  }

  el.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
    try { el.setPointerCapture(e.pointerId); } catch { /* the orbit still follows this pointer */ }
    el.classList.add("grabbing");
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), y: (a.y + b.y) / 2 };
    }
  });
  el.addEventListener("pointermove", (e) => {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y;
    p.x = e.clientX; p.y = e.clientY;
    if (pointers.size === 1) {
      // Touch: one finger orbits sideways only (vertical swipes scroll the page); a mouse also tilts.
      orbit(dx, p.type === "mouse" ? dy : 0);
    } else if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y), y = (a.y + b.y) / 2;
      if (d > 0 && pinch.d > 0) zoom(pinch.d / d);
      goal.elevation = clamp(goal.elevation + (y - pinch.y) * TILT_RAD_PER_PX, ELEVATION);
      pinch = { d, y };
      userMoved();
    }
  });
  const end = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (!pointers.size) el.classList.remove("grabbing");
  };
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) el.addEventListener(type, end);
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoom(Math.exp(Math.max(-1, Math.min(1, e.deltaY / 400)) * 0.35));
  }, { passive: false });
  el.addEventListener("dblclick", () => api.reset());

  const api = {
    apply,
    /** The camera's forward heading on the floor (world radians): what "forward" means for the controls. */
    heading: () => wrap(now.azimuth + Math.PI),
    get follow() { return follow; },
    setFollow(on) { follow = !!on; onChange?.(); },
    /** The arm's link poses (state message): link 1's yaw is where the arm faces. */
    setArm(links) { if (links?.[1]) armYaw = linkYaw(links[1]); },
    get armYaw() { return armYaw; },
    setStations(list) { stations = list.map((s) => ({ letter: s.letter, angle: (s.angle_deg * Math.PI) / 180 })); },
    /** Presets: "front", a station letter, "top". A preset turns follow off; "reset" is the front with follow. */
    view(name) {
      if (name === "reset") {
        Object.assign(goal, { ...DEFAULT, azimuth: armHeading() });
        follow = true;
      } else if (name === "top") {
        goal.elevation = ELEVATION[1];
        goal.distance = DEFAULT.distance;
        follow = false;
      } else if (name === "front") {
        Object.assign(goal, DEFAULT);
        follow = false;
      } else {
        const s = stations.find((x) => x.letter === name);
        if (!s) return;
        Object.assign(goal, { ...DEFAULT, azimuth: s.angle });
        follow = false;
      }
      onChange?.();
    },
    reset() { api.view("reset"); },
    /** Where the camera is now: "follow", a preset's name, or "" (free). */
    current() {
      if (follow) return "follow";
      const near = (a, b) => Math.abs(wrap(a - b)) < 0.02;
      if (goal.elevation >= ELEVATION[1] - 0.01) return "top";
      if (Math.abs(goal.elevation - DEFAULT.elevation) > 0.02) return "";
      if (near(goal.azimuth, 0)) return "front";
      return stations.find((s) => near(goal.azimuth, s.angle))?.letter ?? "";
    },
  };
  return api;
}
