"""Comment- and string-aware Lean 4 migration scanner."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from lean_toolchain_diff.models import MigrationHit, MigrationRule
from lean_toolchain_diff.rules import filter_rules

DEFAULT_EXCLUDES: Tuple[str, ...] = (".lake", ".git")


def strip_lean_comments_and_strings(source: str) -> str:
    """Mask Lean 4 nested block comments, line comments, and string literals.

    Preserves exact line and column positions by replacing masked characters with spaces
    while retaining newline characters.
    """
    n = len(source)
    out: List[str] = []
    i = 0
    block_depth = 0
    in_line_comment = False
    in_string = False

    while i < n:
        ch = source[i]

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
            continue

        if block_depth > 0:
            if ch == "/" and i + 1 < n and source[i + 1] == "-":
                block_depth += 1
                out.extend([" ", " "])
                i += 2
                continue
            if ch == "-" and i + 1 < n and source[i + 1] == "/":
                block_depth -= 1
                out.extend([" ", " "])
                i += 2
                continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append(" ")
                nxt = source[i + 1]
                out.append("\n" if nxt == "\n" else " ")
                i += 2
                continue
            if ch == '"':
                in_string = False
                out.append(" ")
                i += 1
                continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if ch == "/" and i + 1 < n and source[i + 1] == "-":
            block_depth = 1
            out.extend([" ", " "])
            i += 2
            continue

        if ch == "-" and i + 1 < n and source[i + 1] == "-":
            in_line_comment = True
            out.extend([" ", " "])
            i += 2
            continue

        if ch == '"':
            in_string = True
            out.append(" ")
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _line_offsets(text: str) -> List[int]:
    offsets = [0]
    pos = text.find("\n")
    while pos != -1:
        offsets.append(pos + 1)
        pos = text.find("\n", pos + 1)
    return offsets


def _offset_to_line_col(offsets: Sequence[int], pos: int) -> Tuple[int, int]:
    lo = 0
    hi = len(offsets) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if offsets[mid] <= pos:
            lo = mid + 1
        else:
            hi = mid - 1
    line_idx = max(0, hi)
    return line_idx + 1, (pos - offsets[line_idx]) + 1


def scan_source_migrations(
    source: str,
    file_path: str,
    rules: Sequence[MigrationRule],
) -> List[MigrationHit]:
    """Scan a single Lean 4 source string against the active migration rules."""
    masked = strip_lean_comments_and_strings(source)
    raw_lines = source.splitlines()
    offsets = _line_offsets(source)
    hits: List[MigrationHit] = []

    for rule in rules:
        compiled = re.compile(rule.pattern)
        for match in compiled.finditer(masked):
            line_no, col_no = _offset_to_line_col(offsets, match.start())
            snippet = raw_lines[line_no - 1].strip() if 0 <= line_no - 1 < len(raw_lines) else ""
            hits.append(
                MigrationHit(
                    rule_id=rule.rule_id,
                    severity=rule.severity,
                    category=rule.category,
                    introduced_in=rule.introduced_str,
                    file=file_path,
                    line=line_no,
                    column=col_no,
                    old_symbol=rule.old_symbol,
                    replacement=rule.replacement,
                    guidance=rule.guidance,
                    snippet=snippet,
                )
            )

    hits.sort(key=lambda h: (h.file, h.line, h.column, h.rule_id))
    return hits


def scan_migrations(
    repo_path: Path,
    from_version: Optional[str] = None,
    to_version: Optional[str] = None,
) -> Tuple[List[MigrationHit], int, List[MigrationRule]]:
    """Scan a `.lean` file or directory tree for Lean 4 / Mathlib migration hits."""
    resolved = repo_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Path does not exist: {repo_path}")

    active_rules = filter_rules(from_version=from_version, to_version=to_version)
    files: List[Tuple[Path, str]] = []

    if resolved.is_file():
        files.append((resolved, resolved.name))
    else:
        for dirpath, dirnames, filenames in os.walk(resolved):
            dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_EXCLUDES)
            rel_dir = Path(dirpath).relative_to(resolved).as_posix()
            for fname in sorted(filenames):
                if not fname.endswith(".lean"):
                    continue
                rel_file = fname if rel_dir == "." else f"{rel_dir}/{fname}"
                files.append((Path(dirpath) / fname, rel_file))
        files.sort(key=lambda item: item[1])

    all_hits: List[MigrationHit] = []
    for abs_path, rel_posix in files:
        content = abs_path.read_text(encoding="utf-8", errors="replace")
        all_hits.extend(scan_source_migrations(content, rel_posix, active_rules))

    all_hits.sort(key=lambda h: (h.file, h.line, h.column, h.rule_id))
    return all_hits, len(files), active_rules
