# Departure cockpit 0.1

This training cockpit has five screens and eight bug switches. It runs as a GTK 4 app, a program with buttons and labels. Cairo draws it on the guest's virtual display. The display is 1280 by 768 pixels on the test image.

## Run the clean tour

Run in the repository root in WSL. Use a fresh machine name. Python needs Pillow for image checks. The test installs the GTK 4 development package in the guest and builds the app there.

```bash
source ~/qnx800/qnxsdp-env.sh
bash scripts/build.sh
bash tests/target/T5.sh l4-sol-d-1
```

T5 starts the probe and the app, sends touch input through the probe and checks each change in the captured view. It also restarts the app on the same guest and checks that the opening view and Flight state are fresh. T5 stops its guest at exit.

## Screens and actions

The five tabs are always visible. Each screen keeps its state when you leave it. Tapping the current tab leaves the view in place.

| Tab | Heading | Starting status | Actions |
| --- | --- | --- | --- |
| Home | Cockpit overview | Ready for departure | Start flight opens Flight. |
| Flight | Flight controls | Flight ready | Arm sets Flight armed. Hold sets Flight on hold. Land sets Flight landed. |
| Route | Route planner | Waypoint Alpha | Next waypoint cycles through Bravo, Charlie and Alpha. Reset route returns to Alpha. |
| Systems | System checks | Checks ready | Run check sets Checks clear. Sample memory records a sample. |
| Alerts | Alert center | Alert pending | Acknowledge sets Alerts cleared. Restore alerts sets Alert pending. |

The clean app should respond to a tap within 500 ms. A capture or input tool can use the visible tab and button labels. The scripted scoring tour is in `tour.py`.

## Use a guest for other tests

The shared helper starts the virtual display and the probe. Keep its printed port for the client. Install the app once per guest. Call reset before each replay. Reset prints the new app process ID after its first paint. It stops any prior app and check peer on that guest and restores all screen state. Each reset starts with all switches off unless you specify them again.

```bash
name=l4-sol-d-2
port=$(bash scripts/target-up.sh "$name") || exit 1
trap 'qvm down "$name"' EXIT
bash sample-app/install.sh "$name"
pid=$(bash sample-app/reset.sh "$name")
printf 'Probe port %s. App process %s.\n' "$port" "$pid"
```

You can pass any combination of switches as a single comma separated list.

```bash
bash sample-app/reset.sh "$name" --bugs dead_button,low_contrast
```

| Switch | Screen | Trigger and effect |
| --- | --- | --- |
| `crash` | Flight | Tap Land. The cockpit aborts. |
| `freeze` | Systems | Tap Run check. The cockpit waits for a reply from its own peer. The peer never replies. |
| `dead_button` | Flight | Tap Arm from Flight ready. The status stays at Flight ready. |
| `cut_text` | Route | Open Route. The waypoint label cuts off and ends in an ellipsis. |
| `overlap` | Alerts | Open Alerts. Restore alerts covers the right edge of Acknowledge. |
| `slow_response` | Route | Tap Next waypoint. Its update is scheduled 1700 ms later. Reset route cancels a pending update. |
| `memory_growth` | Systems | Tap Sample memory three or more times. Each of the first eight taps retains 8 MiB in the app process. |
| `low_contrast` | Alerts | Open Alerts. The status label is nearly the same color as its card. |

For scoring only, add `--truth` to the reset command. The guest writes `/tmp/cockpit/truth.json` after paint with the screen, status, enabled switches and each tested control's role, text and pixel rectangle. The rectangles use the window's top left as the origin. The explorer, bug rules and replay logic must use the public probe and must never read this file. The normal reset removes it.
