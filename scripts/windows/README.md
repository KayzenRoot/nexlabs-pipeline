# Windows Paperclip operations

All scripts are non-interactive, use the pinned image/digest and never print
secret values.

| Script | Purpose |
|---|---|
| `Initialize-PaperclipSecrets.ps1` | Create protected local data/secrets/backups directories and generate `BETTER_AUTH_SECRET` and `PAPERCLIP_TOOL_ACTION_SIGNING_SECRET` once. |
| `Start-Paperclip.ps1` | Require Docker Desktop/WSL2, verify secrets/port, start the pinned compose stack and wait for `/api/health`. |
| `Stop-Paperclip.ps1` | Graceful `docker compose stop`; preserves data and volumes. |
| `Get-PaperclipStatus.ps1` | Show compose status and health without printing secrets. |
| `Backup-Paperclip.ps1` | Require a local fully encrypted BitLocker volume with protection on and a private destination ACL before a cold stop; archive data, write a SHA-256 sidecar, restart, and verify health plus bootstrap readiness. |
| `Restore-Paperclip.ps1` | Verify the sidecar and extract into a new isolated target; the optional permission helper uses only the cached pinned image, no network, a read-only container root, bounded resources, and one bind to that target. It never replaces live data. |
| `Test-PaperclipDeployment.ps1` | Offline static/integrity/backup/restore/secret/port self-test; optional compose config check when Docker is available. |
| `Test-PaperclipRecoveryPolicy.ps1` | Offline policy test with synthetic BitLocker responses and filesystem fixtures; it does not call Docker, WSL, the Paperclip service, or the network. |

## Defaults

- Root: `D:\NexLabs\Paperclip` when D: exists, otherwise `%LOCALAPPDATA%\NexLabs\Paperclip`.
- Data: `<root>\data`.
- Secrets: `<root>\secrets\paperclip.env`, owner-only ACL.
- Backups: `<root>\backups`.
- Port: `3100`, bound to `127.0.0.1` only.

Override the root with `-Root` or `NEXLABS_PAPERCLIP_ROOT`.

## Safety

- If Docker Desktop/WSL2 is absent, the scripts fail closed and do not install,
  enable Windows features, reboot or start a paid service.
- No `docker compose down -v`, volume removal, prune or force-recreate.
- No API keys, no Codex auth file copying, no agent/workflow activation.
- Cold backup rejects UNC paths, mapped network drives, the volume root, Windows system directories, reparse ancestors, destinations overlapping live data or secrets, and existing directories without a private owner-only ACL. It never enables BitLocker or changes an existing destination ACL to make it pass.
- `Backup-Paperclip.ps1` requires the operator to pass `-SecretRecoveryConfirmed` after separately confirming a protected recovery method for the secret configuration. It never archives `paperclip.env`; without that confirmation it stops before path or runtime checks.
- Docker environment overrides (`DOCKER_HOST`, `DOCKER_CONTEXT`, TLS and certificate overrides) are rejected. The active Docker endpoint must be a local Windows named pipe, and each engine command is pinned to that endpoint. Before a cold stop, the script verifies the Paperclip container uses the digest-pinned image and is `running|healthy`.
- Backup excludes exactly `.codex/tmp` and its descendants, retains similarly named paths such as `.codex/tmp-extra`, and fails before creating a ZIP when no eligible files remain. It rechecks the encrypted destination and ancestor ACL/reparse policy immediately before archive creation.
- If a start command fails after a stop attempt, the script still waits for health and reads health/bootstrap state. Any start, wait, health or bootstrap failure produces a nonzero result.
- Existing source and destination ancestors are checked from the local drive root down before file probes; mapped network drives and reparse points are rejected. Backup enumeration walks one directory level at a time and stops at any reparse point instead of recursing through it. This does not prevent a concurrent process running as the same Windows identity from racing path checks; that limitation remains documented and requires a trusted local operator and protected host ACLs.
- Backup and restore reject short 8.3 path aliases before Windows normalizes them, so an alternate spelling cannot bypass the protected-location checks.
- Restore requires absolute paths on fixed or removable local volumes, with no reparse points in existing ancestors. UNC, mapped network drives, relative and drive-relative inputs are rejected before reading or normalization.
- The archive contains data only. The Paperclip environment file is a separate dependency and its recovery remains unqualified; do not describe this archive alone as a complete recovery point.
- Restore rechecks encrypted-volume, ancestor ACL and reparse-point policy before creating the target, after setting its ACL, and after extraction. Permission-helper errors report `RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED` and exit nonzero. A successful stage means extraction and permission repair only. Database, vault, schema, credentials, service health, RPO, and RTO validation require a separately authorized recovery window.


## Additional offline recovery guards

Before a cold stop, the backup validates absolute local source and destination paths before Windows normalization, rejects every numeric 8.3 alias suffix, configures PAPERCLIP_DATA_DIR before the Compose lookup, and verifies the live container has one case-sensitive /paperclip bind whose source equals the data directory to be archived. It accepts a Windows absolute source or the canonical Docker Desktop mapping under /run/desktop/mnt/host/<drive>/; unknown source forms fail closed.

Every eligible file must report exactly one NTFS hard link using local handle metadata. Multiple links or unavailable metadata abort before ZIP creation, preventing a secret file linked into data under another name from entering the archive. Existing backup targets must be owned by the operator; untrusted owners on protected ancestors are rejected.

The offline recovery test prefers RUNNER_TEMP when available, falls back to the system temp path, and validates that path with the same 8.3 alias guard. Cleanup is anchored to that same selected base, including when RUNNER_TEMP differs from TEMP. All mount, path, temp-cleanup and hard-link regressions use synthetic metadata and fixtures; they do not call Docker, WSL, Paperclip, or the network.
