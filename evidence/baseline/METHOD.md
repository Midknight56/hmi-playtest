# Hand script baseline: what a person writes to test the same 8 bugs

Written before the count. The result goes in `result.txt` beside this file, with every run counted.

## The question

A test engineer today writes a replay script by hand for each bug. How much of that work does the agent take away for our 8 planted bugs? The unit is the lines of test code and the screen points a person must find and type by hand. This is the unit a test engineer spends.

## What is counted

`scripts/hand-baseline.py` reads the 8 replay tests the agent wrote in the T8 run (`evidence/packages/8-G/generated/`, not edited by anyone). For each test it counts:

1. Lines of code (the same count as `wc -l`).
2. Inputs in the replay (each press and each release).
3. Distinct screen points (x, y) in the replay. A person writing the script by hand must find each point on the screen and type its two numbers.

A hand written script for the same bug needs at least these lines and these points, because it must press the same buttons in the same order and then check for the bug. The agent side is what the engineer typed: 0 lines and 0 points, and 1 command (`python -m agent run`).

## Limits

- Lines and points are counted. Minutes are not: we did not time a person writing the scripts.
- A real hand script must also find the bug first. The count leaves that out, so it is the smallest hand cost, not the typical one.
- A hand script would also need its own check for each bug (for example a frame timer for a freeze). The agent's checks live in shared code, and the count does not add them to the hand side.
- The bugs are the 8 we planted in our own sample app.
- The count runs once. If it fails, the failure is recorded and counted.
