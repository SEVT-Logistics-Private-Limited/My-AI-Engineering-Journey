// The live project's 3D viewer with one change for driving by hand (F25): slow frames lower the picture at once.
//
// The live viewer starts at its sharpest picture and steps down one level every 2 s while the frame rate is low.
// Without a GPU (software WebGL, a weak laptop or phone) a sharp frame takes 300 ms or more, and the page's
// held-key messages (every 100 ms) wait behind it; the robot stops 300 ms after the last one, so the arm
// stutters, and a key pressed in the first seconds can do nothing at all. Here two slow frames in a row jump
// straight to the level whose frames fit the budget (a frame's cost follows its pixel count), and ``onSettled``
// tells the page once frames are smooth, so it offers the controls only then. The live viewer still steps back up
// (slowly) when frames are fast.
import { Viewer } from "/live/viewer3d.js";

export const FRAME_BUDGET_MS = 60;   // a frame longer than this delays the 100 ms held-key messages noticeably
const TARGET_MS = FRAME_BUDGET_MS / 2;
const SLOW_IN_A_ROW = 2;             // one slow frame can be a one-off (shader compile, a resize)
const WARMUP_FRAMES = 1;             // the first frame compiles shaders and uploads meshes on every device
const SMOOTH_IN_A_ROW = 3;           // settled: this many frames in a row within the budget
const SETTLE_MAX_MS = 5000;          // or this long after the first frame, whatever the device (never locks anyone out)

/** The level to jump to from `current` after a frame that cost `cost` ms: the first one expected under target. */
export function levelFor(presets, current, cost) {
  const pixels = (p) => p.ratio * p.ratio;
  for (let i = current + 1; i < presets.length; i += 1) {
    if (cost * (pixels(presets[i]) / pixels(presets[current])) <= TARGET_MS) return i;
  }
  return presets.length - 1;
}

export class DriveViewer extends Viewer {
  // Judged by the time between animation frames, not by the time inside one: WebGL hands the drawing to the GPU
  // process, so a draw call returns early and the cost shows up as the wait for the next frame. That wait is
  // exactly how long the page could not send held keys.
  frame(now) {
    const gap = this.lastFrame == null ? 0 : now - this.lastFrame;
    this.lastFrame = now;
    super.frame(now);
    if (!this.renderer || document.hidden) return;
    this.firstFrame ??= now;
    this.judge(gap);
    const lowest = this.preset >= this.presets.length - 1 && this.seen > WARMUP_FRAMES + SMOOTH_IN_A_ROW;
    if (!this.settled && (this.smooth >= SMOOTH_IN_A_ROW || lowest || now - this.firstFrame > SETTLE_MAX_MS)) {
      this.settled = true;
      this.hooks.onSettled?.();
    }
  }

  judge(cost) {
    this.seen = (this.seen ?? 0) + 1;
    if (this.seen <= WARMUP_FRAMES) return;
    this.smooth = cost > FRAME_BUDGET_MS ? 0 : (this.smooth ?? 0) + 1;
    this.slow = cost > FRAME_BUDGET_MS ? (this.slow ?? 0) + 1 : 0;
    if (this.mode !== "auto") return;
    if (this.slow < SLOW_IN_A_ROW || this.preset >= this.presets.length - 1) return;
    this.slow = this.smooth = 0;
    this.seen = 0;                                     // the new size gets its own warm-up
    this.preset = levelFor(this.presets, this.preset, cost);
    this.quality.changed = performance.now();          // the live viewer waits 10 s before stepping back up
    this.key.castShadow = this.presets[this.preset].shadows;
    this.resize();
  }
}
