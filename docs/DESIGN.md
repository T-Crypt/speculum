# Speculum 2.0 design

## Goal

Speculum 2.0 is a standalone open-source monitor for local and networked LLM fleets. It keeps the Python collector, the HTTP API, and the no-build front end. It adds multiple GPUs, multiple engines, configurable device endpoints, and a raw snapshot view.

## Data contract

The snapshot keeps the existing `gpu` object for older clients. It adds `gpus`, a list of independent device records. Each record has a stable `key`, `host`, `index`, `name`, `up`, `last`, and `hist`. The existing `engines` map remains the source for LLM engine cards. The snapshot also has a `version` field in `collector`.

The front end uses `gpus` when it is present and falls back to `gpu` for compatibility. Live and demo modes fill the same shape. The raw panel displays the actual snapshot JSON rather than a second invented data model.

## Backend

Python 3.9 runs without a config file. TOML configuration requires Python 3.11 or newer. The collector remains standard-library-only.

Local GPUs are read by one long-lived `nvidia-smi -lms 1000` process. The parser keeps every GPU row instead of overwriting earlier rows. Remote GPUs use explicit HTTP JSON reporters. The reporter contract returns `{"gpus": [...]}` at a configured URL. Speculum does not use SSH and does not start a second local GPU reader. The public reporter contract is JSON. It does not depend on a lab-specific reporter implementation.

Remote LLM engines use `[discovery] targets` and `[[engine]]` entries. Each engine record keeps its host and origin so cards can distinguish devices. The dashboard binds to loopback by default. A host setting supports explicit LAN, tailnet, or container deployment. Public exposure requires separate security review and is not enabled by this change.

Configuration loading imports `tomllib` only when a TOML file is read. Invalid ports, retention values, and reporter URLs produce a clear configuration error. The default server bind is loopback. An explicit host setting permits network deployment. API responses remain JSON with `Cache-Control: no-store`.

## Visual direction

The page is a quiet runtime console. It uses graphite surfaces, cool blue data accents, semantic status colors, sentence-case labels, and monospace numerals. Dense uppercase labeling is removed. The KPI strip leads with fleet throughput and capacity. GPU cards give each device its own temperature, utilization, power, and VRAM readings. The raw panel provides the exact JSON behind the charts.

The layout is responsive at desktop, tablet, and phone widths. Controls keep keyboard focus and 44 px touch targets. Reduced motion and the existing theme settings remain supported.

```text
[ brand | fleet status | view | settings ]
[ KPI strip ]
[ throughput | context ]
[ GPU fleet | host ]
[ raw snapshot ]
```

## Implementation units

1. Add characterization tests for snapshot shape, GPU row parsing, remote reporter parsing, and configuration validation.
2. Add the fleet GPU state and remote reporter poller. Preserve the legacy `gpu` field.
3. Update live and demo front-end normalization for `gpus` and fleet VRAM.
4. Rebuild the GPU panel as a fleet view and add the raw snapshot panel.
5. Apply the new tokens and responsive layout without adding a framework or build step.
6. Update README, example configuration, CI, and the local status log.
7. Run collector tests, Node smoke tests, a live collector boot, and browser checks at mobile and desktop sizes.

## Verification predicate

The change is done when all existing collector and smoke tests pass, a live snapshot contains independent GPU records, the raw panel matches the snapshot JSON, and the dashboard renders without console errors at mobile and desktop widths. Windows host metrics remain unverified on Linux unless a Windows run is available.
