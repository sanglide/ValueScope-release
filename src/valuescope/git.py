"""Read-only Git artifact collection."""

from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from .errors import RepositoryError
from .util import sha256_text

PROFILE_DOCUMENT_NAMES = {
    "README",
    "README.md",
    "README.rst",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "GOVERNANCE.md",
    "package.json",
    "pyproject.toml",
}


class GitRepository:
    """Resolve and read repository state without checking out a revision."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        inside = self.run("rev-parse", "--is-inside-work-tree", check=False)
        if inside != "true":
            raise RepositoryError(f"Not a Git worktree: {self.path}")

    def run(
        self,
        *args: str,
        check: bool = True,
        timeout: int = 180,
    ) -> str:
        """Run a read-only Git command and return standard output."""

        process = subprocess.run(
            ["git", "-C", str(self.path), *args],
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        if check and process.returncode != 0:
            detail = process.stderr.strip() or process.stdout.strip()
            raise RepositoryError(f"git {' '.join(args)} failed: {detail}")
        return process.stdout.strip()

    def resolve(self, revision: str) -> str:
        """Resolve a revision to a full commit SHA."""

        value = self.run("rev-parse", f"{revision}^{{commit}}")
        if len(value) != 40:
            raise RepositoryError(f"Could not resolve commit: {revision}")
        return value

    def first_parent(self, revision: str) -> str:
        """Return the authentic first parent of a commit."""

        return self.resolve(f"{revision}^1")

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        """Return whether one commit is an ancestor of another."""

        process = subprocess.run(
            ["git", "-C", str(self.path), "merge-base", "--is-ancestor", ancestor, descendant],
            check=False,
            capture_output=True,
            timeout=30,
        )
        return process.returncode == 0

    def commit_time(self, revision: str) -> str:
        """Return the committer timestamp in strict ISO format."""

        return self.run("show", "-s", "--format=%cI", revision)

    def commit_subject(self, revision: str) -> str:
        """Return the commit subject for audit output, not prompt generation."""

        return self.run("show", "-s", "--format=%s", revision)

    def changed_files(self, base: str, target: str) -> list[str]:
        """List paths changed between two revisions."""

        return [
            line
            for line in self.run(
                "diff", "--no-renames", "--name-only", base, target
            ).splitlines()
            if line
        ]

    def diff(self, base: str, target: str, max_chars: int) -> str:
        """Return an authentic unified diff within the configured size bound."""

        value = self.run("diff", "--no-renames", "--unified=3", base, target)
        if not value:
            raise RepositoryError(f"No diff between {base} and {target}")
        if len(value) > max_chars:
            raise RepositoryError(
                f"Diff has {len(value)} characters; configured maximum is {max_chars}"
            )
        return value

    def list_files(self, revision: str) -> list[str]:
        """List files visible at a revision."""

        return self.run("ls-tree", "-r", "--name-only", revision).splitlines()

    def file_at(self, revision: str, path: str, max_chars: int) -> str:
        """Read a text file at a revision and apply a visible truncation marker."""

        value = self.run("show", f"{revision}:{path}", check=False)
        if not value:
            return ""
        if len(value) <= max_chars:
            return value
        return value[:max_chars] + "\n[TRUNCATED BY VALUESCOPE]"

    def collect_documents(self, revision: str, max_chars: int) -> list[dict[str, object]]:
        """Collect stable, pre-change project documents with evidence IDs."""

        candidates: list[str] = []
        for path in self.list_files(revision):
            candidate = Path(path)
            if candidate.name not in PROFILE_DOCUMENT_NAMES:
                continue
            if len(candidate.parts) > 2:
                continue
            candidates.append(path)
        documents: list[dict[str, object]] = []
        remaining = max_chars
        for path in sorted(candidates):
            if remaining <= 0:
                break
            content = self.file_at(revision, path, remaining)
            if not content:
                continue
            evidence_id = f"DOC{len(documents) + 1:03d}"
            documents.append(
                {
                    "evidence_id": evidence_id,
                    "path": path,
                    "revision": revision,
                    "content": content,
                    "content_sha256": sha256_text(content),
                }
            )
            remaining -= len(content)
        if not documents:
            raise RepositoryError(f"No profile documents found at {revision}")
        return documents

    def collect_change(
        self,
        base: str,
        target: str,
        *,
        max_diff_chars: int,
        max_file_chars: int,
    ) -> tuple[dict[str, object], list[dict[str, object]]]:
        """Collect the diff and paired base/target file snapshots."""

        diff = self.diff(base, target, max_diff_chars)
        changed_files = self.changed_files(base, target)
        change = {
            "evidence_id": "CHG001",
            "base_revision": base,
            "target_revision": target,
            "changed_files": changed_files,
            "diff": diff,
            "diff_sha256": sha256_text(diff),
        }
        snapshots: list[dict[str, object]] = []
        per_file = max(1000, max_file_chars // max(1, len(changed_files)))
        for path in changed_files:
            per_side = max(500, per_file // 2)
            base_content = self.file_at(base, path, per_side)
            target_content = self.file_at(target, path, per_side)
            if not base_content and not target_content:
                continue
            snapshots.append(
                {
                    "evidence_id": f"FILE{len(snapshots) + 1:03d}",
                    "path": path,
                    "base_revision": base,
                    "target_revision": target,
                    "base_content": base_content,
                    "target_content": target_content,
                    "base_content_sha256": sha256_text(base_content),
                    "target_content_sha256": sha256_text(target_content),
                }
            )
        return change, snapshots

    def collect_history(
        self,
        base: str,
        changed_files: list[str],
        *,
        cutoff: str,
        limit: int,
    ) -> list[dict[str, object]]:
        """Collect pre-cutoff commits touching the changed files."""

        if not changed_files or limit <= 0:
            return []
        raw = self.run(
            "log",
            base,
            "--first-parent",
            f"--max-count={limit * 3}",
            "--format=%H%x1f%cI%x1f%s",
            "--",
            *changed_files,
        )
        cutoff_time = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
        records: list[dict[str, object]] = []
        for line in raw.splitlines():
            if not line or "\x1f" not in line:
                continue
            revision, observed_at, subject = line.split("\x1f", 2)
            observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if observed > cutoff_time:
                continue
            patch = self.run(
                "show",
                "--format=",
                "--no-renames",
                "--unified=1",
                revision,
                "--",
                *changed_files,
                check=False,
            )
            content = f"Subject: {subject}\nRevision: {revision}\nPatch:\n{patch[:6000]}"
            records.append(
                {
                    "evidence_id": f"HIST{len(records) + 1:03d}",
                    "evidence_type": "git_commit",
                    "revision": revision,
                    "observed_at": observed_at,
                    "content": content,
                    "content_sha256": sha256_text(content),
                }
            )
            if len(records) >= limit:
                break
        return records

