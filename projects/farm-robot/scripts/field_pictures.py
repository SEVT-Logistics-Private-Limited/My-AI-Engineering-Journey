"""Pictures of the small field for the docs: python scripts/field_pictures.py docs/images"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402
from house_fetch.robot import Robot  # noqa: E402

from farm_robot.camera import FieldCamera  # noqa: E402
from farm_robot.drive import CONFIG  # noqa: E402
from farm_robot.field import Field  # noqa: E402
from farm_robot.world import FieldWorld  # noqa: E402


def main(folder: Path) -> None:
    world = FieldWorld(Field.load(), 10000)
    lane, plants = world.field.lane_y(1), {(p.row, p.no): p for p in world.field.plants}

    def save(name: str, eye, target, size: int = 1280) -> None:
        picture = camera.take_from(eye, target).rgb
        small = cv2.resize(picture, (size, size * picture.shape[0] // picture.shape[1]), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(folder / name), small[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 85])

    world.reset()
    shadows = world.model.vis.map.shadowclip, world.model.vis.quality.shadowsize
    world.model.vis.map.shadowclip, world.model.vis.quality.shadowsize = 12, 8192           # all of the field, not only a part
    camera = FieldCamera(Robot(world), within=math.inf)
    save("field.jpg", (-4.2, 2.6, 2.9), (3.6, -2.4, 0.0))
    camera.close()
    world.model.vis.map.shadowclip, world.model.vis.quality.shadowsize = shadows
    camera = FieldCamera(Robot(world), within=math.inf)
    world.reset(start=(plants[1, 3].x, lane, 0.0), arm=yaml.safe_load(CONFIG.read_text())["photo_arm"]["left"]["low"])
    save("robot_in_lane.jpg", (-0.9, lane - 0.5, 1.7), (1.9, lane + 0.15, 0.45))
    world.reset()
    p = plants[2, 8]
    save("plant.jpg", (p.x, p.y - 0.57, 0.95), (p.x, p.y, 0.95 - 0.57 * math.tan(math.radians(30))), 960)
    camera.close()


if __name__ == "__main__":
    np.seterr(all="raise")
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    main(target)
