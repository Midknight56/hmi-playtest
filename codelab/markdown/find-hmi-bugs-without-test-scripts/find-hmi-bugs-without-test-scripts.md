id: find-hmi-bugs-without-test-scripts
title: Find HMI bugs on QNX with no test scripts
summary: Let an agent tap through a touch screen app on QNX 8.0, find a planted freeze, name the blocked thread from QNX process facts, and keep the test it writes.
categories: Tools & Debugging
tags: intermediate
platforms: QEMU, Windows (WSL)
published: 2026-12-02
status: published
authors: Adrian Ferguson
feedback_link: https://github.com/qnx/codelabs/issues

# Find HMI bugs on QNX with no test scripts
## Introduction
Duration: 1:00

### Overview

A touch screen app can freeze, crash or ignore a tap. Most teams find these bugs with scripts that a person writes and keeps up by hand.

In this codelab, HMI Playtest Agent tests a sample car cockpit with no script at all. A small probe on the QNX guest reads the screen, sends taps and reads process facts from `/proc`. The agent on your PC explores the app, confirms each bug 3 times, cuts the steps down and writes a report and a test.

You will run the agent twice: once on the clean cockpit, and once with a planted freeze. Then you will run the test the agent wrote.

### What you will learn

* How to start a QNX 8.0 test machine with no window.
* How the agent finds a bug and proves it.
* How QNX thread states tell you why a screen froze.
* How to keep the generated test.

### Prerequisites

* Ubuntu 24.04 in Windows Subsystem for Linux (WSL), with Python 3.12, Git and GNU Make.
* The QNX SDP 8.0 kit installed at `~/qnx800`.
* The x86_64 QNX 8.0 Quick Start Target Image (QSTI) for QEMU. Follow the [QSTI codelab for WSL](https://qnx.github.io/codelabs/docs/qsti-qemu-on-wsl/) up to the point where the image is built. You do not need its network bridge. Note the image's output folder: it holds `ifs.bin` and `disk-qemu`.
* About 4 GB of free memory for the test machine.

---
## Get the code and build it
Duration: 5:00

Install the packages for the test machine tool. The repo carries its own copy of that tool at `tools/qvm`. It needs no root.

```bash
sudo apt install qemu-system-x86 qemu-utils sshpass python3-pil python3-venv
```

Clone the repo, make a Python environment and build the probe and the sample cockpit.

```bash
git clone https://github.com/Midknight56/hmi-playtest.git hmi-playtest
cd hmi-playtest
python3 -m venv --system-site-packages build/venv
build/venv/bin/python -m pip install -e ".[test]"
source ~/qnx800/qnxsdp-env.sh
export QVM_IMG=/path/to/quickstart/output
scripts/build.sh
```

Run the host tests. They need no test machine.

```bash
PYTHON=$PWD/build/venv/bin/python make -s -C tests/host test
```

The last line says how many tests passed. No test should fail.

---
## Start a test machine and the cockpit
Duration: 4:00

Start a fresh QNX machine called `lab-1`. The script starts the probe on the guest and prints the host port that reaches it.

```bash
port=$(scripts/target-up.sh lab-1)
echo "$port"
```

Install the sample cockpit on the guest. This builds it there with GTK 4.

```bash
bash sample-app/install.sh lab-1
```

Start a clean copy of the cockpit. The command prints the cockpit's process ID.

```bash
bash sample-app/reset.sh lab-1
```

Positive
: The cockpit has five screens: Home, Climate, Navigation, Media and Alerts. It also has bug switches. Every switch is off now.

---
## Test the clean cockpit
Duration: 6:00

Run the agent. `--restart` gives it the command that starts a fresh copy, so it can replay what it finds.

```bash
build/venv/bin/python -m agent run --machine lab-1 --port "$port" --app cockpit \
  --budget 60 --restart "bash sample-app/reset.sh lab-1" --out build/lab/clean
echo "exit code $?"
```

It prints `0 findings` and exit code 0. Open `build/lab/clean/index.html` in a browser. The report says "No confirmed bugs" and shows the screen map: the five screens the agent reached and the taps that moved between them.

Negative
: An empty report is a result, not a failure. The bug rules are general (freeze, crash, dead button, cut text, overlap, slow response, memory growth, low contrast), so a clean app must give 0 findings.

---
## Plant a freeze and find it
Duration: 8:00

Turn on the freeze switch. With it on, the Defrost button makes the cockpit's UI thread wait for the sample media service, which answers late.

```bash
bash sample-app/reset.sh lab-1 --bugs freeze
build/venv/bin/python -m agent run --machine lab-1 --port "$port" --app cockpit \
  --budget 60 --restart "bash sample-app/reset.sh lab-1 --bugs freeze" --out build/lab/freeze
echo "exit code $?"
```

It prints `1 finding` and exit code 1. Open `build/lab/freeze/index.html`.

The first line of the finding reads like this:

```
Defrost froze the screen for 2.203 s. The UI thread was blocked on mediasvc.
```

Open **Details**. The QNX evidence lists each thread of the cockpit with its state. Thread 1 is in `STATE_REPLY`, blocked on the `mediasvc` process. The probe reads this with `devctl(DCMD_PROC_TIDSTATUS)` on `/proc/<pid>/ctl`. A tool that only reads pixels sees a frozen screen. QNX tells you who the screen is waiting for.

The replay steps say "Tap Climate" and "Tap Defrost". The agent found the freeze after many taps, then replayed shorter and shorter paths, 3 times each, until only the 2 taps that matter were left.

---
## Run the test the agent wrote
Duration: 4:00

The report links to `assets/1/test/test_replay.py`. The agent's pytest plugin gives that test its `replay` helper. Tell the plugin how to reach the app and run the test with the freeze still on:

```bash
export PLAYTEST_PORT="$port" PLAYTEST_APP=cockpit
PLAYTEST_RESTART="bash sample-app/reset.sh lab-1 --bugs freeze" \
  build/venv/bin/python -m pytest -q build/lab/freeze/assets/1/test/test_replay.py
```

The test fails: the freeze is there. Now run it on the clean cockpit, as if the bug were fixed:

```bash
PLAYTEST_RESTART="bash sample-app/reset.sh lab-1" \
  build/venv/bin/python -m pytest -q build/lab/freeze/assets/1/test/test_replay.py
```

The test passes. Keep this file with your app's tests: it fails until the freeze is fixed.

---
## Stop the test machine
Duration: 1:00

```bash
tools/qvm down lab-1
```

`tools/qvm list` shows `lab-1` as inactive.

---
## Summary
Duration: 1:00

You tested a touch screen app on QNX 8.0 with no test script. The agent:

* explored all five screens by itself,
* gave 0 findings on the clean app,
* found the planted freeze, cut it to 2 taps and named the blocked thread and the process it waited for,
* wrote a test that fails with the bug and passes without it.

To test your own app, start it on the guest, pass its process name to `--app` and a command that starts a fresh copy to `--restart`.

Learn more: [the repo's README](../../../README.md).
