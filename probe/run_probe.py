#!/usr/bin/env python3
"""Probe: can a GitHub Actions runner use the pinned TDX server?

Faithful to the production path: QuoteConnection handshake (0x000D) plus
daily-kline requests (0x052D) parsed by tdx_api.parse_klines -- the same
code path the local zt-archive pipeline uses. Only 123.60.84.66:7709 is
contacted for quotes. Writes probe_result.json next to this script.
"""
import json
import socket
import struct
import sys
import time
import types
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tdx_api  # noqa: E402

HOST = "123.60.84.66:7709"
CMD_KLINE = 0x052D


def kline_body(market, code, start, count):
    symbol = struct.pack("<H6s", market, code.encode("ascii"))
    return symbol + struct.pack("<HHHH", 4, 1, start, count) + bytes(26)


result = {"host": HOST, "steps": {}}

try:
    with urllib.request.urlopen("https://api.ipify.org", timeout=10) as r:
        result["egress_ip"] = r.read().decode().strip()
except Exception as e:  # noqa: BLE001
    result["egress_ip"] = None
    result["egress_ip_error"] = repr(e)

t0 = time.time()
try:
    s = socket.create_connection(("123.60.84.66", 7709), timeout=20)
    result["steps"]["tcp_connect"] = "ok"
    result["steps"]["tcp_connect_ms"] = round((time.time() - t0) * 1000)
    s.close()
except Exception as e:  # noqa: BLE001
    result["steps"]["tcp_connect"] = "FAIL: %r" % (e,)


def one_run():
    out = {}
    args = types.SimpleNamespace(timeout=20, expansion=False)
    t0 = time.time()
    conn = tdx_api.QuoteConnection(HOST, args)
    out["handshake_ms"] = round((time.time() - t0) * 1000)
    try:
        for market, code, name in [(1, "600519", "Moutai"), (0, "000158", "Changshan")]:
            data = conn.call(CMD_KLINE, kline_body(market, code, 0, 5))
            ns = types.SimpleNamespace(expansion=False, count=5, period="day", index=False)
            bars = tdx_api.parse_klines(data, ns)
            last = bars[-1]
            out["kline_%s" % code] = {
                "name": name,
                "bars": len(bars),
                "last_date": last.get("date"),
                "last_close": last.get("close"),
            }
    finally:
        conn.sock.close()
    return out


for tag in ("run1", "run2"):
    try:
        result["steps"][tag] = one_run()
    except Exception as e:  # noqa: BLE001
        result["steps"][tag] = "FAIL: %r" % (e,)

result["verdict"] = (
    "PASS"
    if all(isinstance(result["steps"].get(t), dict) for t in ("run1", "run2"))
    else "FAIL"
)
out_path = Path(__file__).with_name("probe_result.json")
out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps(result, ensure_ascii=False, indent=2))
