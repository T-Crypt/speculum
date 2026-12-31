"""GPU fleet parsing and serialization.

This module is pure Python. It does not start processes or make HTTP requests.
The collector owns those side effects and the shared state lock.
"""

import collections
import re
import urllib.parse

HIST_SECONDS = 60 * 60

LOCAL_FIELDS = [
    "name", "driver_version", "temperature.gpu", "utilization.gpu",
    "power.draw", "power.limit", "memory.used", "memory.total",
    "clocks.sm", "clocks.mem", "fan.speed",
    "pcie.link.gen.current", "pcie.link.width.current",
]

NUMERIC_FIELDS = (
    "temperature.gpu", "utilization.gpu", "power.draw", "power.limit",
    "memory.used", "memory.total", "clocks.sm", "clocks.mem", "fan.speed",
)


def number(value):
    """Return a finite float, or None for missing and invalid values."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = float(value)
        return value if value == value and abs(value) != float("inf") else None
    match = re.match(r"^([\d.]+)\s*([kKmM])?$", str(value).strip())
    if not match:
        return None
    result = float(match.group(1))
    unit = match.group(2)
    if unit in ("k", "K"):
        result *= 1e3
    elif unit in ("m", "M"):
        result *= 1e6
    return result


def local_row(sample_fields, vals):
    """Parse one local nvidia-smi CSV row into the collector's GPU schema."""
    if len(vals) != len(sample_fields):
        return None
    row = dict(zip(sample_fields, vals))
    out = {k: row.get(k) for k in ("name", "driver_version")}
    for key in NUMERIC_FIELDS:
        out[key] = number(row.get(key))
    generation = number(row.get("pcie.link.gen.current"))
    width = number(row.get("pcie.link.width.current"))
    out["pcie"] = ("PCIe %s x%s" % (int(generation), int(width))
                   if generation is not None and width is not None else None)
    used = out["memory.used"]
    total = out["memory.total"]
    out["memory.used_gb"] = used / 1024.0 if used is not None else None
    out["memory.total_gb"] = total / 1024.0 if total is not None else None
    fan = out["fan.speed"]
    out["fan_rpm"] = int(fan) if fan not in (None, 0.0, -1.0) else None
    out["clock_sm_mhz"] = int(out["clocks.sm"]) if out["clocks.sm"] is not None else None
    out["clock_mem_mhz"] = int(out["clocks.mem"]) if out["clocks.mem"] is not None else None
    return out


def local_lines(fields, lines, timestamp):
    """Return (index, row) pairs for every valid local GPU row."""
    rows = []
    has_index = bool(fields) and fields[0] == "index"
    for line in lines:
        parts = [part.strip() for part in line.strip().split(",")]
        if len(parts) != len(fields):
            continue
        if has_index:
            row = local_row(fields[1:], parts[1:])
            try:
                index = int(parts[0])
            except ValueError:
                index = len(rows)
        else:
            row = local_row(fields, parts)
            index = len(rows)
        if row is None:
            continue
        row["t"] = timestamp
        rows.append((index, row))
    return rows


def reporter_source(url):
    """Return a URL without credentials or query parameters for record keys."""
    try:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except (TypeError, ValueError):
        return ""
    if ":" in host:
        host = "[%s]" % host
    netloc = host + ((":%d" % port) if port else "")
    return urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))


def _pick(item, *keys):
    for key in keys:
        if key in item:
            return item[key]
    return None


