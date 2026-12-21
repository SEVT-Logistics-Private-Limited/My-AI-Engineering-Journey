// The 3D view for driving by hand (F25): held keys need paced frames.
//
// Without a GPU (software WebGL, a weak laptop or phone) the live viewer's sharpest frames take 300 ms or more,
// and the page's held-key messages (every 100 ms) wait behind them; the robot stops 300 ms after the last one.
// Since v12 the live viewer paces itself when asked ({ pace: true }): two slow frames in a row jump straight to
// the picture that fits, and hooks.onSettled() tells the page once frames are smooth (at most 5 s after the
// first frame), so the page offers the controls only then. This module only turns that on.
import { Viewer } from "/live/viewer3d.js";

export class DriveViewer extends Viewer {
  constructor(container, scene, hooks, quality) {
    super(container, scene, hooks, quality, { pace: true });
  }
}
