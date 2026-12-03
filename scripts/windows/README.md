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
- Cold backup rejects UNC paths, the volume root, Windows system directories, reparse ancestors, destinations overlapping live data or secrets, and existing directories without a private owner-only ACL. It never enables BitLocker or changes an existing destination ACL to make it pass.
- The archive contains data only. The Paperclip environment file is a separate dependency and its recovery remains unqualified; do not describe this archive alone as a complete recovery point.
- Restore checks that the destination volume is fully encrypted with BitLocker protection on before extraction. A staged restore means extraction and permission repair only. Database, vault, schema, credentials, service health, RPO, and RTO validation require a separately authorized recovery window.