def reporter_rows(payload, url, timestamp):
    """Normalize a reporter JSON document into (index, row) pairs.

    The public contract is {"gpus": [ ... ]}. Each item can use the local
    nvidia-smi field names or the reporter-friendly temp_c, util_pct,
    mem_used_mib, and mem_total_mib names. Missing values stay None.
    """
    if isinstance(payload, dict):
        items = payload.get("gpus")
    elif isinstance(payload, list):
        items = payload
    else:
        return []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []
    rows = []
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("index", position))
        except (TypeError, ValueError):
            index = position
        used = number(_pick(item, "memory.used_gb", "mem_used_gb"))
        total = number(_pick(item, "memory.total_gb", "mem_total_gb"))
        if used is None:
            used_mib = number(_pick(item, "memory.used", "mem_used_mib"))
            used = used_mib / 1024.0 if used_mib is not None else None
        if total is None:
            total_mib = number(_pick(item, "memory.total", "mem_total_mib"))
            total = total_mib / 1024.0 if total_mib is not None else None
        row = {
            "name": item.get("name") or "GPU %d" % index,
            "driver_version": item.get("driver_version"),
            "temperature.gpu": number(_pick(item, "temperature.gpu", "temp_c", "temperature")),
            "utilization.gpu": number(_pick(item, "utilization.gpu", "util_pct", "utilization")),
            "power.draw": number(_pick(item, "power.draw", "power_w")),
            "power.limit": number(_pick(item, "power.limit", "power_limit_w")),
            "memory.used_gb": used,
            "memory.total_gb": total,
            "clock_sm_mhz": number(_pick(item, "clock_sm_mhz", "clocks.sm")),
            "clock_mem_mhz": number(_pick(item, "clock_mem_mhz", "clocks.mem")),
            "fan_rpm": number(_pick(item, "fan_rpm", "fan.speed")),
            "pcie": item.get("pcie"),
            "t": timestamp,
        }
        rows.append((index, row))
    return rows


def update_record(records, key, host, index, origin, source, row,
                  maxlen=HIST_SECONDS):
    """Insert or update one record. The caller holds the shared state lock."""
    record = records.get(key)
    if record is None:
        record = {
            "key": key, "host": host, "index": index, "origin": origin,
            "source": source, "name": row.get("name"),
            "driver_version": row.get("driver_version"), "up": True,
            "last": None, "hist": collections.deque(maxlen=maxlen),
        }
        records[key] = record
    record.update({
        "host": host, "index": index, "origin": origin, "source": source,
        "name": row.get("name") or record.get("name"),
        "driver_version": row.get("driver_version") or record.get("driver_version"),
        "up": True, "last": row,
    })
    record["hist"].append(row)
    return record


def mark_down(records, origin=None, source=None):
    """Mark matching records down without discarding their last samples."""
    for record in records.values():
        if origin is not None and record.get("origin") != origin:
            continue
        if source is not None and record.get("source") != source:
            continue
        record["up"] = False


def primary_record(records):
    """Choose the legacy primary GPU, preferring a local device."""
    if not records:
        return None
    ordered = sorted(records.values(), key=lambda r: (
        r.get("origin") != "local", r.get("host") or "",
        r.get("index") if r.get("index") is not None else -1, r.get("key") or "",
    ))
    return ordered[0]


def history_payload(record):
    hist = record.get("hist") or ()
    if not hist:
        return None
    return {
        "t": [row.get("t") for row in hist],
        "temp": [row.get("temperature.gpu") for row in hist],
        "util": [row.get("utilization.gpu") for row in hist],
        "power": [row.get("power.draw") for row in hist],
        "vram_gb": [row.get("memory.used_gb") for row in hist],
    }


def serialize_record(record, include_hist=True):
    """Return the public per-GPU record, excluding internal source URLs."""
    last = dict(record["last"]) if record.get("last") else None
    out = {
        "key": record.get("key"), "host": record.get("host"),
        "index": record.get("index"), "name": record.get("name"),
        "driver_version": record.get("driver_version"),
        "origin": record.get("origin"), "up": record.get("up"), "last": last,
    }
    if include_hist:
        out["hist"] = history_payload(record)
    return out


def serialize_records(records, include_hist=True):
    ordered = sorted(records.values(), key=lambda r: (
        r.get("origin") != "local", r.get("host") or "",
        r.get("index") if r.get("index") is not None else -1, r.get("key") or "",
    ))
    return [serialize_record(record, include_hist) for record in ordered]


def fleet_vram(rows):
    """Return (used GB, total GB, device count) for known current rows.

    A sum is returned only when every included device has that value. Missing
    values remain None instead of becoming zero.
    """
    rows = [row for row in rows if row]
    if not rows:
        return None, None, 0
    used = [number(row.get("memory.used_gb")) for row in rows]
    total = [number(row.get("memory.total_gb")) for row in rows]
    used_sum = round(sum(used), 1) if all(value is not None for value in used) else None
    total_sum = round(sum(total), 1) if all(value is not None for value in total) else None
    return used_sum, total_sum, len(rows)
