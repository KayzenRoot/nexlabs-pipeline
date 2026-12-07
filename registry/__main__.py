"""CLI emits deterministic local JSON or validates a saved dry-run artifact."""
import argparse
import sys
from pathlib import Path

from .core import ROOT, build, canonical_bytes, provision_plan, read_json, safe_path, verify_document
from .import_rehearsal import compile_import_rehearsal
from .paperclip_provision import compile_candidates, preview_candidates, validate_candidate
from .reconcile import reconcile_candidates
from .setup_batch_preview import preview_setup_batch
from .setup_rehearsal import compile_setup_rehearsal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="validate source pack and compile both documents")
    commands.add_parser("build", help="emit candidate registry and agent locks")
    commands.add_parser("plan", help="emit disabled, offline provision intentions")
    candidates = commands.add_parser(
        "candidates", help="emit paused offline candidates using explicit model selection")
    candidates.add_argument("--adapter", required=True,
                            help="owner-selected runtime adapter ID; no default")
    candidates.add_argument("--model", required=True,
                            help="owner-selected model ID; no default")
    preview = commands.add_parser("preview-candidates", help="show planned agents and reporting lines")
    preview.add_argument("--adapter", required=True, help="owner-selected adapter ID")
    preview.add_argument("--model", required=True, help="owner-selected model ID")
    reconcile = commands.add_parser("reconcile-candidates", help="compare a synthetic inventory with the catalog")
    reconcile.add_argument("inventory", type=Path, help="repository-relative synthetic inventory JSON")
    reconcile.add_argument("--adapter", required=True, help="owner-selected adapter ID")
    reconcile.add_argument("--model", required=True, help="owner-selected model ID")
    rehearsal = commands.add_parser(
        "rehearse-import", help="emit a synthetic fixture for the pinned Paperclip import format")
    rehearsal.add_argument("inventory", type=Path, help="repository-relative synthetic inventory JSON")
    rehearsal.add_argument("--adapter", required=True, help="owner-selected adapter ID")
    rehearsal.add_argument("--model", required=True, help="owner-selected model ID")
    setup = commands.add_parser(
        "rehearse-setup", help="plan setup drafts for a synthetic Paperclip company")
    setup.add_argument("inventory", type=Path, help="repository-relative synthetic inventory JSON")
    setup.add_argument("--adapter", required=True, help="owner-selected adapter ID")
    setup.add_argument("--model", required=True, help="owner-selected model ID")
    batch = commands.add_parser("preview-setup-batch", help="preview a bounded setup batch offline")
    batch.add_argument("inventory", type=Path, help="repository-relative sanitized inventory JSON")
    batch.add_argument("--adapter", required=True, help="owner-selected adapter ID")
    batch.add_argument("--model", required=True, help="owner-selected model ID")
    batch.add_argument("--limit", required=True, type=int, help="maximum missing drafts in the batch")
    saved_candidate = commands.add_parser(
        "validate-candidate", help="verify a saved paused agent candidate offline")
    saved_candidate.add_argument("document", type=Path,
                                 help="repository-relative path to the candidate JSON")
    saved_candidate.add_argument("--adapter", required=True, help="expected adapter ID")
    saved_candidate.add_argument("--model", required=True, help="expected model ID")
    validate = commands.add_parser("validate", help="verify a previously emitted JSON")
    validate.add_argument("document", type=Path,
                          help="repository-relative path to a JSON artifact")
    args = parser.parse_args()
    try:
        if args.command == "verify":
            bundle = build()
            plan = provision_plan(bundle=bundle)
            print("REGISTRY_OK agents=%d packages=%d assignments=%d intents=%d runtime_writes=0"
                  % (bundle["summary"]["agents"], bundle["summary"]["packages"],
                     bundle["summary"]["assignments"], len(plan["agent_intents"])))
        elif args.command == "validate":
            document_path = safe_path(ROOT, args.document.as_posix())
            verify_document(read_json(document_path, ROOT))
            print("REGISTRY_DOCUMENT_OK")
        elif args.command == "validate-candidate":
            document_path = safe_path(ROOT, args.document.as_posix())
            validate_candidate(read_json(document_path, ROOT), args.adapter, args.model)
            print("REGISTRY_CANDIDATE_OK")
        elif args.command == "preview-candidates":
            sys.stdout.buffer.write(canonical_bytes(preview_candidates(args.adapter, args.model)))
        elif args.command == "reconcile-candidates":
            inventory = read_json(safe_path(ROOT, args.inventory.as_posix()), ROOT)
            report = reconcile_candidates(inventory, args.adapter, args.model)
            sys.stdout.buffer.write(canonical_bytes(report))
        elif args.command == "rehearse-import":
            inventory = read_json(safe_path(ROOT, args.inventory.as_posix()), ROOT)
            report = compile_import_rehearsal(inventory, args.adapter, args.model)
            sys.stdout.buffer.write(canonical_bytes(report))
        elif args.command == "rehearse-setup":
            inventory = read_json(safe_path(ROOT, args.inventory.as_posix()), ROOT)
            report = compile_setup_rehearsal(inventory, args.adapter, args.model)
            sys.stdout.buffer.write(canonical_bytes(report))
        elif args.command == "preview-setup-batch":
            inventory = read_json(safe_path(ROOT, args.inventory.as_posix()), ROOT)
            report = preview_setup_batch(inventory, args.adapter, args.model, args.limit)
            sys.stdout.buffer.write(canonical_bytes(report))
        elif args.command == "candidates":
            document = compile_candidates(args.adapter, args.model)
            validate_candidate(document, args.adapter, args.model)
            sys.stdout.buffer.write(canonical_bytes(document))
        else:
            document = build() if args.command == "build" else provision_plan()
            sys.stdout.buffer.write(canonical_bytes(document))
    except (OSError, ValueError, KeyError, TypeError, AssertionError, RecursionError) as exc:
        # Do not print arbitrary input, paths or exception details from candidate files.
        print("REGISTRY_REJECTED " + type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
