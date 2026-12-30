"""What the robot is and may do: sizes, speeds, times. House, surface and grasp numbers are in ``config/house_2bhk.yaml``.

Every value is from docs/PLAN.md unless its comment says otherwise. The limits are applied in code on every step.
"""

import math

# time
PHYSICS_S = 0.002                       # the model's own step
TICK_S = 0.020                          # one control step
SUBSTEPS = round(TICK_S / PHYSICS_S)
COMMAND_MAX_S = 180.0                   # a whole typed command, robot time

# the base
BASE_HALF_M = 0.24                      # 48 x 48 cm
BASE_RADIUS_M = 0.34                    # the circle around it
NAV_MARGIN_M = 0.04
SLIDE_MARGIN_M = 0.02                   # ours: square to a surface, sliding sideways next to furniture
SLIDE_MAX_M = 0.70                      # ours: more than any surface needs
SPEED_EMPTY = 0.8                       # the plan said 0.5, and 0.3 with a block. Faster since 30 December 2026, decided by Rishi
SPEED_CARRY = 0.5
SPEED_FINAL = 0.1                       # the last straight move to a surface
ACCEL = 0.5
TURN_EMPTY = math.radians(60)
TURN_CARRY = math.radians(30)
TURN_ACCEL = math.radians(120)          # ours: the plan gives no value
STUCK_S = 3.0
BLIND_SLOW_M = 3.0                      # Stage 3: no floor marker for this far, drive slowly
BLIND_STOP_M = 6.0                      # and for this far, stop
SPEED_BLIND = 0.2                       # ours

# the arm
JOINT_SPEED = math.radians(60)
JOINT_ACCEL = math.radians(200)         # ours: more than this and the real joints leave the path (docs/failures.md, H6)
ARM_OFF_MAX = math.radians(3)           # ours: the real joints further than this from where they were told to be: safe stop
HAND_SPEED = 0.24
HAND_ACCEL = 1.2                        # ours: by hand, full speed after 0.2 s
HAND_OVER_M = 0.05                      # by hand, the grip point stays this far above any surface
ARM_SIDE_M = 0.12                       # sideways offset the arm takes after the base has lined up
REACH_MIN_M = 0.36                      # block ahead of the robot's centre: checked by tests/test_arm.py at every surface
REACH_MAX_M = 0.72
FINGER_GAP_MIN_M = 0.035                # closed on a block
FINGER_GAP_MAX_M = 0.045
