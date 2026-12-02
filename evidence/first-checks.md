# First checks, entry 8 (summary; details in `evidence/first-checks/`)

| # | Check | Result | What it changes |
| --- | --- | --- | --- |
| C1 | Touch injection on the virtual display | PASS for touch (10 of 10 at the exact pixel) and keys. Pointer clicks arrive at 0, 0. The provider context needs root (errno 13 as the guest user). | The probe runs as root on the test target. Pointer position is an open item for 8-B. |
| C2 | Toolkit that draws on the virtual display | PASS with plain Screen buffers (buttons and text drawn). GTK drew too. Qt 6 gave no frame (display error 3008). | The sample app uses plain Screen buffers and our own small widget code. |
| C3 | Thread state: who blocks the UI thread | PASS. The probe read the UI thread in `STATE_REPLY` with `blocker_pid=790559`, the test server; `pidin` agrees. Works without root. `STATE_SEND` not yet exercised. | The freeze oracle can name the blocking process from `/proc`. No `pidin` parsing needed. |
| C4 | Local vision model lists the buttons | PARTIAL. Qwen3 VL 2B (Apache 2.0) through Ollama found 6 of 6 buttons with the right labels and boxes. First reply 19.77 s (model load); warm replies 0.65 to 0.74 s. Plain picture analysis found 6 of 6 in 0.87 s. | Plan fallback taken: plain picture analysis is the default. The model is optional (8-I), loaded once at start so later asks are under 1 s. |
