# Offline Skills Registry — NLE-SR-WO-001

From the repository root, using Python 3.10+ and no dependencies:

    python -m registry verify
    python -m registry build > registry-candidate.json
    python -m registry plan > provision-candidate.json
    python -m registry validate registry-candidate.json
    python -m registry validate provision-candidate.json

Use a UTF-8 shell redirect (PowerShell 7 or cmd.exe; Windows PowerShell 5.1 redirects as UTF-16, so use a suitable UTF-8 output method). Keep generated artifacts outside Git (for example an untracked/ignored path inside the repository). `validate` accepts only a repository-relative path; absolute paths, `..`, symlinks, junctions/reparse points and paths outside the repository are rejected. The JSON schemas specify document envelopes; the CLI verifies full exact content against the pinned source pack, including every nested field and hash. The compiler generates versioned specification manifests and per-agent locks on demand, not executable SKILL.md files. SPEC.md hash is distinct from a future qualified artifact hash. Third-party candidates are quarantined, not downloaded.

Dry-run intentions are not native Paperclip API payloads. No API, network, model calls, credential grants or writes are implemented. Reconcile the paused default Zeus before any future real provisioner can create the CEO; all 105 planned identities remain disabled and unqualified. Production adapter/model selection, skill artifacts, grants, live inventory, C12, authenticated recovery and approvals are subsequent gates.

## Owner-selected offline candidate

`python -m registry candidates --adapter <adapter-id> --model <model-id>` emits a local candidate for all 105 catalog identities. Both choices are required and are copied exactly; the compiler has no default LLM or provider fallback. This output is not a Paperclip API payload and cannot create or update runtime agents. Zeus is marked `RECONCILE_EXISTING`, not duplicated. Every desired state is paused with heartbeat, skills, grants, workflows and external effects disabled and additional spend set to USD 0. The candidate remains blocked on recovery acceptance in issue #12, runtime identity reconciliation, Paperclip API/version compatibility, adapter/model availability, board approval flow, least-privilege grants, C12 and explicit owner approval.

Validate a saved artifact with `python -m registry validate-candidate candidate.json --adapter <adapter-id> --model <model-id>`. The path is relative to the repository root. Supply the original adapter and model choices independently of the artifact. Successful validation prints `REGISTRY_CANDIDATE_OK`.

Run `python -m registry preview-candidates --adapter <adapter-id> --model <model-id>` to review the planned departments, roles, reporting lines and operations. The preview includes the SHA-256 of the matching candidate JSON.

Compare a synthetic inventory to the candidate from the repository root:

    python -m registry reconcile-candidates registry/fixtures/zeus-only.json --adapter example-adapter --model example-model

Replace both example choices with your own IDs. The example matches Zeus and lists 104 missing identities in catalog order. Each fixture row pairs a canonical ID with a unique label such as `fixture-1`. To rehearse a second pass, give each missing identity its own fixture label and run the command against that expanded JSON. A complete inventory yields an empty `missing` list. An absent Zeus, unknown identity or duplicate binding causes the command to fail. Matching covers identity only. The command reads local fixtures and prints a report.

## Paperclip import rehearsal

    python -m registry rehearse-import registry/fixtures/zeus-only.json --adapter codex_local --model fixture-model

Supply both values explicitly. This rehearsal checks the portability format of the pinned Paperclip release. It supports the inspected `claude_local`, `codex_local`, `gemini_local` and `opencode_local` model fields. The report contains the portable file set for the missing agents, with existing managers referenced by fixture labels. A complete fixture produces zero files. The report records the required skip and pause settings and the native `tasks:assign` grant that needs review before real provisioning. Model availability, grants and actual agent states require runtime verification. Keep the output local as a synthetic test artifact.

Run the service contract test with Node 26 and the exact release files at commit `c0f132898d2a2677312d8c72096187b27a3d9a38`. Use the files `server/src/services/company-portability.ts`, `packages/shared/src/agent-url-key.ts` and `server/src/services/portable-path.ts` from the [Paperclip release source](https://github.com/paperclipai/paperclip/tree/c0f132898d2a2677312d8c72096187b27a3d9a38). Set the three source paths below to local copies.

```powershell
py -3.12 -m registry rehearse-import registry/fixtures/zeus-only.json --adapter codex_local --model fixture-model > report.json
py -3.12 -m registry preview-candidates --adapter codex_local --model fixture-model > preview.json
$test = (Resolve-Path tests/paperclip_import_contract.mjs).Path
$paths = @($serviceFile, $urlKeyFile, $portablePathFile, "report.json", "preview.json")
$paths = $paths | ForEach-Object { (Resolve-Path -LiteralPath $_).Path }
$reads = @($test) + $paths | ForEach-Object { "--allow-fs-read=$_" }
node --permission --disallow-code-generation-from-strings @reads $test @paths
```

The test runs the pinned preview and import logic with an in-memory company, agent, membership and grant store. Its result reports the requested state at the hiring boundary, repetition and implicit grants. Keep the downloaded sources and the generated JSON out of Git.

## Setup draft rehearsal

    python -m registry rehearse-setup registry/fixtures/zeus-only.json --adapter codex_local --model fixture-model

The report assigns stable synthetic IDs and orders managers before their reports. It keeps Zeus linked and prepares 104 setup drafts for a synthetic local environment. Choose an inspected adapter and model ID explicitly. The fixed release retains a setup draft in pause for a local environment that requires no plugin preparation. A retry can return the existing draft, so its model and other settings need read-back before accepting the result. [Pinned setup route](https://github.com/paperclipai/paperclip/blob/c0f132898d2a2677312d8c72096187b27a3d9a38/server/src/routes/agents.ts#L4831)

## Setup batch preview

    python -m registry preview-setup-batch registry/fixtures/paperclip-setup-inventory.json --adapter codex_local --model fixture-model --limit 3

The example inventory uses fictional IDs. Supply a sanitized projection from the selected Paperclip company to review a future batch. Use canonical catalog IDs paired with the observed runtime UUIDs, paused status and reporting UUIDs. Include Zeus, the pinned Paperclip identity and the local environment with no plugin preparation. Use a null environment ID only for implicit local execution without a plugin environment. Supply the adapter, model and batch size explicitly.

The preview keeps existing bindings, shows managers before their reports and gives missing agents stable setup UUIDs scoped to the company. Run it again with a fresh inventory after a confirmed batch to preview the next absent identities. The result binds the input and catalog candidate by SHA-256 and reports the requested selection. It contains preview metadata only and keeps application disabled. Live state, effective permissions and model availability require separate evidence.
