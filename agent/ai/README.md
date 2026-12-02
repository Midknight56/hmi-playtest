# Optional model adviser

Pass `load_adviser()` as the explorer's adviser to ask a local model for tap suggestions. The default model is Qwen3 VL 2B Instruct. The adviser sends the current screen, visible button centers and recent taps to the model server on this computer. It accepts one listed button at a time. The explorer still records the inputs and app facts used by the bug rules.

Start the local model server with the model installed. The default address is `127.0.0.1:11434`. Set `PLAYTEST_ADVISER_PORT` if the local server uses another port. Pass a different installed model name to `load_adviser(model)` to change the model. Use a fresh adviser for each exploration run.

The plain explorer works without a model server or credentials. A missing server, invalid reply or empty model setting lets the explorer choose its next input. A keyed service would require the user's choice and a separate integration. This package has no key setting and sends requests only to the local address. [Local model request format](https://docs.ollama.com/api/generate)

## Run the paired check

Make the installed model available to WSL at its local address. For T9, `PLAYTEST_ADVISER_MODEL` selects an installed model and `PLAYTEST_ADVISER_PORT` selects its local port. Stop the model server after the run if you started it for this test.

```bash
source ~/qnx800/qnxsdp-env.sh
bash scripts/build.sh
bash tests/target/T9.sh l4-sol-c-4
```

T9 first checks the freeze on three fresh replays. It then resets the cockpit before each trial. Both runs use `deep_freeze`, the same seed and a budget of 60 inputs for each of five seeds. The adviser keeps its model seed and temperature fixed at zero. A tap uses two inputs. T9 counts up to the first recorded block on the media process. It repeats each distinct path found by the explorer three times from a fresh reset. A result above 60 means the run did not reach the freeze within its budget.
