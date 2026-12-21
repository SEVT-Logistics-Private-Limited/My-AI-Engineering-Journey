"""Manual-control names, shared by the controller (``manual``) and the web server's message checks (light: no
simulator import). The movement names are the live Vision-RL teleop's (``pickplace.teleop.CONTROLS``)."""

from __future__ import annotations

from pickplace.teleop import CONTROLS

TWIST = ("twist_left", "twist_right")          # wrist yaw, counter-clockwise / clockwise seen from above
TURN = ("turn_ccw", "turn_cw")                 # the whole arm about the base (joint 1), seen from above; the page
                                               # maps screen left / right to these from its camera
HELD = (*CONTROLS, *TWIST, *TURN)              # controls held down, resent by the page every 100 ms
GRIPPER = "toggle_gripper"
SPEED = "speed"                                # value: an index into teleop.speeds
EVENTS = (GRIPPER, SPEED)

__all__ = ["CONTROLS", "EVENTS", "GRIPPER", "HELD", "SPEED", "TURN", "TWIST"]
