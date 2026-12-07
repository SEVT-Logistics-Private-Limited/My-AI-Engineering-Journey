// Instructions: the box you type in, and the plan it shows as the robot carries it out.
// Messages from the server (src/pickplace/remote/protocol.py): plan_wait, plan, step, plan_done,
// plan_error. Text is always set with textContent: nothing from the network becomes markup.

const MAX_CHARS = 200;
const PENDING_MS = 15000;           // give up waiting for an answer after this long (the server answers in 5 s)
const EXAMPLES = [
  ["Green zone", "place the block in the green zone"],
  ["Blue zone", "put the red block in the blue zone"],
  ["Purple zone", "drop the cube into the purple area"],
];
const STATUS_TEXT = { waiting: "waiting", running: "running", done: "done", failed: "failed", stopped: "stopped" };
const spoken = (name) => String(name).toLowerCase().replaceAll("_", " ");

// One line per plan step, the way a person would say it.
export function describeStep(step) {
  switch (step.action) {
    case "FIND": return `Find the ${spoken(step.object)}`;
    case "PICK": return `Pick up the ${spoken(step.object)}`;
    case "PLACE": return `Place it in the ${spoken(step.location)}`;
    case "END": return "Done";
    default: return String(step.action ?? "?");
  }
}

const rgb = ([r, g, b]) => `rgb(${Math.round(r * 255)} ${Math.round(g * 255)} ${Math.round(b * 255)})`;
const $ = (id) => document.getElementById(id);

