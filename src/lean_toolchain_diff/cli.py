"""Command-line interface for lean-toolchain-diff."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from lean_toolchain_diff import __version__
from lean_toolchain_diff.diff import check_pair, compute_diff
from lean_toolchain_diff.reporters import (
    format_diff_json,
    format_diff_markdown,
    format_diff_text,
    format_migrations_json,
    format_migrations_markdown,
    format_migrations_text,
    format_pair_json,
    format_pair_markdown,
    format_pair_text,
)
from lean_toolchain_diff.scan import scan_migrations


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lean-toolchain-diff",
        description="Diff Lean 4 toolchains and Lake manifests, estimate rebuild impact, and scan for upgrade migrations.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # diff
    diff_parser = subparsers.add_parser(
        "diff",
        help="Compare two Lean project directories, lean-toolchain files, or lake-manifest.json files.",
    )
    diff_parser.add_argument("old_path", help="Old directory, lean-toolchain, or lake-manifest.json.")
    diff_parser.add_argument("new_path", help="New directory, lean-toolchain, or lake-manifest.json.")
    diff_parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )
    diff_parser.add_argument(
        "--fail-on-toolchain-bump",
        action="store_true",
        help="Exit with code 1 if the Lean toolchain changed.",
    )
    diff_parser.add_argument(
        "--fail-on-downgrade",
        action="store_true",
        help="Exit with code 1 if the Lean toolchain was downgraded.",
    )
    diff_parser.add_argument(
        "--fail-on-removed",
        action="store_true",
        help="Exit with code 1 if any Lake manifest package was removed.",
    )

    # scan-migrations
    mig_parser = subparsers.add_parser(
        "scan-migrations",
        help="Scan Lean 4 source files against curated Lean 4 / Mathlib migration rules.",
    )
    mig_parser.add_argument("repo_path", help="Path to a .lean file or repository directory.")
    mig_parser.add_argument(
        "--from-version",
        default=None,
        help="Starting Lean version (e.g. 4.33.0 or v4.33.0); filters rules introduced after this version.",
    )
    mig_parser.add_argument(
        "--to-version",
        default=None,
        help="Target Lean version (e.g. 4.36.0 or v4.36.0); filters rules introduced up to this version.",
    )
    mig_parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )

    # check-pair
    pair_parser = subparsers.add_parser(
        "check-pair",
        help="Validate a lean-toolchain and lake-manifest.json pair for schema and pinning issues.",
    )
    pair_parser.add_argument("toolchain_path", help="Path to lean-toolchain file.")
    pair_parser.add_argument("manifest_path", help="Path to lake-manifest.json file.")
    pair_parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )

    return parser


def _cmd_diff(args: argparse.Namespace) -> int:
    report = compute_diff(Path(args.old_path), Path(args.new_path))

    if args.format == "text":
        print(format_diff_text(report))
    elif args.format == "json":
        print(format_diff_json(report))
    elif args.format == "markdown":
        print(format_diff_markdown(report))
    else:
        raise ValueError(f"Unsupported format: {args.format}")

    failed = False
    if args.fail_on_toolchain_bump and report.toolchain.changed:
        failed = True
    if args.fail_on_downgrade and report.toolchain.direction == "downgrade":
        failed = True
    if args.fail_on_removed and report.removed_count > 0:
        failed = True
    return 1 if failed else 0


def _cmd_scan_migrations(args: argparse.Namespace) -> int:
    hits, files_scanned, active_rules = scan_migrations(
        Path(args.repo_path),
        from_version=args.from_version,
        to_version=args.to_version,
    )

    if args.format == "text":
        print(format_migrations_text(hits, files_scanned, active_rules))
    elif args.format == "json":
        print(
            format_migrations_json(
                hits,
                files_scanned,
                active_rules,
                from_version=args.from_version,
                to_version=args.to_version,
            )
        )
    elif args.format == "markdown":
        print(format_migrations_markdown(hits, files_scanned, active_rules))
    else:
        raise ValueError(f"Unsupported format: {args.format}")

    return 0


def _cmd_check_pair(args: argparse.Namespace) -> int:
    report = check_pair(Path(args.toolchain_path), Path(args.manifest_path))

    if args.format == "text":
        print(format_pair_text(report))
    elif args.format == "json":
        print(format_pair_json(report))
    elif args.format == "markdown":
        print(format_pair_markdown(report))
    else:
        raise ValueError(f"Unsupported format: {args.format}")

    return 0 if report.valid else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "scan-migrations":
            return _cmd_scan_migrations(args)
        if args.command == "check-pair":
            return _cmd_check_pair(args)
        parser.error(f"Unknown command: {args.command}")
        return 2
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
