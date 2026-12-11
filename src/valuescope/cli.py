"""Command-line interface for the release pipeline."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

from .config import load_config
from .errors import ValueScopeError
from .llm import AuditLog, OpenAICompatibleLLM
from .pipeline import ScanRequest, ValueScopePipeline
from .projects import load_manifest, prepare_projects
from .prompts import PromptCatalog
from .util import canonical_json, read_json, write_json

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = Path(__file__).resolve().parent


def _default_config(name: str) -> Path:
    """Resolve configuration in an installed wheel or an editable checkout."""

    packaged = PACKAGE_ROOT / "configs" / name
    if packaged.exists():
        return packaged
    return PROJECT_ROOT / "configs" / name


def build_parser() -> argparse.ArgumentParser:
    """Build the public CLI parser."""

    parser = argparse.ArgumentParser(
        prog="valuescope",
        description="Project-aware, evidence-verified software value-risk discovery.",
    )
    parser.add_argument(
        "--models",
        type=Path,
        default=_default_config("models.yaml"),
        help="Provider, model, and role configuration.",
    )
    parser.add_argument(
        "--pipeline",
        type=Path,
        default=_default_config("pipeline.yaml"),
        help="Pipeline limits, thresholds, history, and memory configuration.",
    )
    parser.add_argument(
        "--prompts",
        type=Path,
        default=_default_config("prompts.yaml"),
        help="Central prompt configuration.",
    )
    parser.add_argument(
        "--taxonomy",
        type=Path,
        default=_default_config("taxonomy.yaml"),
        help="Value taxonomy configuration.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path.cwd() / ".env",
        help="Ignored environment file containing provider tokens.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser("scan", help="Analyze one authentic Git commit.")
    scan.add_argument("--repo", type=Path, required=True)
    scan.add_argument("--repository", required=True, help="Repository in owner/name form.")
    scan.add_argument("--target", required=True)
    scan.add_argument("--base")
    scan.add_argument("--output", type=Path, required=True)
    scan.add_argument("--audit-output", type=Path)
    scan.add_argument("--no-profile-cache", action="store_true")

    check = subparsers.add_parser(
        "config-check", help="Validate configuration without exposing token values."
    )
    check.add_argument(
        "--require-tokens",
        action="store_true",
        help="Fail if a role's provider token environment variable is missing.",
    )

    assertion = subparsers.add_parser(
        "assert-candidate", help="Assert semantic terms in at least one issue candidate."
    )
    assertion.add_argument("--result", type=Path, required=True)
    assertion.add_argument("--contains", action="append", required=True)

    projects = subparsers.add_parser("projects", help="Inspect or prepare a project list.")
    project_subparsers = projects.add_subparsers(dest="projects_command", required=True)
    project_list = project_subparsers.add_parser("list", help="List manifest projects.")
    project_list.add_argument("--manifest", type=Path, required=True)
    project_prepare = project_subparsers.add_parser(
        "prepare", help="Clone missing repositories and optionally fetch existing clones."
    )
    project_prepare.add_argument("--manifest", type=Path, required=True)
    project_prepare.add_argument("--root", type=Path, required=True)
    project_prepare.add_argument("--update", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one CLI command and map expected failures to exit code 2."""

    args = build_parser().parse_args(argv)
    try:
        if args.command == "assert-candidate":
            return _assert_candidate(args.result, args.contains)
        if args.command == "projects":
            return _projects(args)
        if args.env_file.exists():
            load_dotenv(args.env_file, override=False)
        config = load_config(args.models, args.pipeline)
        prompts = PromptCatalog(args.prompts, args.taxonomy)
        if args.command == "config-check":
            return _config_check(config, args.require_tokens)
        if args.command == "scan":
            return _scan(args, config, prompts)
        raise ValueScopeError(f"Unsupported command: {args.command}")
    except (ValueScopeError, OSError, ValueError) as exc:
        print(f"valuescope: {exc}", file=sys.stderr)
        return 2


def _scan(args: argparse.Namespace, config, prompts: PromptCatalog) -> int:
    audit_path = args.audit_output or args.output.with_suffix(".audit.json")
    audit = AuditLog(
        audit_path,
        include_prompts=config.output.include_model_prompts,
        include_raw_responses=config.output.include_raw_model_responses,
    )
    llm = OpenAICompatibleLLM(config, audit)
    cache_root = None
    if args.no_profile_cache:
        cache_root = args.output.parent / ".disabled-profile-cache"
        config = replace(
            config,
            memory=replace(config.memory, profile_cache_enabled=False),
        )
    pipeline = ValueScopePipeline(
        config=config,
        prompts=prompts,
        llm=llm,
        cache_root=cache_root,
    )
    result = pipeline.scan(
        ScanRequest(
            repository=args.repository,
            repo_path=args.repo,
            target_revision=args.target,
            base_revision=args.base,
        )
    )
    write_json(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output.resolve()),
                "audit": str(audit_path.resolve()),
                "hypotheses": len(result["hypotheses"]),
                "confirmed": sum(
                    item["status"] == "confirmed"
                    for item in result["evidence_assessments"]
                ),
                "issue_candidates": len(result["issue_candidates"]),
            },
            ensure_ascii=True,
        )
    )
    return 0


def _config_check(config, require_tokens: bool) -> int:
    roles: dict[str, dict[str, object]] = {}
    missing: list[str] = []
    for role, model_key in config.roles.items():
        model = config.models[model_key]
        provider = config.providers[model.provider]
        configured = bool(os.getenv(provider.api_key_env))
        roles[role] = {
            "model": model.model_name,
            "provider": provider.name,
            "api_key_env": provider.api_key_env,
            "token_present": configured,
        }
        if not configured:
            missing.append(provider.api_key_env)
    print(json.dumps({"valid": True, "roles": roles}, ensure_ascii=True, indent=2))
    if require_tokens and missing:
        raise ValueScopeError(
            "Missing required token environment variables: " + ", ".join(sorted(set(missing)))
        )
    return 0


def _assert_candidate(path: Path, terms: list[str]) -> int:
    result = read_json(path)
    candidates = result.get("issue_candidates")
    if not isinstance(candidates, list):
        raise ValueScopeError("Result has no issue_candidates list")
    lowered_terms = [term.lower() for term in terms]
    for candidate in candidates:
        text = canonical_json(candidate).lower()
        if all(term in text for term in lowered_terms):
            print(
                json.dumps(
                    {
                        "matched": True,
                        "hypothesis_id": candidate.get("hypothesis_id"),
                        "title": candidate.get("title"),
                    },
                    ensure_ascii=True,
                )
            )
            return 0
    raise ValueScopeError(
        "No issue candidate contains all required terms: " + ", ".join(terms)
    )


def _projects(args: argparse.Namespace) -> int:
    projects = load_manifest(args.manifest)
    if args.projects_command == "list":
        print(
            json.dumps(
                [
                    {
                        "repository": item.repository,
                        "branch": item.branch,
                        "slug": item.slug,
                    }
                    for item in projects
                ],
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0
    if args.projects_command == "prepare":
        print(
            json.dumps(
                prepare_projects(projects, args.root, update=args.update),
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0
    raise ValueScopeError(f"Unsupported projects command: {args.projects_command}")


if __name__ == "__main__":
    raise SystemExit(main())

