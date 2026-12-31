# Speculum

Speculum is an open-source dashboard for local and networked LLM fleets. A Python standard-library collector polls engines and GPU devices. The browser UI uses plain HTML, CSS, and JavaScript with no build step.

![Speculum advanced demo overview](assets/overview.jpg)

![Speculum advanced demo engine and event panels](assets/engines-events.jpg)

Screenshots show the advanced demo view with simulated data.

## Quick start

Python 3.9 or newer runs without a config file. TOML configuration requires Python 3.11 or newer.

```sh
python3 collector/speculum.py
```

Open `http://127.0.0.1:8792/`. The default bind address is loopback. Set `server.host` explicitly if you need LAN, tailnet, or container access.

## What it shows

- Fleet GPU cards with temperature, utilization, power, VRAM, and per-device history.
- Fleet throughput, latency, cache, queue, and VRAM metrics.
- Engine cards, context residency, token ledger, requests, events, and KV slots.
- SQLite history, CSV export, and a raw snapshot JSON panel.
- Dark and light themes, line or bar sparklines, optional charts, and standard or compact layouts.

Settings persist in the browser. `P` pauses the paint loop. `R` resyncs live data or reseeds the demo.

## Configuration

Copy `speculum.example.toml` to `speculum.toml` in the repo root or `~/.config/speculum/speculum.toml`. With no file, Speculum probes localhost and shows the sources it finds.

```toml
[server]
host = "127.0.0.1"
port = 8792

[gpu]
local = true
reporters = ["http://gpu-reporter.example.com/gpu"]

[history]
retention_days = 30

[[engine]]
name = "ollama"
type = "ollama"
url = "http://127.0.0.1:11434"
```

Replace the example reporter URL with your own HTTP endpoint. A reporter returns `{"gpus": [...]}`. GPU values can use names such as `temp_c`, `util_pct`, `mem_used_mib`, and `mem_total_mib`.

See [the engine coverage guide](docs/ENGINE-COVERAGE.md) for supported adapters and custom endpoints.

## Demo

Run the simulator without a collector backend:

```sh
python3 -m http.server 8792 --bind 127.0.0.1
```

Open `http://127.0.0.1:8792/?demo`. Demo values are intentionally simulated.

## API

The collector serves snapshot, stream, history, request, span, leaderboard, storage, export, and prune endpoints. `GET /api/requests` accepts `since` and `limit`, returns rows newest first, and caps the result at 1000 rows.

## Development

```sh
python3 -m py_compile collector/*.py
python3 -m unittest discover -s collector -p "test_*.py"
node smoke/ui-primitives.mjs
node smoke/shell.mjs
```

The collector tests use Python's standard library. The UI smoke tests use Node DOM stubs; browser rendering is not part of this suite.

The `test_hostinfo.py` platform gates skip the Windows ctypes backend on Linux and the `/proc` backend on Windows. On a Linux box the Windows path is read, not executed, so its numbers stay unverified until you run the suite on Windows.

## License

MIT. See `LICENSE`.
