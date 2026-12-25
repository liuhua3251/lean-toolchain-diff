"""Data models and version parsing for lean-toolchain-diff."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

_SEMVER_RE = re.compile(
    r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?:-rc(?P<rc>\d+))?$"
)
_NIGHTLY_RE = re.compile(r"^nightly-(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})$")


@dataclass(frozen=True)
class ToolchainVersion:
    """Parsed representation of a `lean-toolchain` version string."""

    raw: str
    origin: str
    tag: str
    channel: str  # "stable", "rc", "nightly", "custom"
    major: Optional[int] = None
    minor: Optional[int] = None
    patch: Optional[int] = None
    rc: Optional[int] = None
    nightly_date: Optional[str] = None

    @property
    def is_semver(self) -> bool:
        return self.major is not None and self.minor is not None and self.patch is not None

    @property
    def semver_tuple(self) -> Optional[Tuple[int, int, int]]:
        if self.major is None or self.minor is None or self.patch is None:
            return None
        return (self.major, self.minor, self.patch)

    @property
    def sort_key(self) -> Optional[Tuple[int, int, int, int, int]]:
        """Comparable tuple where stable (rc=None) sorts after any rc of the same patch."""
        if not self.is_semver:
            return None
        assert self.major is not None and self.minor is not None and self.patch is not None
        is_stable = 1 if self.rc is None else 0
        rc_num = self.rc if self.rc is not None else 0
        return (self.major, self.minor, self.patch, is_stable, rc_num)

    def to_dict(self) -> Dict[str, object]:
        return {
            "raw": self.raw,
            "origin": self.origin,
            "tag": self.tag,
            "channel": self.channel,
            "major": self.major,
            "minor": self.minor,
            "patch": self.patch,
            "rc": self.rc,
            "nightly_date": self.nightly_date,
        }


def parse_toolchain(raw: str) -> ToolchainVersion:
    """Parse a Lean 4 toolchain string such as `leanprover/lean4:v4.34.0-rc2`."""
    cleaned = raw.strip()
    if ":" in cleaned:
        origin, tag = cleaned.split(":", 1)
        origin = origin.strip()
        tag = tag.strip()
    else:
        origin = ""
        tag = cleaned

    m_sem = _SEMVER_RE.match(tag)
    if m_sem:
        rc_val = int(m_sem.group("rc")) if m_sem.group("rc") is not None else None
        channel = "rc" if rc_val is not None else "stable"
        return ToolchainVersion(
            raw=cleaned,
            origin=origin,
            tag=tag,
            channel=channel,
            major=int(m_sem.group("major")),
            minor=int(m_sem.group("minor")),
            patch=int(m_sem.group("patch")),
            rc=rc_val,
        )

    m_night = _NIGHTLY_RE.match(tag)
    if m_night:
        nightly_date = f"{m_night.group('year')}-{m_night.group('month')}-{m_night.group('day')}"
        return ToolchainVersion(
            raw=cleaned,
            origin=origin,
            tag=tag,
            channel="nightly",
            nightly_date=nightly_date,
        )

    return ToolchainVersion(
        raw=cleaned,
        origin=origin,
        tag=tag,
        channel="custom",
    )


def parse_semver_short(version_str: str) -> Tuple[int, int, int]:
    """Parse a version string like `4.34`, `v4.34.0`, or `leanprover/lean4:v4.34.0-rc1`."""
    cleaned = version_str.strip()
    if ":" in cleaned:
        cleaned = cleaned.split(":", 1)[1].strip()
    if cleaned.startswith("v"):
        cleaned = cleaned[1:]
    if "-" in cleaned:
        cleaned = cleaned.split("-", 1)[0]
    parts = cleaned.split(".")
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return (int(parts[0]), int(parts[1]), 0)
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return (int(parts[0]), int(parts[1]), int(parts[2]))
    raise ValueError(f"Invalid Lean version string: {version_str!r}")


@dataclass(frozen=True)
class PackageEntry:
    """Normalized package record from a `lake-manifest.json` (v7/v8/v9/v10)."""

    name: str
    pkg_type: str
    url: Optional[str]
    rev: Optional[str]
    input_rev: Optional[str]
    inherited: bool
    sub_dir: Optional[str] = None
    local_dir: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "type": self.pkg_type,
            "url": self.url,
            "rev": self.rev,
            "inputRev": self.input_rev,
            "inherited": self.inherited,
            "subDir": self.sub_dir,
            "dir": self.local_dir,
        }


@dataclass(frozen=True)
class ManifestData:
    """Normalized `lake-manifest.json` content."""

    version: Optional[str]
    packages_dir: Optional[str]
    lake_dir: Optional[str]
    packages: Tuple[PackageEntry, ...]


@dataclass(frozen=True)
class ToolchainDiff:
    """Comparison result between two `lean-toolchain` files."""

    old: Optional[ToolchainVersion]
    new: Optional[ToolchainVersion]
    changed: bool
    direction: str  # "none", "upgrade", "downgrade", "added", "removed", "changed"
    bump_kind: str  # "none", "major", "minor", "patch", "rc", "nightly", "channel", "other"
    channel_changed: bool
    warnings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, object]:
        return {
            "old": self.old.to_dict() if self.old else None,
            "new": self.new.to_dict() if self.new else None,
            "changed": self.changed,
            "direction": self.direction,
            "bump_kind": self.bump_kind,
            "channel_changed": self.channel_changed,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class PackageChange:
    """A single package addition, removal, or field modification."""

    name: str
    status: str  # "added", "removed", "updated"
    old: Optional[PackageEntry]
    new: Optional[PackageEntry]
    changed_fields: Tuple[str, ...]

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "status": self.status,
            "changed_fields": list(self.changed_fields),
            "old": self.old.to_dict() if self.old else None,
            "new": self.new.to_dict() if self.new else None,
        }


@dataclass(frozen=True)
class DiffReport:
    """Complete diff result between two Lean 4 project states."""

    old_path: str
    new_path: str
    old_manifest_version: Optional[str]
    new_manifest_version: Optional[str]
    toolchain: ToolchainDiff
    packages: Tuple[PackageChange, ...]
    impact: str  # "none", "package", "downstream", "full-toolchain"
    impact_reason: str

    @property
    def added_count(self) -> int:
        return sum(1 for p in self.packages if p.status == "added")

    @property
    def removed_count(self) -> int:
        return sum(1 for p in self.packages if p.status == "removed")

    @property
    def updated_count(self) -> int:
        return sum(1 for p in self.packages if p.status == "updated")

    def to_dict(self) -> Dict[str, object]:
        return {
            "old_path": self.old_path,
            "new_path": self.new_path,
            "manifest_version": {
                "old": self.old_manifest_version,
                "new": self.new_manifest_version,
            },
            "toolchain": self.toolchain.to_dict(),
            "impact": self.impact,
            "impact_reason": self.impact_reason,
            "summary": {
                "toolchain_changed": self.toolchain.changed,
                "packages_changed": len(self.packages),
                "added": self.added_count,
                "removed": self.removed_count,
                "updated": self.updated_count,
            },
            "packages": [p.to_dict() for p in self.packages],
        }


@dataclass(frozen=True)
class MigrationRule:
    """A curated Lean 4 / Mathlib upgrade migration rule."""

    rule_id: str
    title: str
    category: str  # "import", "lemma", "tactic", "module", "option"
    severity: str  # "error", "warning", "info"
    introduced_in: Tuple[int, int, int]
    old_symbol: str
    replacement: str
    pattern: str
    guidance: str

    @property
    def introduced_str(self) -> str:
        return f"v{self.introduced_in[0]}.{self.introduced_in[1]}.{self.introduced_in[2]}"

    def to_dict(self) -> Dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "title": self.title,
            "category": self.category,
            "severity": self.severity,
            "introduced_in": self.introduced_str,
            "old_symbol": self.old_symbol,
            "replacement": self.replacement,
            "guidance": self.guidance,
        }


@dataclass(frozen=True)
class MigrationHit:
    """A concrete migration rule match in a Lean 4 source file."""

    rule_id: str
    severity: str
    category: str
    introduced_in: str
    file: str
    line: int
    column: int
    old_symbol: str
    replacement: str
    guidance: str
    snippet: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "category": self.category,
            "introduced_in": self.introduced_in,
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "old_symbol": self.old_symbol,
            "replacement": self.replacement,
            "guidance": self.guidance,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class PairCheckIssue:
    """A validation error or warning from `check-pair`."""

    severity: str  # "error" or "warning"
    source: str  # "toolchain" or "manifest"
    field: str
    message: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "severity": self.severity,
            "source": self.source,
            "field": self.field,
            "message": self.message,
        }


@dataclass(frozen=True)
class PairCheckReport:
    """Validation report for a `(lean-toolchain, lake-manifest.json)` pair."""

    toolchain_path: str
    manifest_path: str
    valid: bool
    toolchain: Optional[ToolchainVersion]
    manifest_version: Optional[str]
    package_count: int
    issues: Tuple[PairCheckIssue, ...]

    @property
    def errors(self) -> Tuple[PairCheckIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "error")

    @property
    def warnings(self) -> Tuple[PairCheckIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "warning")

    def to_dict(self) -> Dict[str, object]:
        return {
            "toolchain_path": self.toolchain_path,
            "manifest_path": self.manifest_path,
            "valid": self.valid,
            "toolchain": self.toolchain.to_dict() if self.toolchain else None,
            "manifest_version": self.manifest_version,
            "package_count": self.package_count,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }
