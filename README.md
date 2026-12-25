# PROD-S Public Out-of-Sample (OOS) Ledger

**100% US-Listed ETF · 1.0x Zero-Leverage · Pre-Market Cryptographically Committed Forward Record**

This repository is the dedicated, append-only public Out-of-Sample (OOS) ledger for **`PROD-S`** (US ETF standalone defensive allocation model — **zero crypto, zero margin, zero leverage, zero shorts**).

> **Important Notice:** This ledger tracks a newly frozen live forward simulation beginning **December 2026**. It is separate from the multi-asset (`ETF + Crypto`) research ledger (`tier1-oos-ledger`) and does not represent audited client brokerage account returns.

---

## Why This Ledger Exists

1. **Zero Crypto Contamination:** Designed specifically for traditional US ETF tracking and financial-institution PoC evaluation (`100% US ETFs` only).
2. **Strictly Pre-Market Committed:** Every daily signal hash (`data/signals.csv`) is committed **strictly before US regular market open (`09:30 ET`)** and anchored with an external **RFC 3161 Trusted Timestamp Authority (DigiCert TSA)** proof in `proofs/`.
3. **Open-to-Open Settlement:** Daily returns in `data/nav_ledger.csv` are settled strictly on actual next-session US regular market open prices (`return_start_at → return_end_at`) and appended only once observed. Prior rows are never modified.
4. **Black-Box IP Protection:** Public files contain only SHA-256 signal commitments and aggregate NAVs. Underlying tickers, target weights, and frozen engine code remain private; historical pre-images can be revealed selectively under NDA to verify exact hash matches (except signal #2, see the Change Log).

---

## Independent Verification (1 Command)

Anyone can independently verify hash-chain integrity, NAV compounding arithmetic, strict pre-market commitment ordering (`signal_committed_at < us_reference_open`), and all external RFC 3161 cryptographic timestamps using only Python + OpenSSL:

```bash
pip install certifi
python verify_ledger.py
```

---

## Repository Structure

| File / Folder | Purpose |
| :--- | :--- |
| `data/FROZEN_MANIFEST.json` | Frozen SHA-256 fingerprint of the private `PROD-S` execution engine and genesis metadata |
| `data/nav_ledger.csv` | Append-only SHA-256 hash-chained daily open-to-open NAV ledger (`PROD-S` vs `SPY`, `QQQ`, `60/40`, `BIL`) |
| `data/signals.csv` | Append-only SHA-256 hash-chained pre-market signal commitments (`pre_market_verified = YES`) |
| `proofs/YYYY-MM-DD.json` & `.tsr` | External RFC 3161 DigiCert TSA cryptographic timestamp proofs covering both ledger heads |
| `verify_ledger.py` | Public, read-only audit script requiring zero private code or API keys |

---

## Change Log

**2026-12-26: signal sealing corrected.** The frozen engine file, the return calculation and every existing row are unchanged.

- **Signal #2 can never be revealed.** Its private pre-image, including the random salt, was created on a temporary server and was not saved. The commitment and timestamp stay in the ledger, but the weights behind them cannot be proven. From the next signal on, the pre-image is saved in the private repository before anything is published.
- **Mid-week signals.** The sealing step treated the latest trading day as the end of the week, so a mid-week commitment could contain weights different from those later used for returns. It now checks the actual next trading day. Signal #1 was not affected.

---

## 한국어 요약

- **`PROD-S` 미국 상장 ETF 100% 단독 모델** 전용 공개 OOS 원장입니다 (디지털자산 0%, 무차입 1.0x).
- 매일 미국 정규장 개장(`09:30 ET`) **이전**에 신호 해시(`SHA-256`)를 사전 확정(`pre_market_verified = YES`)하고, 외부 공인 타임스탬프(RFC 3161 DigiCert TSA) 증명을 `proofs/`에 함께 기록합니다.
- 모든 수익률은 익일 미국 정규장 시가 체결(Open-to-Open) 기준으로만 사후 확정되며 과거 행은 절대 수정하지 않습니다.
- **변경 기록 (2026-12-26):** 2번 신호는 원문을 저장하지 못해 내용을 공개 증명할 수 없습니다. 다음 신호부터는 원문을 비공개 저장소에 먼저 저장한 뒤 공개합니다. 주중에 봉인한 신호가 수익 계산에 쓰는 비중과 다를 수 있던 문제도 바로잡았습니다. 엔진 파일, 수익 계산, 기존 행은 바꾸지 않았습니다.
- `python verify_ledger.py` 명령어 한 줄로 누구나 해시 체인·복리 산술·장전 사전 확정 여부·외부 타임스탬프 서명을 직접 검증할 수 있습니다.
