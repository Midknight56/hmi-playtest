# HMI Playtest Agent

An automatic tester for touch screen apps on QNX 8.0. Nobody writes the tests. It explores the app by itself, tells why the screen went wrong from QNX's own process facts, and writes a test for each bug it confirms ([setup](BUILD.md)).

Screen test tools give a script eyes and hands, and a person still writes every script. This agent writes no script up front. It finds the bug, proves it [3 times out of 3](agent/shrink.py), cuts the steps down, and hands back a report and a test that fails until the bug is fixed.

## Judging criteria at a glance

**Technological Implementation.** A native probe runs on the QNX guest. It drops to an ordinary user with a [locked list of abilities](probe/qnx/privilege.c). It reads the Screen display, sends touch input, and reads process facts with `devctl` on `/proc` (thread states, the process a thread is blocked on, memory maps), crash notices and the app's log. The probe opens no network port. It serves everything through a resource manager at `/dev/playprobe`, and a small [relay](probe/relay/relay.c) passes the host's requests to that device. A gate row fails if any request reaches the probe another way ([check](evidence/packages/8-relay/bypass-check.txt)). In 1000 tap pairs the touch landed with a largest error of 0 pixels. The host explores, checks every screen with plain code rules, replays each candidate 3 times on a fresh app, and shortens the steps. The full gate passed 12 of 12 rows on a fresh guest, with every host request going through `/dev/playprobe` and the probe as an ordinary user. Check it: [probe facts](probe/qnx/procfs.c), [touch input](probe/qnx/inject.c), [1000 taps](evidence/packages/8-B-T3.txt), [gate table](evidence/gate/gate-2026-12-03-relay.md).

**Design.** One command runs the whole test and writes one page. Each bug gets one line in plain words, a before and after picture, replay steps named by the button text ("Tap Climate", "Tap Defrost"), the QNX evidence folded under Details, a clip and the generated test. The planted freeze went from 15 steps to 2. On the clean app the same command writes an empty report and exits 0. Check it: [freeze report](evidence/packages/8-L/T10-freeze.png), [clean report](evidence/packages/8-L/T10-clean.png), [run log](evidence/packages/8-L/T10-run.txt).

