"""Output formatters (text, JSON, Markdown) for lean-toolchain-diff."""

from __future__ import annotations

import json
from typing import Dict, List, Optional, Sequence

from lean_toolchain_diff import __version__
from lean_toolchain_diff.models import (
    DiffReport,
    MigrationHit,
    MigrationRule,
    PairCheckReport,
)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _short_rev(rev: Optional[str]) -> str:
    if not rev:
        return "-"
    return rev[:10] if len(rev) > 10 else rev


# ---------------------------------------------------------------------------
# Diff formatters
# ---------------------------------------------------------------------------


def format_diff_text(report: DiffReport) -> str:
    lines: List[str] = [
        f"Diff: {report.old_path} -> {report.new_path}",
        f"Rebuild impact: {report.impact} ({report.impact_reason})",
    ]

    tc = report.toolchain
    old_tc = tc.old.raw if tc.old else "(none)"
    new_tc = tc.new.raw if tc.new else "(none)"
    if tc.changed:
        lines.append(
            f"Toolchain: {old_tc} -> {new_tc} "
            f"[{tc.direction}, bump={tc.bump_kind}]"
        )
    else:
        lines.append(f"Toolchain: unchanged ({old_tc})")

    for warn in tc.warnings:
        lines.append(f"  [WARNING] {warn}")

    if report.old_manifest_version or report.new_manifest_version:
        lines.append(
            f"Manifest version: {report.old_manifest_version or '(none)'} -> "
            f"{report.new_manifest_version or '(none)'}"
        )

    if not report.packages:
        lines.append("Packages: no changes.")
        return "\n".join(lines)

    lines.append(
        f"Packages changed: {len(report.packages)} "
        f"(+{report.added_count} added, -{report.removed_count} removed, ~{report.updated_count} updated)"
    )
    for pkg in report.packages:
        if pkg.status == "added" and pkg.new:
            lines.append(f"  [+] {pkg.name}: rev={_short_rev(pkg.new.rev)} inputRev={pkg.new.input_rev or '-'}")
        elif pkg.status == "removed" and pkg.old:
            lines.append(f"  [-] {pkg.name}: rev={_short_rev(pkg.old.rev)} inputRev={pkg.old.input_rev or '-'}")
        elif pkg.status == "updated" and pkg.old and pkg.new:
            fields = ", ".join(pkg.changed_fields)
            lines.append(
                f"  [~] {pkg.name} ({fields}): "
                f"{_short_rev(pkg.old.rev)} -> {_short_rev(pkg.new.rev)}"
            )
    return "\n".join(lines)


def format_diff_json(report: DiffReport) -> str:
    payload = {
        "tool": "lean-toolchain-diff",
        "version": __version__,
        "diff": report.to_dict(),
    }
    return json.dumps(payload, indent=2)


