"""One overhead camera per station, and the search that finds which station holds the block.

Each camera is the live camera turned to its station (eye, target and up vector), with the neighbouring stations'
boxes masked out (decision D5a), so every image looks like today's front-box image and the live detector runs
unchanged. Only the cameras a step needs are rendered: one to work at a station, all four for a search.
"""

from __future__ import annotations

from dataclasses import dataclass

from pickplace.config import Config
from pickplace.perception import ColorObjectDetector, Detection

from .adapters import FramedCamera
from .stations import Layout, neighbour_masks


@dataclass(frozen=True)
class FindResult:
    """A search over every station's camera. ``station`` is set only when exactly one camera saw the block."""
    hits: dict[str, Detection | None]          # per station; detections in that station's frame

    @property
    def seen_at(self) -> tuple[str, ...]:
        return tuple(name for name, det in self.hits.items() if det is not None)

    @property
    def station(self) -> str | None:
        seen = self.seen_at
        return seen[0] if len(seen) == 1 else None

    @property
    def detection(self) -> Detection | None:
        return self.hits[self.station] if self.station else None

    @property
    def problem(self) -> str | None:
        """Why the search cannot name a station (a ``perception`` failure), or None."""
        seen = self.seen_at
        if not seen:
            return "no block at any station"
        if len(seen) > 1:
            return f"block seen at {len(seen)} stations: {', '.join(seen)}"
        return None


class StationCameras:
    def __init__(self, layout: Layout, cfg: Config, client: int):
        self.layout, self.cfg, self.client = layout, cfg, client
        self.detector = ColorObjectDetector(cfg.perception)
        self._cameras: dict[str, FramedCamera] = {}

    def camera(self, name: str) -> FramedCamera:
        """The camera above station ``name`` (built on first use; building renders nothing)."""
        if name not in self._cameras:
            station = self.layout.station(name)
            self._cameras[name] = FramedCamera(self.cfg.camera, self.client, station.theta,
                                               neighbour_masks(self.layout, station, self.cfg), self.cfg.object.size)
        return self._cameras[name]

    def detect(self, name: str) -> Detection | None:
        """Render station ``name``'s camera and run the live detector: the block in that station's frame, or None."""
        cam = self.camera(name)
        frame = cam.capture()
        return self.detector.detect(frame.rgb, frame.depth, cam.intrinsics, cam.T_world_cam)

    def find(self) -> FindResult:
        """Search FIND: render every station's camera, in layout order."""
        return FindResult({name: self.detect(name) for name in self.layout.names})
