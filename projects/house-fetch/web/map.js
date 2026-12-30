// The house from above, small: rooms, furniture, the blocks and the robot. Drawn as SVG once, then only moved.
const NS = "http://www.w3.org/2000/svg";
const SHORT = { HALL: "Hall", KITCHEN: "Kitchen", BEDROOM_1: "Bed 1", BEDROOM_2: "Bed 2" };

export function createMap(box, scene) {
  const [w, d] = scene.size, svg = add(null, "svg", { viewBox: `-0.12 -0.12 ${w + 0.24} ${d + 0.24}`, role: "img", "aria-label": "Map of the house" });
  const flip = (y) => d - y;                                                       // the map's north is up
  function add(parent, name, attributes, text) {
    const e = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
    if (text) e.textContent = text;
    parent?.append(e);
    return e;
  }
  const rect = ([x0, y0, x1, y1], cls) => add(svg, "rect", { x: x0, y: flip(y1), width: x1 - x0, height: y1 - y0, class: cls });
  const rooms = {};
  for (const [name, b] of Object.entries(scene.rooms)) rooms[name] = rect(b, SHORT[name] ? "room" : "room other");
  for (const f of scene.furniture) rect(f.box, f.name === "drop_table" ? "thing drop" : "thing");
  for (const b of scene.walls) rect(b, "wall");
  for (const [name, text] of Object.entries(SHORT)) {
    const [x0, y0, x1, y1] = scene.rooms[name];
    add(svg, "text", { x: (x0 + x1) / 2, y: flip((y0 + y1) / 2) + 0.16, class: "name" }, text);
  }
  const blocks = scene.blocks.map((b) => {
    const e = add(svg, "circle", { r: 0.13, class: "block" });
    e.style.fill = `rgb(${b.rgb.map((c) => Math.round(255 * Math.min(1, c * 1.15))).join(",")})`;
    return e;
  });
  const goal = add(svg, "circle", { r: 0.27, class: "goal", visibility: "hidden" });
  const thinks = add(svg, "circle", { class: "thinks", visibility: "hidden" });    // Stage 3: where the robot may be, as far as it knows
  const robot = add(svg, "g", { class: "robot" });
  add(robot, "circle", { r: 0.36 });
  add(robot, "path", { d: "M0.3 0 L-0.14 0.2 L-0.05 0 L-0.14 -0.2 Z" });
  box.replaceChildren(svg);

  return {
    show(state) {
      const [x, y, yaw] = state.base;
      robot.setAttribute("transform", `translate(${x} ${flip(y)}) rotate(${(-yaw * 180) / Math.PI})`);
      thinks.setAttribute("visibility", state.thinks ? "visible" : "hidden");
      if (state.thinks) {
        thinks.setAttribute("cx", state.thinks[0]);
        thinks.setAttribute("cy", flip(state.thinks[1]));
        thinks.setAttribute("r", 0.36 + state.thinks[3]);
      }
      state.blocks.forEach(([bx, by], i) => {
        blocks[i].setAttribute("cx", bx);
        blocks[i].setAttribute("cy", flip(by));
      });
    },
    /** Light up the room the robot is on its way to. */
    target(room) {
      for (const [name, e] of Object.entries(rooms)) e.classList.toggle("target", name === room);
    },
    /** Ring the block the robot is on its way to; null: none. */
    ring(at) {
      goal.setAttribute("visibility", at ? "visible" : "hidden");
      if (at) { goal.setAttribute("cx", at[0]); goal.setAttribute("cy", flip(at[1])); }
    },
  };
}