def format_diff_markdown(report: DiffReport) -> str:
    tc = report.toolchain
    old_tc = f"`{tc.old.raw}`" if tc.old else "*(none)*"
    new_tc = f"`{tc.new.raw}`" if tc.new else "*(none)*"

    lines: List[str] = [
        "## lean-toolchain-diff Report",
        "",
        f"- **Toolchain:** {old_tc} -> {new_tc} ({tc.direction}, bump: `{tc.bump_kind}`)",
        f"- **Rebuild impact:** `{report.impact}` — {report.impact_reason}",
        (
            f"- **Packages changed:** {len(report.packages)} "
            f"(+{report.added_count} / -{report.removed_count} / ~{report.updated_count})"
        ),
    ]
    for warn in tc.warnings:
        lines.append(f"- **Warning:** {warn}")
    lines.append("")

    if not report.packages:
        lines.append("No package changes detected.")
        return "\n".join(lines)

    lines.append("| Package | Change | Fields | Old Rev | New Rev |")
    lines.append("| :--- | :--- | :--- | :--- | :--- |")
    for pkg in report.packages:
        old_rev = f"`{_short_rev(pkg.old.rev)}`" if pkg.old and pkg.old.rev else "-"
        new_rev = f"`{_short_rev(pkg.new.rev)}`" if pkg.new and pkg.new.rev else "-"
        fields = ", ".join(f"`{f}`" for f in pkg.changed_fields) if pkg.changed_fields else "-"
        lines.append(
            f"| `{_md_escape(pkg.name)}` | {pkg.status} | {fields} | {old_rev} | {new_rev} |"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Migration scan formatters
# ---------------------------------------------------------------------------


def format_migrations_text(
    hits: Sequence[MigrationHit],
    files_scanned: int,
    active_rules: Sequence[MigrationRule],
) -> str:
    lines: List[str] = []
    for h in hits:
        lines.append(
            f"{h.file}:{h.line}:{h.column}: [{h.severity.upper()}] {h.rule_id} ({h.introduced_in}): "
            f"{h.old_symbol} -> {h.replacement}"
        )
        lines.append(f"    {h.guidance}")
        if h.snippet:
            lines.append(f"    > {h.snippet}")

    if hits:
        lines.append("")
    lines.append(
        f"Scanned {files_scanned} Lean file(s) with {len(active_rules)} rule(s): "
        f"{len(hits)} migration hit(s)"
    )
    return "\n".join(lines)


def format_migrations_json(
    hits: Sequence[MigrationHit],
    files_scanned: int,
    active_rules: Sequence[MigrationRule],
    from_version: Optional[str] = None,
    to_version: Optional[str] = None,
) -> str:
    payload: Dict[str, object] = {
        "tool": "lean-toolchain-diff",
        "version": __version__,
        "window": {"from": from_version, "to": to_version},
        "summary": {
            "files_scanned": files_scanned,
            "rules_applied": len(active_rules),
            "hits": len(hits),
        },
        "hits": [h.to_dict() for h in hits],
    }
    return json.dumps(payload, indent=2)


def format_migrations_markdown(
    hits: Sequence[MigrationHit],
    files_scanned: int,
    active_rules: Sequence[MigrationRule],
) -> str:
    lines: List[str] = [
        "## lean-toolchain-diff Migration Scan",
        "",
        (
            f"- **Files scanned:** {files_scanned}  "
            f"| **Rules applied:** {len(active_rules)}  "
            f"| **Migration hits:** {len(hits)}"
        ),
        "",
    ]
    if not hits:
        lines.append("No migration hits detected.")
        return "\n".join(lines)

    lines.append("| Rule | Since | Location | Old -> Replacement | Guidance |")
    lines.append("| :--- | :--- | :--- | :--- | :--- |")
    for h in hits:
        loc = f"`{_md_escape(h.file)}:{h.line}:{h.column}`"
        change = f"`{_md_escape(h.old_symbol)}` -> `{_md_escape(h.replacement)}`"
        lines.append(
            f"| `{h.rule_id}` ({h.severity}) | `{h.introduced_in}` | {loc} | {change} | {_md_escape(h.guidance)} |"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Pair check formatters
# ---------------------------------------------------------------------------


def format_pair_text(report: PairCheckReport) -> str:
    lines: List[str] = [
        f"Toolchain: {report.toolchain_path}",
        f"Manifest:  {report.manifest_path}",
        f"Status: {'PASS' if report.valid else 'FAIL'} "
        f"({len(report.errors)} error(s), {len(report.warnings)} warning(s), {report.package_count} package(s))",
    ]
    for issue in report.issues:
        lines.append(f"  [{issue.severity.upper()}] ({issue.source}:{issue.field}) {issue.message}")
    return "\n".join(lines)


def format_pair_json(report: PairCheckReport) -> str:
    payload = {
        "tool": "lean-toolchain-diff",
        "version": __version__,
        "status": "pass" if report.valid else "fail",
        "report": report.to_dict(),
    }
    return json.dumps(payload, indent=2)


def format_pair_markdown(report: PairCheckReport) -> str:
    lines: List[str] = [
        "## lean-toolchain-diff Pair Check",
        "",
        f"- **Status:** {'PASS' if report.valid else 'FAIL'}",
        f"- **Toolchain:** `{_md_escape(report.toolchain.raw)}`" if report.toolchain else "- **Toolchain:** *(invalid/missing)*",
        f"- **Manifest version:** `{report.manifest_version}`" if report.manifest_version else "- **Manifest version:** *(missing)*",
        f"- **Packages:** {report.package_count}",
        "",
    ]
    if not report.issues:
        lines.append("All toolchain and manifest checks passed.")
        return "\n".join(lines)

    lines.append("| Severity | Source | Field | Message |")
    lines.append("| :--- | :--- | :--- | :--- |")
    for issue in report.issues:
        lines.append(
            f"| {issue.severity} | {issue.source} | `{_md_escape(issue.field)}` | {_md_escape(issue.message)} |"
        )
    return "\n".join(lines)
