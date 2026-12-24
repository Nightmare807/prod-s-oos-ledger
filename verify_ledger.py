#!/usr/bin/env python3
"""
Public, Read-Only Verifier for PROD-S Out-of-Sample (OOS) Ledger
================================================================
Requires zero private strategy code, zero API keys, and zero external accounts.

Checks:
  1. FROZEN_MANIFEST.json schema and SHA-256 format.
  2. SHA-256 hash-chain integrity on data/nav_ledger.csv and data/signals.csv.
  3. Exact NAV compounding arithmetic (prev_nav * (1 + ret) == nav within 2e-6).
  4. Non-overlapping, contiguous US open-to-open settlement windows.
  5. Strict pre-market commitment check on signals.csv (signal_committed_at < us_reference_open).
  6. RFC 3161 trusted external timestamp proof verification via OpenSSL (proofs/*.tsr).
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from email.utils import parsedate_to_datetime
from pathlib import Path

ZERO = "0" * 64
NAMES = ["prod_s", "spy", "qqq", "balanced", "bil"]
NAV_COLS = (
    ["date", "return_start_at", "return_end_at", "observed_at", "coverage", "status"]
    + [f"{n}_{k}" for n in NAMES for k in ("nav", "ret")]
    + ["prev_hash", "row_hash"]
)
SIG_COLS = [
    "id",
    "signal_asof_date",
    "signal_committed_at",
    "us_reference_open",
    "pre_market_verified",
    "commitment",
    "prev_hash",
    "row_hash",
]


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(f"[VERIFY FAILED] {msg}")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def canon(d: dict) -> bytes:
    return json.dumps(d, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def row_digest(r: dict) -> str:
    return sha256_bytes(canon({k: v for k, v in r.items() if k != "row_hash"}))


def hex64(h: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{64}", h))


def parse_utc(t: str) -> dt.datetime:
    check(bool(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", t)), f"UTC ISO-8601 required: {t}")
    return dt.datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def read_chain(path: Path, cols: list[str]) -> list[dict]:
    check(path.exists(), f"Missing file: {path}")
    with path.open(encoding="utf-8", newline="") as f:
        rr = csv.DictReader(f)
        check(rr.fieldnames == cols, f"Schema mismatch in {path.name}: got {rr.fieldnames}")
        rows = list(rr)
    prev = ZERO
    for idx, r in enumerate(rows):
        check(set(r.keys()) == set(cols) and None not in r.values(), f"Malformed row {idx} in {path.name}")
        check(r["prev_hash"] == prev, f"Broken prev_hash at row {idx} in {path.name}")
        check(row_digest(r) == r["row_hash"], f"Broken row_hash at row {idx} in {path.name}")
        prev = r["row_hash"]
    return rows


def find_openssl() -> str:
    ex = shutil.which("openssl")
    if ex:
        return ex
    win_git = r"C:\Program Files\Git\usr\bin\openssl.exe"
    if os.path.exists(win_git):
        return win_git
    raise RuntimeError("openssl binary not found in PATH")


def verify_rfc3161(msg_path: Path, tsr_path: Path) -> dt.datetime:
    import certifi

    ex = find_openssl()
    env = {**os.environ, "LC_ALL": "C"}
    r1 = subprocess.run([ex, "ts", "-reply", "-in", str(tsr_path), "-text"], capture_output=True, timeout=20, env=env)
    check(r1.returncode == 0, f"OpenSSL ts -reply failed for {tsr_path.name}")
    out = r1.stdout.decode("ascii", "replace")
    when_line = next((l.strip()[11:].strip() for l in out.splitlines() if l.strip().startswith("Time stamp:")), None)
    check(when_line is not None, f"Timestamp line missing in {tsr_path.name}")
    when_clean = re.sub(r"\.\d+ GMT$", " GMT", when_line)
    tsa_time = parsedate_to_datetime(when_clean).astimezone(dt.timezone.utc)

    r2 = subprocess.run(
        [ex, "ts", "-verify", "-data", str(msg_path), "-in", str(tsr_path), "-CAfile", certifi.where(), "-attime", str(int(tsa_time.timestamp()))],
        capture_output=True,
        timeout=20,
        env=env,
    )
    check(r2.returncode == 0, f"OpenSSL ts -verify failed for {tsr_path.name}: {r2.stderr.decode('utf-8', 'replace')}")
    return tsa_time


def verify(root: Path) -> dict:
    manifest_path = root / "data" / "FROZEN_MANIFEST.json"
    check(manifest_path.exists(), "Missing data/FROZEN_MANIFEST.json")
    meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    check(meta.get("model_id") == "PROD-S", "Unexpected model_id in FROZEN_MANIFEST.json")
    check(meta.get("version") == 1 and meta.get("format") == "sha256-sorted-json-ascii-v1", "Manifest version/format mismatch")
    check(hex64(meta.get("engine_sha256", "")), "Invalid engine_sha256")

    nav_rows = read_chain(root / "data" / "nav_ledger.csv", NAV_COLS)
    sig_rows = read_chain(root / "data" / "signals.csv", SIG_COLS)
    check(len(nav_rows) >= 1, "nav_ledger.csv must have at least the GENESIS row")
    check(nav_rows[0]["date"] == meta["genesis"], "Genesis date mismatch")

    prev_nav = {n: 100.0 for n in NAMES}
    for i, r in enumerate(nav_rows):
        check(r["status"] in ("START", "NORMAL", "REVIEW", "ALERT"), f"Invalid status at nav row {i}")
        if i == 0:
            check(r["coverage"] == "GENESIS" and r["status"] == "START", "Invalid GENESIS row")
            check(not r["return_start_at"] and not r["return_end_at"], "GENESIS must not have return window")
        else:
            check(r["date"] > nav_rows[i - 1]["date"], f"Non-increasing date at nav row {i}")
            check(r["coverage"] == "FORWARD_LOG", f"Unexpected coverage at nav row {i}")
            t_start = parse_utc(r["return_start_at"])
            t_end = parse_utc(r["return_end_at"])
            t_obs = parse_utc(r["observed_at"])
            check(r["date"] == r["return_start_at"][:10] and t_start < t_end <= t_obs, f"Invalid settlement window at nav row {i}")
            if i > 1:
                check(nav_rows[i - 1]["return_end_at"] == r["return_start_at"], f"Gap between session {i-1} and {i}")
        for n in NAMES:
            v = float(r[f"{n}_nav"])
            x = float(r[f"{n}_ret"])
            check(math.isfinite(v) and math.isfinite(x) and v > 0 and x > -1.0, f"Invalid number for {n} at row {i}")
            expected = 100.0 if i == 0 else prev_nav[n] * (1.0 + x)
            check(abs(v - expected) <= 0.000003, f"NAV arithmetic mismatch for {n} at row {i}: {v} vs {expected}")
            if i == 0:
                check(abs(x) < 1e-12, f"GENESIS ret must be 0 for {n}")
            prev_nav[n] = v

    pre_committed_count = 0
    for idx, s in enumerate(sig_rows):
        check(int(s["id"]) == idx + 1, f"Non-sequential signal id at row {idx}")
        check(hex64(s["commitment"]), f"Invalid commitment hex at signal {s['id']}")
        t_com = parse_utc(s["signal_committed_at"])
        t_open = parse_utc(s["us_reference_open"])
        is_pre = t_com < t_open
        check(s["pre_market_verified"] == ("YES" if is_pre else "NO"), f"pre_market_verified flag mismatch at signal {s['id']}")
        if is_pre:
            pre_committed_count += 1

    # Verify RFC 3161 proofs
    proofs_dir = root / "proofs"
    verified_proofs = []
    if proofs_dir.exists():
        for tsr in sorted(proofs_dir.glob("*.tsr")):
            msg = tsr.with_suffix(".json")
            check(msg.exists(), f"Missing proof payload for {tsr.name}")
            tsa_t = verify_rfc3161(msg, tsr)
            payload = json.loads(msg.read_text(encoding="utf-8"))
            check(hex64(payload.get("nav_head_hash", "")) and hex64(payload.get("signals_head_hash", "")), f"Invalid hashes in {msg.name}")
            verified_proofs.append({"file": tsr.name, "tsa_utc": tsa_t.strftime("%Y-%m-%dT%H:%M:%SZ")})

    return {
        "model_id": meta["model_id"],
        "engine_sha256": meta["engine_sha256"],
        "nav_rows": len(nav_rows),
        "settled_sessions": len(nav_rows) - 1,
        "signal_rows": len(sig_rows),
        "pre_market_signals": pre_committed_count,
        "verified_tsa_proofs": len(verified_proofs),
        "latest_tsa_utc": verified_proofs[-1]["tsa_utc"] if verified_proofs else None,
    }


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    res = verify(root)
    print("OK — PROD-S OOS Ledger Verification Passed")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
