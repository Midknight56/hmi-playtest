# HMI Playtest Agent film

The film is one minute long and silent. The captions ship as a separate file.

The current film was made on 3 Dec 2026 at 1:14 AM, before the relay (commit 647a61b). In it the host reaches the probe on the probe's own network port. The shipped build sends every host request through the relay and `/dev/playprobe`; the screens and steps are the same.

## Phase 1

Run both commands in the project folder under Ubuntu 24.04.

```bash
bash film/make.sh test
bash film/make.sh dry
```

The first command checks that the word reader rejects a single planted frame, an empty opening and a caption beyond the end. The second command records the real host tests with timing. It renders that terminal session between two pictures already committed under `evidence/`. The pictures are from earlier work. No guest starts and no stills are copied to `evidence/film/`.

The dry film and its captions are in `D:/Projects/qnx-entries/_data/hmi-playtest/film/dry/`. The dry film only checks the film process. It is not for submission.

## Live capture

Wait for the lane lead to end the quiet window. Use the Ubuntu 24.04 shell in the project folder. The QNX 8.0 kit must be at `~/qnx800`. The Quick Start image must be in the usual location for `tools/qvm`, or in the folder set by `QVM_IMG`.

The host needs Python 3.12 with the ability to create an environment, Pillow, pyte, ffmpeg, ffprobe, tesseract and DejaVu fonts. The capture creates a Python environment in the output folder and installs the cockpit runner dependencies there. For the report, it looks for an installed browser or the cached headless browser. Set `FILM_BROWSER` if its executable lives elsewhere.

```bash
bash film/make.sh
bash film/make.sh check
```

The capture uses only guest `hmi-playtest-g50`. It starts with all cockpit switches off. It records the clean run, turns the freeze switch on, records the finding, and runs the generated test with the switch on and off. It stops the guest before encoding the film. If a capture stops early, the capture folder printed by the command holds the raw logs.

The cockpit pictures come from the screen probe during each run. The tap rings use the coordinates in the same run's action history. The report is the page written during that capture. A hidden browser opens the Details section on that page. Terminal words are drawn from the timed terminal log. The edit shortens waits between outputs and holds each result for reading.

The final film and captions are in `D:/Projects/qnx-entries/_data/hmi-playtest/film/`. Set `FILM_DIR` to use a different output folder. The producer writes the three stills and updates the word check receipt only after the live film passes.

The check reads every distinct decoded frame with optical character recognition, which turns the words in an image into text. It checks for cockpit controls or terminal text in the first ten seconds, checks visible words and caption times, and verifies that there is no audio. The source recordings establish where the pictures and terminal text came from.
