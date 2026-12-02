"""Language-to-action planning: the "body" side of the plan agreement.

A planner (the "brain", another service) turns an instruction into a plan of named
steps; this package validates the plan, grounds its names in the scene and executes it
with the learned skills. The two sides only share the plan format (``spec.py``).
"""
