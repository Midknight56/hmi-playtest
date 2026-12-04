# HMI Playtest Agent

The tester explores an app without a person writing each test. It combines pixels with QNX process facts and writes a replay test for each confirmed bug. Its output is a bug report with steps, a clip, system evidence and a test.

## People and flow

An engineer testing a cockpit or device display starts the host program. The explorer reads a frame and chooses a control. The probe sends the input. The explorer records the next frame and facts. A rule can then connect a frozen view with a blocked thread and its peer process.

The host maps screens and transitions. Rules look for crashes, freezes, dead buttons, cut text, overlap, slow responses, memory growth and low contrast. Response limits belong to the app under test. The reducer keeps a candidate only when three fresh replays out of three reproduce it. The writer turns the reduced steps into a test. The report shows the evidence, replay clip and screen map.

The sample cockpit has a switch for each planted bug. A clean tour with the switches off checks false alarms. The toolkit check recommends GTK 4 with Cairo for its labeled controls and plain Screen as the fallback. A codelab walks through this flow.

## Decisions

* The guest uses its virtual display configuration. No desktop window or GPU setup is needed.
* On the disposable test image the probe starts as root to open the privileged display and input provider contexts, then drops to the system logger's ordinary account (user 21) with a locked list of abilities before it serves any request. The test window runs as the regular guest user.
* Our native probe reads the display, delivers input and gathers facts. A single connection carries all three. The probe serves all of it as the local device `/dev/playprobe` and opens no network port. A small relay (`probe/relay/relay.c`) holds the host's connection and passes each request to the device; it runs as an ordinary user with its abilities locked. The older direct socket stays behind `PLAYPROBE_PATH=socket` for comparison only.
* The host reads text using optical character recognition. Plain rules decide findings. An optional local model or a model using the user's own key suggests actions. The judge can use the plain policy.
* One hang is one finding. While the same thread keeps waiting on the same process, taps on other screens are not new freezes. A freeze after the thread ran again is a new finding.
* Run tests against our own app or open source apps built for the test. Report app behavior. Measure our code.
* The probe serves full frames, changed tiles, touch input, process facts and the local device. The host explores, confirms, shortens and writes tests.

## Files

| Path | Purpose |
| --- | --- |
| `probe/core/` | Portable C format and tile hashes |
| `probe/qnx/` | Resource manager at `/dev/playprobe`, Screen adapters and fact sources |
| `probe/relay/` | Relay that passes each host request to `/dev/playprobe` |
| `agent/probe_client.py` | Host connection and typed message values |
| `agent/perception/`, `agent/map.py`, `agent/explorer.py` | Widgets, stable views and action history |
| `agent/oracles/`, `agent/shrink.py`, `agent/testgen.py` | Findings, confirmation and test output |
| `agent/report/`, `agent/ai/` | Report and optional action adviser |
| `tests/host/`, `tests/target/` | Portable tests and guest tests |
| `scripts/`, `evidence/` | Build and receipts |
| `sample-app/`, `codelab/` | Sample cockpit and judge walkthrough |

## Wire format 0.1

`probe/core/proto.h` owns the format. The probe opens no network port. The host sends one request at a time to the relay, which writes each request to `/dev/playprobe` as one write and reads back the whole reply. Every reply echoes the request sequence. The header has 16 bytes. It contains four magic bytes `HMIT`, two version bytes `0,1`, a two byte message type, a four byte body length and a four byte sequence. Integers use network byte order. The body limit is 64 MiB. A bad header or an oversized request closes the stream.

| Request | Reply |
| --- | --- |
| Hello | Empty hello with the agreed version |
| Get frame with base id | Frame id, display size, format and tile count. Each tile has a rectangle followed by packed RGBA bytes in row order. Base zero requests a full view. |
| Inject | Acknowledgment after dispatch. Input has kind, display x and y, contact id, value and flags. A tap is down then up. |
| Wait for change | Frame id and a flag. Zero means the app did not change during the requested wait. |
| Facts for a process after a cursor | UTF8 JSON with processes, memory bytes, threads, blocking process ids, crash notices, logs and the new cursor. Process zero requests all. |
| Error | Numeric code and UTF8 detail. Unsupported features return code 2. |

The first display supplies the actual size. Coordinates start at its top left. Frame id zero is reserved. A later tile service may return a full tile for an expired base. Facts return current process data and events after the cursor. A missing numeric fact is JSON `null`. See the header for every field and its order.
