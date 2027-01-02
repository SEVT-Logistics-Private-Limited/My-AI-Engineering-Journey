# Farm Robot

A simulated robot surveys a breeding field and reports to Farmora. The words below mean the same in the code, the tests and the pages.

## The field

**Population**:
One group of plants of one crop and one generation, for example okra F2 with 5 rows of 20 plants.
_Avoid_: plot, batch

**Generation**:
F2, F3 and so on. The best plants of F2 are the parents of F3.

**Row**:
One line of plants, 90 cm from the next one.

**Lane**:
The free strip between two rows, where the robot drives.
_Avoid_: aisle, path

**Plant code**:
The name of one plant, for example `POP12-R3-P10`. It is on the label at its stake.

## The work

**Mission**:
One job for the robot, from Start to its return.
_Avoid_: task, trip

**Survey**:
A mission that photographs and scores plants.

**Collect**:
A mission that brings the tray to selected plants. A person picks, the robot carries.
_Avoid_: harvest (the robot doesn't pick)

**Mark**:
To put a marker on the ground beside a selected plant. In the agreement with the planner it is called `TAG`.

**Selected plant**:
A plant that a person has chosen in Farmora.
_Avoid_: marked plant

**Observation**:
One photo of one plant with suggested scores. It waits until a person accepts it.

**Score**:
A number from 1 to 9 for one trait of one plant.

**Measured / made up**:
A measured score was read from the photo. A made-up one comes from the simulation, and always says so.

## The tests

**Gate**:
A test that must pass with 0 failures, every run on a new seed.

**Safe stop**:
The robot stops, holds still and says why.

**Skipped plant**:
A plant without an observation. The result names it and the reason.
