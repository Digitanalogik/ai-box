# External Security Audits (2026-12-15 Flagship Cycle)

On **2026-12-15**, two independent cold external security audits were performed against `master @ 6d0b449` (following four internal team preparation perspectives). Together they triggered the **Reality-Reset Standing Orders** (`AGENTS.md` §4), froze Stage-2 Kubernetes until PoC v1 live VM proof exists, and produced the prioritized `P0`–`P3` backlog in [ROADMAP.md](../ROADMAP.md) §5.

---

## Flagship Cold Audit Reports (Retained Here as Active Reference)

| Report | Auditor | Key Outputs | Current Status |
|---|---|---|---|
| **[EXTERNAL-AUDIT-FABLE.md](EXTERNAL-AUDIT-FABLE.md)** | Claude Fable 5.2 | `FBL-01`–`FBL-10` (incl. gateway audit ring `id()` bug, verifier exit-code gap, rootless Docker blocker, unbounded PID 1), retrospective & Return-to-Reality orders | `P0` items (`FBL-04`, `FBL-06`) **Closed (`2339a3d`)**; `P1` items tracked in [ROADMAP.md](../ROADMAP.md) §5.2 |
| **[EXTERNAL-AUDIT-CARBON.md](EXTERNAL-AUDIT-CARBON.md)** | Gemini 4 Carbon | `CBN-01`–`CBN-14` (incl. Incus LAN ACL gap, multi-part DLP bypass, enforcer crash recovery & WAL checkpoint lock, barrier timing, `diff_gate` gaps), live VM rehearsal runbook & build-vs-adopt reference | `P0` items (`CBN-02`, `CBN-03`, `CBN-04`, `CBN-07`) **Closed & Live VM Verified (`2339a3d`, `55d3ced`)**; `P1`–`P2` tracked in [ROADMAP.md](../ROADMAP.md) §5 |

For a concise Finnish executive synthesis of all 7 audit documents (including closed flaws `F01`–`F11` & `P0`, open `P1`, and the 8 Stage-2 corporate veto gates), see [fi/TIETOTURVA-YHTEENVETO.md](../fi/TIETOTURVA-YHTEENVETO.md).

---

## Archived Pre-Audit Preparation Pack

The 7 supporting pre-audit preparation briefs and read-only evidence script prepared before the flagship audits were merged have been archived under [../archive/pre-audit/](../archive/README.md#4-pre-audit--2026-12-15-pre-audit-preparation-pack):
- `HANDOVER.md`, `STATUS-MAP.md`, `BLIND-SPOTS.md`, `SESSION-AGENDAS.md` *(Qwen4-35B-A3B handover pack)*
- `ADVERSARIAL-BRIEF.md` *(ChatGPT 6.3 Astra — 148 anchors, 15 grill questions & 8 Stage-2 corporate veto gates)*
- `PERSPECTIVE-GEMINI.md` *(Gemini #2 — cross-subsystem seam analysis)*
- `REDTEAM-PERSPECTIVE-QWEN.md` *(Qwen4-uncensored — raw red-team leads `RT-01`..`RT-20`)*
- `refresh_evidence.sh` *(read-only evidence snapshot script from the pre-reset commit)*