export class Instructions {
  constructor({ send, canControl }) {
    this.send = send;
    this.canControl = canControl;
    this.el = {
      root: $("instruct"), form: $("instruct-form"), text: $("instruct-text"), go: $("instruct-send"),
      examples: $("examples"), plan: $("plan"), steps: $("plan-steps"), tag: $("plan-tag"), note: $("plan-note"),
    };
    this.zones = new Map();
    this.pending = false;
    this.pendingTimer = 0;
    this.enabled = false;
    this.role = null;
    this.items = [];
    this.running = false;
    for (const [label, text] of EXAMPLES) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.title = text;
      b.addEventListener("click", () => this.submit(text));
      this.el.examples.append(b);
    }
    this.el.form.addEventListener("submit", (e) => { e.preventDefault(); this.submit(this.el.text.value); });
    this.el.text.addEventListener("keydown", (e) => { if (e.code === "Escape") this.el.text.blur(); });
    this.el.text.maxLength = MAX_CHARS;
  }

  // The scene says which zones exist (and what colour they are); a page without any has no instructions.
  onScene(scene) {
    this.zones = new Map((scene.zones ?? []).map((z) => [z.name, z.rgba]));
    this.clear();
    this.enabled = this.zones.size > 0;
    this.el.root.hidden = !this.enabled;
    document.getElementById("app").dataset.instruct = this.enabled ? "on" : "off";
    this.render();
  }

  setRole(role) {
    this.role = role;
    this.render();
  }

  onMessage(msg) {
    switch (msg.type) {
      case "plan_wait": return this.note("Planner waking up… the first answer can take a few seconds.", "info");
      case "plan": return this.onPlan(msg);
      case "step": return this.onStep(msg);
      case "plan_done": return this.onDone(msg);
      case "plan_error": return this.onError(msg);
      default: return false;
    }
  }

  // ------------------------------------------------------------------ sending
  submit(raw) {
    const text = String(raw ?? "").trim();
    if (!this.enabled || this.pending) return;
    if (!this.canControl()) return this.note("Only the person driving can give instructions.", "warn");
    if (!text) return this.note("Type an instruction first, or tap an example.", "warn");
    if (text.length > MAX_CHARS) return this.note(`Instructions can be at most ${MAX_CHARS} characters.`, "warn");
    this.el.text.value = text;
    this.send({ type: "instruct", text });
    this.setPending(true);
    this.note("Thinking…", "info");
  }

  setPending(on) {
    this.pending = on;
    clearTimeout(this.pendingTimer);
    if (on) {
      this.pendingTimer = setTimeout(() => {
        this.setPending(false);
        this.note("No answer. Please try again.", "bad");
      }, PENDING_MS);
    }
    this.render();
  }

  // ------------------------------------------------------------------ receiving
  onPlan(msg) {
    this.setPending(false);
    this.items = (msg.steps ?? []).map((step, index) => ({ step, index, status: "waiting", detail: "" }));
    this.running = true;
    this.el.tag.hidden = msg.source !== "fallback";
    this.el.tag.title = msg.source === "fallback" ? `Why: ${msg.detail || "the planner did not answer"}` : "";
    this.note("", "info");
    this.drawSteps();
    return true;
  }

  onStep(msg) {
    const item = this.items[msg.index];
    if (!item) return true;
    item.status = msg.status;
    item.detail = msg.status === "failed" || msg.detail === "trying again" ? msg.detail ?? "" : "";
    this.drawSteps();
    return true;
  }

  onDone(msg) {
    this.running = false;
    for (const item of this.items) if (item.status !== "failed") item.status = "done";
    this.drawSteps();
    this.note(msg.success ? `Done in ${Number(msg.seconds).toFixed(1)} s ✓` : "The plan did not finish.",
              msg.success ? "ok" : "bad");
    return true;
  }

  onError(msg) {
    this.setPending(false);
    if (this.running) {                 // the plan on screen was cut short: show where it stopped
      this.running = false;
      for (const item of this.items) if (item.status === "running" || item.status === "waiting") item.status = "stopped";
    } else {                            // an answer to a new instruction: an earlier, finished plan is not it
      this.items = [];
      this.el.tag.hidden = true;
    }
    this.drawSteps();
    this.note(String(msg.message ?? "Something went wrong."), "bad");
    return true;
  }

  // ------------------------------------------------------------------ drawing
  clear() {
    this.items = [];
    this.running = false;
    this.setPending(false);
    this.el.plan.hidden = true;
    this.el.steps.replaceChildren();
    this.el.tag.hidden = true;
    this.note("", "info");
  }

  drawSteps() {
    this.el.plan.hidden = this.items.length === 0;
    const rows = this.items.map(({ step, index, status, detail }) => {
      const li = document.createElement("li");
      li.dataset.status = status;
      const icon = document.createElement("span");
      icon.className = "step-icon";
      icon.setAttribute("aria-hidden", "true");
      const label = document.createElement("span");
      label.className = "step-text";
      label.textContent = describeStep(step);
      li.append(icon);
      if (step.action === "PLACE" && this.zones.has(step.location)) {
        const swatch = document.createElement("i");
        swatch.className = "swatch";
        swatch.style.background = rgb(this.zones.get(step.location));
        li.append(swatch);
      }
      li.append(label);
      if (detail) {
        const d = document.createElement("small");
        d.textContent = detail;
        li.append(d);
      }
      li.setAttribute("aria-label", `Step ${index + 1}: ${describeStep(step)}, ${STATUS_TEXT[status] ?? status}`
                      + (detail ? `, ${detail}` : ""));
      return li;
    });
    this.el.steps.replaceChildren(...rows);
  }

  note(text, kind) {
    this.el.note.hidden = !text;
    if (this.el.note.textContent !== text) this.el.note.textContent = text;
    this.el.note.dataset.kind = kind;
  }

  render() {
    const controller = this.role === "controller";
    const free = this.enabled && controller && !this.pending;
    this.el.text.disabled = !controller;
    this.el.go.disabled = !free;
    for (const b of this.el.examples.children) b.disabled = !free;
    this.el.text.placeholder = controller ? "Tell the robot what to do…" : "Wait for your turn…";
    this.el.root.dataset.busy = String(this.pending || this.running);
  }
}
