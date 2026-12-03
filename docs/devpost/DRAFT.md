# HMI Playtest Agent

Finds bugs in touch screen apps on QNX with no test scripts, names the blocked thread behind each freeze, and writes the test.
<!-- 126 characters -->

## Judging criteria at a glance

**Technological Implementation.** A native probe on the QNX guest reads the Screen display, sends touch input and reads thread states from `/proc` with `devctl`. In 1000 tap pairs every touch landed on its exact pixel. [Check it](../../evidence/packages/8-B-T3.txt)

**Design.** One command tests the app and writes one page: each bug in plain words, before and after pictures, replay steps named by the button text, the QNX evidence and the generated test. The planted freeze was cut from fifteen taps to 2. [Check it](../../evidence/packages/8-L/T10-freeze.png)

**Potential Impact.** Cockpit and device screens are tested with scripts that people write by hand. Our report says why the screen froze: "The UI thread was blocked on mediasvc." The agent found all 8 bugs planted in our cockpit app, with no false alarm on the clean app. [Check it](../../evidence/packages/8-F/8-F-redo-target-final.log.txt)

**Innovation & AI Creativity.** Each bug comes with its cause and a test you can keep. On a freeze it asks QNX which thread the UI waits on and names it ("The UI thread was blocked on mediasvc"), and for all 8 planted bugs it writes a test that fails with the bug and passes without it. A text reading AI model reads every button, so the agent needs no knowledge of the app. [Check it](../../evidence/packages/8-G/T8-run.txt)

## In short

HMI Playtest Agent tests a touch screen app on QNX 8.0 by itself. It taps through every screen, watches the pixels and the QNX process facts, and confirms each bug three times. The engineer gets a report with the cause of each bug and a test to keep ([setup](../../BUILD.md)).

## What it does

Point the agent at a running app with one command. It explores the screens, checks each step against general bug rules (crash, freeze, dead button, cut text, overlap, slow response, memory growth, low contrast) and replays every candidate on a fresh copy of the app. A bug counts only when it repeats three times out of three. The report shows the bug, the shortest steps that cause it, the thread states and a test file. [README](../../README.md)

## How it was built

A C probe runs on the QNX guest. It uses the Screen API to read the display and inject touch, `devctl` on `/proc` to read each thread's state and the process it is blocked on, the dump service for crash notices, and the system log. The probe opens no network port: a resource manager serves it all at `/dev/playprobe`, and a small relay passes the host's requests to that device. [probe/qnx/procfs.c](../../probe/qnx/procfs.c) · [probe/qnx/inject.c](../../probe/qnx/inject.c)

The host side is Python: an explorer, plain code bug rules, a replay and shortening step, a test writer and a report writer. A pytest plugin lets the generated test run in any project. [Run step](../../agent/run.py) · [Pytest plugin](../../agent/pytest_plugin.py)

## Challenges

A frozen screen and a slow screen look the same in pixels. The thread state tells them apart: a UI thread in `STATE_REPLY` waiting on another process is a freeze with a cause. One freeze showed up on two states of the same screen; the report now merges findings with the same kind and message. [Run step](../../agent/run.py)

Text recognition can misread a label, so a cut text finding must repeat on every replay and the text box must touch the edge of its control. [Test limits](../../README.md#honest-limits)

## What we learned

The QNX process facts are what make a report useful: the engineer learns who the screen is waiting for, not only that it stopped. Plain rules plus three replays gave no false alarm on the clean app. [Check it](../../evidence/packages/8-L/T10-clean.png)

## What is next

Run it on a real cockpit board and on Arm. Add multi touch gestures such as swipe and pinch to the explorer. [Test limits](../../README.md#honest-limits)

## Built with

- QNX
- C
- Python
- Screen
- RapidOCR
- GTK

## Upstream project URL

N/A

## Pull request URL

N/A

## Codelab

[`codelab/markdown/find-hmi-bugs-without-test-scripts/find-hmi-bugs-without-test-scripts.md`](../../codelab/markdown/find-hmi-bugs-without-test-scripts/find-hmi-bugs-without-test-scripts.md)

## Video guide

- 0:00 The agent taps through the cockpit on the QNX guest.
- 0:15 The report for the clean app: no bugs.
- 0:22 With the freeze planted, the report names Defrost and the blocked thread.
- 0:42 The generated test fails with the bug and passes without it.
