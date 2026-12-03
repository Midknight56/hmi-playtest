# Build and run

Use Ubuntu 24.04 in WSL, Python 3.12, GNU make, gcc and the QNX SDP 8.0 kit. The guest is the QNX 8.0 x86_64 quick start image. The judge needs a licensed local image and kit. The guest needs network access the first time, when the sample app installs GTK. Target binaries build in the Linux user's cache. The checkout contains only their sources.

## Test machines

The scripts start and stop QNX test machines with `tools/qvm`, which is part of this repo. It needs no root and
no systemd. Install its packages and point it at the quick start image's output folder (the folder that holds
`ifs.bin` and `disk-qemu`):

```bash
sudo apt install qemu-system-x86 qemu-utils sshpass python3-pil
export QVM_IMG=/path/to/quickstart/output
```

## Prepare and build in WSL

```bash
python3 -m venv --system-site-packages build/venv
build/venv/bin/python -m pip install -e ".[test]"
source ~/qnx800/qnxsdp-env.sh
scripts/build.sh
make -C tests/host test
```

The host package reads screen text with RapidOCR (ONNX Runtime). The tests use pytest and the target image check uses Pillow. To check the client on Windows after the C fixture is built, run `py -3.12 -m pytest -q tests/host` from the checkout.

## Named machine

Use a new name. The gate starts and stops its own machine. It writes a table to `evidence/` and the display capture to `build/skeleton/frame.png`. The full gate returns 1 until all planned rows pass.

```bash
scripts/gate.sh playtest-check
```

For an interactive client run, the helper prints only the host port on standard output.

```bash
port=$(scripts/target-up.sh playtest-manual) || exit 1
trap 'tools/qvm down playtest-manual' EXIT
python3 - "$port" <<'PY'
import sys
from agent.probe_client import ProbeClient
with ProbeClient("127.0.0.1", int(sys.argv[1])) as probe:
    probe.hello()
    frame = probe.get_frame()
    print(frame.width, frame.height)
PY
```

## Stock judge image

`scripts/run-qemu.sh /path/to/quickstart/output` opens the raw disk in snapshot mode. It runs with no window and forwards localhost ports 2222 and 8000. In another WSL shell, after building, use the image's SSH login. The following commands upload both programs and start the display and probe. The probe runs in the foreground of the SSH session. Close the emulator after the check.

```bash
scp -P 2222 "$(make -s print-out)/playprobe" "$(make -s print-out)/tapwin" qnxuser@127.0.0.1:/tmp/
ssh -t -p 2222 qnxuser@127.0.0.1 'sudo slmctl -n /dev/slm-init "stop qconn" && { sudo slay -f -s KILL qconn || true; }'
ssh -t -p 2222 qnxuser@127.0.0.1 'sudo sh -c "screen -u 36:36 -c /usr/share/screen/graphics-virtual-display.conf && waitfor /dev/screen 10 && /tmp/playprobe"'
```

On the stock image, port 8000 belongs to `qconn`. Release it in the disposable guest before starting the probe. The named machine helper does this automatically. SSH uses its own port.

The full automated skeleton uses `tools/qvm`. A second build target is available with `make aarch64`. The tested guest architecture is x86_64.

## Optional: the tap adviser (not in the gate)

The adviser is off by default and every other row runs without it. To run T9, start a local model server that accepts the [request format](https://docs.ollama.com/api/generate) on `127.0.0.1:11434`, with the model [`qwen3:4b-instruct-2507-q4_K_M`](https://ollama.com/library/qwen3) installed (about 2.5 GB, Apache 2.0). Set `PLAYTEST_ADVISER_PORT` if the server uses another port. Then run `bash tests/target/T9.sh <new machine name>`.
