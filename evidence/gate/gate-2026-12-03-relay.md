HMI Playtest full gate, fresh guest hmi-relay-g4, 3 Dec 2026, 21 minutes, commit 647a61b, 6 active QEMU guests on the PC at start and 6 at end. Command: scripts/gate.sh <new machine name>. The host reaches the probe only through the relay and /dev/playprobe on every row; the probe opens no network port and runs as an ordinary user (user 21) with a locked list of abilities. 12 rows, 12 green.

| Test | Checks | Result | Receipt |
| --- | --- | --- | --- |
| F5 | One frame and one tap | GREEN | PASS frame 1280 x 768, DOWN 31 47, UP 31 47 |
| T1 | Host protocol and client | GREEN | 65 passed, 22 subtests passed in 33.27s |
| T2 | Reference pixels and changed tiles | GREEN | PASS host tiles: full, unchanged, pixel order, clipped edges, reconstruction |
| T3 | 1000 taps within one pixel | GREEN | PASS local wait without change |
| T4 | Planted freeze and crash | GREEN | PASS crash process ID, app log after crash and shared cursor |
| T5 | Clean cockpit tour | GREEN | PASS T5: 5 screens, 21 tour taps, 1 fresh replay tap, all switches off |
| T6 | Every cockpit screen reached | GREEN | PASS ordered probe inputs and app facts for every step |
| T7 | Each planted bug on and off | GREEN | T7: 8/8 planted candidates, 0 false alarms |
| T8 | Generated tests reproduce and clear | GREEN | T8: 8/8 generated tests checked |
| T10 | One command: clean app empty, planted freeze found | GREEN | PASS T10: clean report is empty and freeze report identifies Defrost |
| T11 | Probe runs as an ordinary user with a locked list of abilities | GREEN | PASS T11: probe is denied the ability to start a process as another user |
| T12 | Host requests pass only through /dev/playprobe | GREEN | PASS T12: with the relay stopped the host gets no answer, so no other path exist |

Red: 0 of 12.

An earlier run of this gate on the same commit (guest hmi-relay-g3, 7 minutes) had 4 red rows: T1, T7, T8 and T10 stopped because the new checkout had no Python test folder (build/venv), for example "No module named 'cv2'". The other 8 rows were green. We made the folder and ran the whole gate again; this file is that second run.