**Potential Impact.** Car cockpits and medical devices run touch screens on QNX, and their screens are tested by people who write and keep up scripts by hand. A freeze or a dead button found late costs a release. In a QNX survey of 1,100 automotive software developers in 2025, 36% named debugging and testing as a top challenge for their teams ([saved quote](docs/research/qnx-developer-survey.md)). For our 8 planted bugs the agent wrote 8 replay tests, 150 lines in all; the engineer wrote none and ran one command ([the tests](evidence/packages/8-G/generated-lines.txt)). Written by hand, the same 8 tests need at least those 150 lines and 14 screen points (28 numbers) that a person must find on the screen and type, and that is before the work of finding each bug ([hand count](evidence/baseline/result.txt), [method](evidence/baseline/METHOD.md)). Screen faults do reach the road: in 2025 one carmaker recalled 1,076,138 vehicles because "a software error may cause the rearview camera image to delay, freeze, or not display" ([recall 25V315](https://api.nhtsa.gov/recalls/campaignNumber?campaignNumber=25V315), [saved record](docs/research/recall-25V315.md)). This agent gives a test engineer a bug list with the cause, not only a failed script. It works because QNX tells us exactly which thread waits on which process: on our QEMU test machine, our report says "Defrost froze the screen for 2.203 s. The UI thread was blocked on mediasvc." A pixel tool cannot write the second sentence. Check it: [freeze report](evidence/packages/8-L/T10-freeze.png), [report text](evidence/packages/8-L/T10-freeze.txt).

**Innovation & AI Creativity.** Each bug comes with its cause and a test you can keep. When the screen freezes, the agent asks QNX which thread the UI waits on and names it: "The UI thread was blocked on mediasvc." For each of the 8 planted bugs it writes a test that fails with the bug on and passes with it off, 8 of 8. It needs no knowledge of the app: a text reading model finds every button by its label, and plain code rules judge every screen (crash, freeze, dead button, cut text, overlap, slow response, memory growth, low contrast). It found 8 of 8 bugs with 0 false alarms on the clean app and reached all 5 screens in 10 inputs. A language model that picks taps is an option we tested and do not claim (see Honest limits). Check it: [blocked thread named](evidence/packages/8-L/T10-freeze.png), [8 generated tests](evidence/packages/8-G/T8-run.txt), [8 of 8 found](evidence/packages/8-F/8-F-redo-target-final.log.txt), [5 screens in 10 inputs](tests/target/explorewin/8-I2-t6-after.txt).

## In short

You point the agent at a touch screen app on a QNX 8.0 machine. It taps through the app, watches the screen and the QNX process facts, and confirms each bug by [replaying it 3 times](agent/shrink.py). You get a report page with the cause of each bug and a test you can keep. On our sample cockpit it found all 8 planted bugs and raised no false alarm on the clean app ([receipt](evidence/packages/8-F/8-F-redo-target-final.log.txt)).

## Run it

Ubuntu 24.04 in WSL, Python 3.12, the QNX SDP 8.0 kit for x86_64, and the QNX 8.0 quick start image for QEMU. Full steps: [BUILD.md](BUILD.md).

```bash
source ~/qnx800/qnxsdp-env.sh
export QVM_IMG=/path/to/quickstart/output
scripts/build.sh
scripts/gate.sh playtest-check
```

The gate starts a fresh QNX test machine on QEMU, runs every row, stops the machine, and prints one table. The full run on 3 Dec took 21 minutes, with 6 test machines on the PC at the start ([gate table](evidence/gate/gate-2026-12-03-relay.md)).

To test one app with one command:

```bash
build/venv/bin/python -m agent run --machine playtest-1 --app "<command that starts the app>" --budget 60 --out build/report
```

It exits 0 when it finds nothing, 1 when it finds bugs, and 2 when setup fails ([code](agent/__main__.py)).

## Check it

| Claim | Where to look |
| --- | --- |
| Touch lands within 0 pixels in 1000 tap pairs | [receipt](evidence/packages/8-B-T3.txt) |
| 8 of 8 planted bugs found, 0 false alarms | [receipt](evidence/packages/8-F/8-F-redo-target-final.log.txt) |
| 8 generated tests fail with the bug on and pass with it off | [receipt](evidence/packages/8-G/T8-run.txt) |
| All 5 screens reached in 10 inputs | [receipt](tests/target/explorewin/8-I2-t6-after.txt) |
| Freeze cut from 15 steps to 2, with the blocked thread named | [receipt](evidence/packages/8-L/T10-freeze.txt) |
| Clean app gives an empty report | [receipt](evidence/packages/8-L/T10-clean.png) |
| Gate: 12 of 12 rows green, host requests only through `/dev/playprobe`, probe as an ordinary user | [receipt](evidence/gate/gate-2026-12-03-relay.md) |

## Honest limits

- The bugs it found are planted in our own sample cockpit and our own sample media service.
- We also ran it on gtk4-widget-factory, an app that ships in the QNX image: 60 taps, 1 screen, no confirmed findings. That app keeps its pages in one window, so the agent mapped them as one screen. Check it: [stock app run](evidence/stock-app/README.txt).
- We also ran it on gtk4-demo from the QNX image: 80 inputs, 2 screens, no confirmed findings. A first run flagged the greyed out Run button as low contrast; a disabled control is exempt, so the rule now waits for a tap and skips faint text on a control that did nothing. Check it: [report](evidence/stock-app/gtk4-demo/README.txt), [first run](evidence/history/gtk4-demo-before-contrast-fix/README.txt).
- So the agent has found no bug we did not plant ourselves: the two stock apps above gave none. Every bug it finds in the cockpit app is one we planted.
- It runs on QNX 8.0 in QEMU on x86_64. We have not run it on a real cockpit or on an ARM board ([setup](BUILD.md)).
- An optional local language model can suggest the next tap. In our test it did not help: on 10 tries at a deep bug, the plain explorer reached it 1 time and the model 0 times. It is off by default and we make no claim for it. Check it: [model test](tests/target/explorewin/8-I3-t9-after.txt).
- The probe drops to an ordinary user with a [locked list of abilities](probe/qnx/privilege.c) after setup. It runs as the system logger's own account ([user 21](probe/qnx/main.c)), the only ordinary user that can read app logs on the image.

Sources: [RapidOCR](https://github.com/RapidAI/RapidOCR) · [Qwen3 4B Instruct 2507 model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [GTK 4](https://gitlab.gnome.org/GNOME/gtk) · [list](docs/research/sources.md)

## Licence

Apache 2.0. See [LICENSE](LICENSE).
