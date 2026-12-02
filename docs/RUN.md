# Run a playtest

Start in the root of a fresh clone in Ubuntu 24.04 in WSL. Use Python 3.12, the QNX 8.0 kit and a licensed local test image. The `qvm` command must be available in this shell. The sample app needs guest network access the first time it installs GTK.

```bash
python3 -m venv build/venv
build/venv/bin/python -m pip install ".[test]"
source ~/qnx800/qnxsdp-env.sh
bash scripts/build.sh
```

## Try the sample app

Use a name that is free. The trap stops this machine when the shell exits, even if a command fails.

```bash
name=judge-playtest-1
port=$(bash scripts/target-up.sh "$name") || exit 1
trap 'qvm down "$name"' EXIT
bash sample-app/install.sh "$name"
bash sample-app/reset.sh "$name" --bugs freeze
build/venv/bin/python -m agent run --machine "$name" --port "$port" \
    --app cockpit --budget 60 --out build/judge-report \
    --restart "bash sample-app/reset.sh $name --bugs freeze"
```

Open `build/judge-report/index.html` in a browser. Keep the whole folder together. The page links to the observed screenshots, the replay steps and the generated test.

For the sample app with all switches off, omit `--bugs freeze` from both commands that call `reset.sh`. Use a different report folder to keep both runs. To run both cases as a check, give the check its own fresh machine name.

```bash
bash tests/target/T10.sh judge-playtest-2
```

## Use your own app

Start your app and the probe on the test machine. Supply the forwarded probe port on localhost and the exact executable name shown in the process list. One running process must match the name.

The budget counts inputs. A normal tap costs two inputs, one press and one release. The default budget is 60.

Pass `--restart` with a shell command that stops the old app, starts a new process with the same settings and waits for the first screen to be ready. The command runs on the host. It must exit successfully. Each confirmed path has to match the same finding on the same screen in three fresh runs. If the search reaches its replay limit, the report keeps the shortest confirmed path found so far.

Without `--restart`, the page lists observations as unconfirmed and skips shortening. The generated tests still contain the recorded inputs. They use a pytest fixture named `replay` (a function that resets the app, plays the inputs and returns findings). The sample app fixture is in `tests/host/test_replay.py`.

The local model adviser is off by default. Add `--adviser` to use it when the local model server is ready. The built in explorer works on its own.

| Exit | Meaning |
| --- | --- |
| 0 | No findings in the report. |
| 1 | At least one finding in the report. Check whether the page marks it as confirmed. |
| 2 | The run could not finish. The command prints the reason on one line. |
