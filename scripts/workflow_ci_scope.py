"""Select when the NLE-WF Context Lock gate applies to a pull request."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_SHA_RE = re.compile(r"[0-9a-f]{40}")
_EXACT_CONTEXT_PATHS = frozenset({
    "docs/Architecture.md",
    "docs/Backlog.md",
    "docs/Checkpoint.md",
    "docs/Decisions-Ledger.md",
    "docs/Definition-of-Done.md",
    "docs/Requirements.md",
    "docs/Scope.md",
    "docs/Security.md",
    "docs/decisions-index.json",
    "locks/NLE-WF-WO-001-context-lock.json",
    "locks/source-lock.json",
    "registry/core.py",
    "scripts/validate_sources.py",
    "work-orders/NLE-WF-WO-001.md",
})
_CONTEXT_PREFIXES = ("security/", "sources/", "workflow/")


def requires_context_gate(changed_paths: list[str] | tuple[str, ...]) -> bool:
    """Return true only for paths governed by the NLE-WF Context Lock."""
    return any(
        path in _EXACT_CONTEXT_PATHS
        or any(path.startswith(prefix) for prefix in _CONTEXT_PREFIXES)
        for path in changed_paths
    )


def git_changed_paths(base: str, head: str, repo: Path = REPOSITORY_ROOT) -> list[str]:
    """Read the base-to-head file set; malformed input or Git errors fail closed."""
    if not _SHA_RE.fullmatch(base) or not _SHA_RE.fullmatch(head):
        raise ValueError("WORKFLOW_SCOPE_SHA_INVALID")
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--no-renames", "--name-only", "-z",
         base, head],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("WORKFLOW_SCOPE_GIT_DIFF_FAILED")
    try:
        return [item.decode("utf-8", errors="strict")
                for item in result.stdout.split(b"\0") if item]
    except UnicodeDecodeError as exc:
        raise RuntimeError("WORKFLOW_SCOPE_PATH_ENCODING_INVALID") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--github-output")
    args = parser.parse_args(argv)
    try:
        required = requires_context_gate(git_changed_paths(args.base, args.head))
        value = "true" if required else "false"
        if args.github_output:
            with Path(args.github_output).open("a", encoding="utf-8", newline="\n") as output:
                output.write(f"required={value}\n")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"WORKFLOW_SCOPE_SELECTION_FAILED:{exc}", file=sys.stderr)
        return 2
    print(f"WORKFLOW_CONTEXT_GATE_REQUIRED={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
