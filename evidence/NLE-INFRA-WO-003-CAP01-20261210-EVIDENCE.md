# NLE-INFRA-WO-003/CAP-01 — Evidence Summary (2026-12-10 window)

Sanitized summary of the authorized CAP-01 capacity window executed
2026-12-10 under permit `01bc6f1d…e7f` (35 min, 22:33:38Z–23:08:38Z,
owner-authorized per-action under OPS-01 Fase B; see
`docs/Owner-Decisions-2026-12-10.md` D-P0-1). Raw telemetry stays outside
Git in the execution staging area; only digests and aggregates are recorded
here. No secrets, credentials, host paths beyond volume aggregates, or
Paperclip data are included.

## Execution binding

- Repo head (staging clone): `4550d765e5c7b9592299d595b3c8dec689747087`
- Reviewed source bundle: PR #33 integrated package (head `2379ca7…`,
  independent review APPROVED), head-rebased to current main with
  pin-only changes; pre-arm checker: `MATCH` (integrity PASS,
  source_binding PASS), synthetic tests 30/30 PASS.
- Execution-copy patch (independently audited APPROVED): permit pin is
  supplied via invoker config (`window_permit_sha256`) instead of a frozen
  module constant, restoring the pre-PR33 channel; fail-closed checks
  unchanged. Execution manifest SHA-256:
  `389b0fb6712d57f7764a49a9af327786d5711cd5d6f8d805191ab943a4a7f0f5`
- Frozen correction manifest (pre-arm): `47f9f69d44aae55668fb6871e712f3596ee8622e36b2de16ca71bbffa4109bc5` (checker-verified pre-arm)
- Fixture SHA-256: `8831ff1a5baf34e3434920eceb3d77989ce8cafa9a2ad833f72384b8954754f3`
- Paperclip image (pinned index digest, cached): `sha256:bdf38d10544dc6c831e16dc027f23ad586353ef3be1a1b2c6979e63b956aceb1`
- Window permit SHA-256: `01bc6f1d321a1272d357b9eef7141c417264192afae458c21c40e730bed9eb7f`

## Result

| Stage | UTC | Result |
|---|---|---|
| WINDOW_PREFLIGHT_PASS | 22:34:49 | windowsAvail 8005 MiB · engine free 11230 MiB · paperclip volume free 119629 MiB |
| EXACT_CANDIDATE_CREATED / POLICY_CHECKED / ADMITTED | 22:34:49–50 | authorizationSha256 `9f96c4bd…a352` |
| Baseline samples | 22:34:57–22:39:54 | 60 samples; peak mem 14,6 MiB; bytesWritten 0 |
| Load samples | 22:39:59–22:49:28 | 113 samples; peak mem **279,2 MiB** (cap 512); written **178,4 MiB** load-only max; global/completed max **178,8 MiB** (cap 256) |
| FIXTURE_RESULT | 22:49:29 | **FIXTURE_COMPLETED**, exitCode 0, oomKilled false |
| CANDIDATE_CLEANUP_CONFIRMED | 22:49:30 | disposable candidate removed and verified |

- `paperclipHealth=healthy` in **all** samples (baseline, load, completed).
- Windows available memory minimum observed: 7830 MiB (baseline) — above the
  3 GiB floor throughout; Linux available minimum 10575144 KiB (~10,1 GiB overall in load phase; baseline minimum ~10,4 GiB).
- Post-window: Paperclip `/api/health` OK (`authenticated`, `private`,
  `bootstrapStatus=ready`, pinned commit `c0f13289…`); sibling local
  containers also healthy after the earlier same-day Docker maintenance
  (builder-cache prune + VHDX compaction with Desktop restart, performed
  under separate explicit authorization; all services restored healthy).

## Evidence digests (outside-Git artifacts)

- Sanitized telemetry (`telemetria-sanitizada.jsonl`, 174 SAMPLE records + 6 stage records, 180 total):
  SHA-256 `3cd18936dce9c5ed5d2b6170667d8ceb58b7cdb94c8773a6ec3c2153917734d6`
- Window record (`janela-autorizada.json`):
  SHA-256 `5398263022b7a2eb4da2565f42f6623ce14ae6cec30587b9e268be9b2081e77a`
- Approved local run record:
  SHA-256 `9f96c4bdad763a985ba99235547333caee8062152c6bfbfd19378146e3d1a352`

## Issue #12 criterion mapping (honest status)

| Criterion | Status after this window |
|---|---|
| 1. Inventory + capacity | **CAP-01 load PASS** (this evidence). Formal INV-01 inventory record (versions/digest/loopback/persistence/RAM/disk/cgroup as a single sanitized bundle) still to be assembled from preflight+health+telemetry and independently audited before claiming criterion closure. |
| 2. Authenticated cold backup | `NOT_RUN` — blocked on (a) BitLocker proof requiring an elevated session and (b) owner `-SecretRecoveryConfirmed` for the out-of-Git `paperclip.env` recovery method (D-P0-2). |
| 3. Isolated restore + RPO/RTO | `NOT_RUN` — depends on criterion 2; `measure_recovery.py` remains synthetic-tested only. |
| 4. Sanitized evidence + independent verdict | This file is the Evidence Bundle draft; independent audit of this exact SHA is required before any criterion is marked PASS. |

## Disk-maintenance disclosure (same day, pre-window)

To meet the launcher's ≥10 GiB engine-volume floor (was 6971 MiB), the
operator under explicit authorization: pruned Docker builder cache
(5.946 GB inside guest), ran guest `fstrim`, stopped Docker Desktop,
compacted `docker_data.vhdx` (32,5 GB → 27,5 GB), restarted Desktop, and
verified Paperclip + sibling containers healthy before the window.
Engine volume identity was unchanged by maintenance (recomputed
`4b92526a…` before/after). No Paperclip data, images in use, or volumes
were deleted.
