# Optional model adviser

Pass `load_adviser()` as the explorer's adviser to ask a local model for tap suggestions. The default is `qwen3:4b-instruct-2507-q4_K_M`. RapidOCR reads the button labels and other visible text. The model gets those words, a map of tried buttons and their effects, and up to eight recent taps. The map groups views with the same buttons and positions. It records changes in visible text within each group as status changes.

The model replies with a visible button label and a one line reason. The adviser uses the center of the button, ignoring case and extra spaces in the reply. If the label is missing or ambiguous, the explorer chooses the input. The bug rules still decide whether the app failed.

Start the local model server with the model installed. The default address is `127.0.0.1:11434`. Set `PLAYTEST_ADVISER_PORT` if the server uses another port. Pass an installed model name to `load_adviser(model)` to change the model. The optional `huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` also gets the screenshot. Use a fresh adviser for each run.

The plain explorer works without a model server or credentials. A missing server, invalid reply or empty model setting lets the explorer choose its next input. Requests go to the local address. [Local model request format](https://docs.ollama.com/api/generate)

## Run the paired check

Make the installed model available to WSL at its local address. For T9, `PLAYTEST_ADVISER_MODEL` selects an installed model and `PLAYTEST_ADVISER_PORT` selects its local port. Stop the model server after the run if you started it for this test.

```bash
python3 -m venv build/venv
build/venv/bin/python -m pip install ".[test]"
source ~/qnx800/qnxsdp-env.sh
bash scripts/build.sh
bash tests/target/T9.sh hmi-playtest-g7
```

T9 first checks the planted freeze on three fresh replays. It starts a fresh app before each trial. Both runs use the same test switch, seed and budget of 60 inputs for each of ten seeds. A tap uses two inputs. T9 counts up to the first recorded sign of the freeze. It repeats each distinct path that found the freeze three times from a fresh reset. A result above 60 means the run missed the freeze within its budget.

T9 reports how many replies it used or ignored for each seed. It passes when the adviser finds the freeze on more seeds and uses fewer inputs on average on the seeds both runs reached.
