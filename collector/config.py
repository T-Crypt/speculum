#!/usr/bin/env python3
"""Speculum config loading (speculum.toml).

The file is optional: with none found, discovery is on and everything
else is default. Search order:

    1. --config argument (explicit path, error if it does not exist)
    2. <repo root>/speculum.toml          (next to collector/)
    3. ~/.config/speculum/speculum.toml   (Windows: %APPDATA%\\Speculum\\)

Python 3.9 can run without a config file. TOML files require Python 3.11+
because they use the standard-library tomllib module.
"""

import os
import sys
try:
    import tomllib
except ImportError:  # Python 3.9/3.10 can still run without a config file
    tomllib = None
import urllib.parse
from pathlib import Path

DEFAULTS = {
    "server": {"host": "127.0.0.1", "port": 8792},
    # `ports` adds non-default localhost/target ports to the discovery probe
    # list, for an engine running somewhere other than its stock port.
    "discovery": {"enabled": True, "ports": []},
    # Built-in threads (not the adapter scheduler). Override `url`, or give a
    # `host` / `port`, when llama-swap or Strata runs on a non-default port.
    "llama_swap": {"url": "http://127.0.0.1:9090"},
    "strata": {"url": "http://127.0.0.1:8080"},
    # Local nvidia-smi polling and explicit remote JSON reporter URLs.
    "gpu": {"local": True, "reporters": []},
    "history": {"retention_days": 30},   # 30, 60, 90 or 0 to turn off
    # Threshold alerts, each held for hold_s before it fires. vram_pct is high on
    # purpose: engines fill the card by design; the useful VRAM alert is a foreign process holding it.
    "alerts": {"vram_pct": 99, "gpu_temp_c": 83, "queue": 8, "hold_s": 30, "foreign_vram_mib": 512,
               "idle_vram_min": 30,     # an engine holding VRAM with no request this long is flagged on its card
               "engine_processes": ["llama-server", "ninfer-serve", "strata", "ollama"]},
    "engine": [],
}


def config_candidates():
    root = Path(__file__).resolve().parent.parent
    cands = [root / "speculum.toml"]
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        cands.append(Path(base) / "Speculum" / "speculum.toml")
    else:
        cands.append(Path(os.environ.get(
            "XDG_CONFIG_HOME", str(Path.home() / ".config")))
            / "speculum" / "speculum.toml")
    return cands


def _merge(dst, src):
    for k, v in (src or {}).items():
        dst[k] = v
    return dst


def _clean_engine(e):
    """Keep only the keys an engine table may carry; drop comment-only
    or unknown tables (a [[engine]] with no type is an error, not a
    discovery candidate)."""
    out = {}
    for k in ("name", "type", "url", "host", "port", "parent",
              "api_key_env", "optional",
              "health", "models", "metrics", "slots", "map"):
        if k in e:
            out[k] = e[k]
    return out


def validate(cfg):
    """Validate values that would otherwise fail later in a poll thread."""
    server = cfg.get("server") or {}
    port = server.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("server.port must be an integer between 1 and 65535")
    host = server.get("host")
    if not isinstance(host, str) or not host.strip():
        raise ValueError("server.host must be a non-empty string")
    gpu = cfg.get("gpu") or {}
    if not isinstance(gpu.get("local", True), bool):
        raise ValueError("gpu.local must be true or false")
    reporters = gpu.get("reporters", [])
    if not isinstance(reporters, list):
        raise ValueError("gpu.reporters must be a list of HTTP URLs")
    for url in reporters:
        if not isinstance(url, str):
            raise ValueError("gpu.reporters entries must be strings")
        try:
            parsed = urllib.parse.urlsplit(url)
            parsed.port
        except ValueError as exc:
            raise ValueError("invalid GPU reporter URL: %s" % url) from exc
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("GPU reporter URL must use http or https: %s" % url)
        if parsed.username or parsed.password:
            raise ValueError("GPU reporter URLs must not contain credentials")
    return cfg


def load(path=None):
    """Return (cfg, source). `path` is the --config argument or None.
    source is the file that was read, or None for built-in defaults."""
    used = None
    if path is None:
        for c in config_candidates():
            if c.is_file():
                used = c
                break
    else:
        used = Path(path)
        if not used.is_file():
            raise FileNotFoundError("config file not found: %s" % used)
    cfg = {
        "server": dict(DEFAULTS["server"]),
        "discovery": dict(DEFAULTS["discovery"]),
        "llama_swap": dict(DEFAULTS["llama_swap"]),
        "strata": dict(DEFAULTS["strata"]),
        "gpu": {"local": True, "reporters": list(DEFAULTS["gpu"]["reporters"])},
        "history": dict(DEFAULTS["history"]),
        "alerts": dict(DEFAULTS["alerts"]),
        "engine": [],
    }
    if used is None:
        return validate(cfg), None
    if tomllib is None:
        raise ValueError("TOML configuration requires Python 3.11 or newer")
    try:
        raw = tomllib.loads(used.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("invalid TOML in %s: %s" % (used, exc)) from exc
    for section in ("server", "discovery", "llama_swap", "strata", "gpu", "history", "alerts"):
        value = raw.get(section)
        if value is not None and not isinstance(value, dict):
            raise ValueError("%s must be a TOML table" % section)
        _merge(cfg[section], value)
    for e in raw.get("engine") or []:
        if isinstance(e, dict) and e.get("type"):
            cfg["engine"].append(_clean_engine(e))
    return validate(cfg), used
