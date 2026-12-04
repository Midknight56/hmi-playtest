# Drive cockpit 0.1

This sample car cockpit has five screens and nine bug switches. GTK 4 provides the controls. Cairo draws them on a virtual display at 1280 by 768 pixels. The cockpit makes no sound.

## Run the tour and switch checks

Run from the repository root in WSL. Use a fresh guest for each command. The test installs the GTK 4 development package in the guest and builds the app there. Python needs Pillow for the image checks.

```bash
source ~/qnx800/qnxsdp-env.sh
bash scripts/build.sh
bash tests/target/T5.sh hmi-playtest-g4 --frames sample-app/evidence/screens
bash tests/target/T5.sh hmi-playtest-g5 --switches
```

T5 sends taps through the probe and checks that each change is visible. The clean tour also restarts the app and checks the opening view and climate defaults. The switch checks run each trigger in isolation. T5 stops its guest at exit.

## Screens and actions

All five tabs stay visible in a menu rail on the left. The tab of the open screen joins the screen. The tabs are 104 pixels tall and the action buttons are 124 pixels tall. Switching tabs keeps the state of each screen.

| Tab | Heading | Starting status | Actions |
| --- | --- | --- | --- |
| Home | Drive | Ready to drive | Climate opens the climate screen. |
| Climate | Climate | 22 C in Auto mode | Defrost and Fan each toggle between their mode and Auto. Temp + and Temp minus change the set temperature by one degree within 16 to 30 C. |
| Navigation | Navigation | Greenwood Boulevard | Next turn cycles the street names. Clear route clears the route. The next turn starts the route again. |
| Media | Media | Daybreak, paused | Play or pause toggles playback state. Next track cycles the tracks. Load cover art records a cover load for the current track. |
| Alerts | Alerts | Low tyre pressure | Acknowledge clears the alert. Restore alerts brings it back. |

The tour steps are in `tour.py`. The five clean frames captured through the probe are in `evidence/screens/`.

## Use a guest for other tests

The shared helper starts the virtual display and probe and prints the probe port. Install the app once per guest. Call reset before each replay. Reset stops the prior app and media service and prints the new app process ID after the first paint. It starts with every switch off unless you specify switches again.

```bash
name=hmi-playtest-g6
port=$(bash scripts/target-up.sh "$name") || exit 1
trap 'qvm down "$name"' EXIT
bash sample-app/install.sh "$name"
pid=$(bash sample-app/reset.sh "$name")
printf 'Probe port %s. App process %s.\n' "$port" "$pid"
bash sample-app/reset.sh "$name" --bugs dead_button,low_contrast
```

| Switch | Screen | Trigger and effect |
| --- | --- | --- |
| `freeze` | Climate | Tap Defrost. The interface waits for a reply from the separate `mediasvc` process. The process never replies. |
| `crash` | Climate | Tap Fan. The cockpit exits by aborting. |
| `dead_button` | Climate | Tap Temp +. The temperature stays the same. Temp minus still works. |
| `cut_text` | Navigation | Open Navigation. The long street name ends in an ellipsis. |
| `slow_response` | Media | Tap Next track. The update is scheduled 1,700 ms later. |
| `memory_growth` | Media | Tap Load cover art. The app retains 8 MiB on each of the first eight taps. |
| `overlap` | Alerts | Open Alerts. Restore alerts covers the right edge of Acknowledge. |
| `low_contrast` | Alerts | Open Alerts. The status text is nearly the same colour as the card. |
| `deep_freeze` | Navigation | From a reset, open Navigation, tap Next turn twice, then tap Clear route. The cockpit waits for a reply from `mediasvc` that never comes. |

For scoring only, add `--truth` to reset. The app writes `/tmp/cockpit/truth.json` after painting. It records the screen, status, enabled switches and each tested control's role, text and pixel rectangle. Coordinates start at the top left of the window. The explorer, bug rules and replay logic must use the public probe and must never read this file. Normal reset removes it.
