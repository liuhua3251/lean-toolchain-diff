"""Toolchain and Lake manifest diffing, impact estimation, and pair validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from lean_toolchain_diff.models import (
    DiffReport,
    ManifestData,
    PackageChange,
    PackageEntry,
    PairCheckIssue,
    PairCheckReport,
    ToolchainDiff,
    ToolchainVersion,
    parse_toolchain,
)

CORE_PACKAGES: Set[str] = {"mathlib", "batteries", "qq", "aesop", "std"}

KNOWN_MANIFEST_VERSIONS: Set[str] = {"7", "8", "9", "10", "1.0.0", "1.1.0"}

_SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_URL_RE = re.compile(r"^(https?://|git@|ssh://|file://)")


def load_toolchain(path: Path) -> ToolchainVersion:
    """Read and parse a `lean-toolchain` file."""
    if not path.exists():
        raise FileNotFoundError(f"Toolchain file not found: {path}")
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError(f"Toolchain file is empty: {path}")
    first_line = raw.splitlines()[0].strip()
    return parse_toolchain(first_line)


def _normalize_package_entry(raw_pkg: Dict[str, object]) -> PackageEntry:
    """Normalize a Lake manifest package object across v7/v8/v9/v10 layouts."""
    name = str(raw_pkg.get("name", "")).strip()
    pkg_type = str(raw_pkg.get("type") or ("git" if "url" in raw_pkg else "path")).strip()
    url = str(raw_pkg["url"]).strip() if isinstance(raw_pkg.get("url"), str) else None
    rev = str(raw_pkg["rev"]).strip() if isinstance(raw_pkg.get("rev"), str) else None
    raw_input_rev = raw_pkg.get("inputRev", raw_pkg.get("input_rev"))
    input_rev = str(raw_input_rev).strip() if isinstance(raw_input_rev, str) else None
    inherited = bool(raw_pkg.get("inherited", False))
    raw_sub = raw_pkg.get("subDir", raw_pkg.get("sub_dir"))
    sub_dir = str(raw_sub).strip() if isinstance(raw_sub, str) else None
    raw_dir = raw_pkg.get("dir")
    local_dir = str(raw_dir).strip() if isinstance(raw_dir, str) else None

    return PackageEntry(
        name=name,
        pkg_type=pkg_type,
        url=url,
        rev=rev,
        input_rev=input_rev,
        inherited=inherited,
        sub_dir=sub_dir,
        local_dir=local_dir,
    )


def load_manifest(path: Path) -> ManifestData:
    """Read and normalize a `lake-manifest.json` file (v7/v8/v9/v10)."""
    if not path.exists():
        raise FileNotFoundError(f"Manifest file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in manifest {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError(f"Manifest {path} must be a JSON object.")

    version_val = raw.get("version")
    version_str = str(version_val) if version_val is not None else None
    packages_dir = str(raw["packagesDir"]) if isinstance(raw.get("packagesDir"), str) else None
    lake_dir = str(raw["lakeDir"]) if isinstance(raw.get("lakeDir"), str) else None

    raw_packages = raw.get("packages", [])
    if not isinstance(raw_packages, list):
        raise ValueError(f"Manifest {path} field 'packages' must be a list.")

    entries: List[PackageEntry] = []
    for item in raw_packages:
        if isinstance(item, dict):
            entries.append(_normalize_package_entry(item))

    return ManifestData(
        version=version_str,
        packages_dir=packages_dir,
        lake_dir=lake_dir,
        packages=tuple(entries),
    )


def _resolve_target(target: Path) -> Tuple[Optional[Path], Optional[Path]]:
    """Resolve a directory or individual file into `(toolchain_path, manifest_path)`."""
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")
    if target.is_dir():
        tc = target / "lean-toolchain"
        mf = target / "lake-manifest.json"
        return (tc if tc.exists() else None, mf if mf.exists() else None)
    if target.suffix.lower() == ".json":
        return (None, target)
    return (target, None)


def diff_toolchains(
    old: Optional[ToolchainVersion],
    new: Optional[ToolchainVersion],
) -> ToolchainDiff:
    """Compare two optional `ToolchainVersion` values."""
    if old is None and new is None:
        return ToolchainDiff(
            old=None,
            new=None,
            changed=False,
            direction="none",
            bump_kind="none",
            channel_changed=False,
            warnings=(),
        )
    if old is None and new is not None:
        return ToolchainDiff(
            old=None,
            new=new,
            changed=True,
            direction="added",
            bump_kind="other",
            channel_changed=False,
            warnings=(),
        )
    if old is not None and new is None:
        return ToolchainDiff(
            old=old,
            new=None,
            changed=True,
            direction="removed",
            bump_kind="other",
            channel_changed=False,
            warnings=("`lean-toolchain` was removed.",),
        )

    assert old is not None and new is not None
    if old.raw == new.raw:
        return ToolchainDiff(
            old=old,
            new=new,
            changed=False,
            direction="none",
            bump_kind="none",
            channel_changed=False,
            warnings=(),
        )

    warnings: List[str] = []
    channel_changed = old.channel != new.channel
    if channel_changed:
        warnings.append(f"Release channel changed from `{old.channel}` to `{new.channel}`.")

    direction = "changed"
    bump_kind = "other"

    if old.is_semver and new.is_semver:
        assert old.sort_key is not None and new.sort_key is not None
        if new.sort_key > old.sort_key:
            direction = "upgrade"
        elif new.sort_key < old.sort_key:
            direction = "downgrade"
            warnings.append(f"Toolchain downgrade detected: `{old.tag}` -> `{new.tag}`.")
        else:
            direction = "changed"

        if old.major != new.major:
            bump_kind = "major"
        elif old.minor != new.minor:
            bump_kind = "minor"
        elif old.patch != new.patch:
            bump_kind = "patch"
        elif old.rc != new.rc:
            bump_kind = "rc"
        elif channel_changed:
            bump_kind = "channel"
    elif old.channel == "nightly" and new.channel == "nightly" and old.nightly_date and new.nightly_date:
        bump_kind = "nightly"
        if new.nightly_date > old.nightly_date:
            direction = "upgrade"
        elif new.nightly_date < old.nightly_date:
            direction = "downgrade"
            warnings.append(f"Nightly toolchain downgrade detected: `{old.tag}` -> `{new.tag}`.")
    elif channel_changed:
        bump_kind = "channel"

    return ToolchainDiff(
        old=old,
        new=new,
        changed=True,
        direction=direction,
        bump_kind=bump_kind,
        channel_changed=channel_changed,
        warnings=tuple(warnings),
    )


def diff_packages(
    old_packages: Sequence[PackageEntry],
    new_packages: Sequence[PackageEntry],
) -> Tuple[PackageChange, ...]:
    """Compare package lists from two Lake manifests."""
    old_map: Dict[str, PackageEntry] = {p.name: p for p in old_packages}
    new_map: Dict[str, PackageEntry] = {p.name: p for p in new_packages}

    changes: List[PackageChange] = []
    for name in sorted(set(old_map.keys()) | set(new_map.keys())):
        old_pkg = old_map.get(name)
        new_pkg = new_map.get(name)
        if old_pkg is None and new_pkg is not None:
            changes.append(
                PackageChange(
                    name=name,
                    status="added",
                    old=None,
                    new=new_pkg,
                    changed_fields=(),
                )
            )
        elif old_pkg is not None and new_pkg is None:
            changes.append(
                PackageChange(
                    name=name,
                    status="removed",
                    old=old_pkg,
                    new=None,
                    changed_fields=(),
                )
            )
        elif old_pkg is not None and new_pkg is not None:
            changed_fields: List[str] = []
            if old_pkg.rev != new_pkg.rev:
                changed_fields.append("rev")
            if old_pkg.input_rev != new_pkg.input_rev:
                changed_fields.append("inputRev")
            if old_pkg.url != new_pkg.url:
                changed_fields.append("url")
            if old_pkg.inherited != new_pkg.inherited:
                changed_fields.append("inherited")
            if old_pkg.pkg_type != new_pkg.pkg_type:
                changed_fields.append("type")
            if old_pkg.sub_dir != new_pkg.sub_dir:
                changed_fields.append("subDir")
            if changed_fields:
                changes.append(
                    PackageChange(
                        name=name,
                        status="updated",
                        old=old_pkg,
                        new=new_pkg,
                        changed_fields=tuple(changed_fields),
                    )
                )

    return tuple(changes)


def estimate_impact(
    toolchain_diff: ToolchainDiff,
    package_changes: Sequence[PackageChange],
) -> Tuple[str, str]:
    """Estimate rebuild impact: `none`, `package`, `downstream`, or `full-toolchain`."""
    if toolchain_diff.changed:
        return (
            "full-toolchain",
            "Lean toolchain changed; full `.olean` invalidation and toolchain rebuild required.",
        )

    if not package_changes:
        return ("none", "No toolchain or package changes detected.")

    core_hits = sorted(
        p.name for p in package_changes if p.name.lower() in CORE_PACKAGES
    )
    if core_hits:
        return (
            "downstream",
            f"Core dependency change ({', '.join(core_hits)}) triggers broad downstream recompilation.",
        )

    return (
        "package",
        f"{len(package_changes)} non-core package(s) changed; localized rebuild expected.",
    )


def compute_diff(old_path: Path, new_path: Path) -> DiffReport:
    """Compute a full diff between two directories or manifest/toolchain files."""
    old_tc_path, old_mf_path = _resolve_target(old_path)
    new_tc_path, new_mf_path = _resolve_target(new_path)

    old_tc = load_toolchain(old_tc_path) if old_tc_path else None
    new_tc = load_toolchain(new_tc_path) if new_tc_path else None
    old_mf = load_manifest(old_mf_path) if old_mf_path else None
    new_mf = load_manifest(new_mf_path) if new_mf_path else None

    tc_diff = diff_toolchains(old_tc, new_tc)
    pkg_changes = diff_packages(
        old_mf.packages if old_mf else (),
        new_mf.packages if new_mf else (),
    )
    impact, impact_reason = estimate_impact(tc_diff, pkg_changes)

    return DiffReport(
        old_path=str(old_path),
        new_path=str(new_path),
        old_manifest_version=old_mf.version if old_mf else None,
        new_manifest_version=new_mf.version if new_mf else None,
        toolchain=tc_diff,
        packages=pkg_changes,
        impact=impact,
        impact_reason=impact_reason,
    )


def check_pair(toolchain_path: Path, manifest_path: Path) -> PairCheckReport:
    """Sanity-check a `lean-toolchain` and `lake-manifest.json` pair."""
    issues: List[PairCheckIssue] = []
    parsed_tc: Optional[ToolchainVersion] = None
    manifest_version: Optional[str] = None
    package_count = 0

    # 1. Check lean-toolchain
    if not toolchain_path.exists():
        issues.append(
            PairCheckIssue(
                severity="error",
                source="toolchain",
                field="file",
                message=f"Toolchain file not found: {toolchain_path}",
            )
        )
    else:
        raw_tc = toolchain_path.read_text(encoding="utf-8").strip()
        lines = [ln.strip() for ln in raw_tc.splitlines() if ln.strip()]
        if not lines:
            issues.append(
                PairCheckIssue(
                    severity="error",
                    source="toolchain",
                    field="content",
                    message="Toolchain file is empty.",
                )
            )
        else:
            if len(lines) > 1:
                issues.append(
                    PairCheckIssue(
                        severity="warning",
                        source="toolchain",
                        field="content",
                        message="Toolchain file contains multiple non-empty lines; only the first is used.",
                    )
                )
            parsed_tc = parse_toolchain(lines[0])
            if not parsed_tc.origin:
                issues.append(
                    PairCheckIssue(
                        severity="warning",
                        source="toolchain",
                        field="origin",
                        message=f"Toolchain `{parsed_tc.raw}` omits an explicit origin (e.g. `leanprover/lean4:`).",
                    )
                )
            if parsed_tc.channel == "custom":
                issues.append(
                    PairCheckIssue(
                        severity="error",
                        source="toolchain",
                        field="version",
                        message=f"Unrecognized toolchain version tag `{parsed_tc.tag}` (expected vX.Y.Z[-rcN] or nightly-YYYY-MM-DD).",
                    )
                )
            elif parsed_tc.channel in ("rc", "nightly"):
                issues.append(
                    PairCheckIssue(
                        severity="warning",
                        source="toolchain",
                        field="channel",
                        message=f"Toolchain uses non-stable `{parsed_tc.channel}` channel (`{parsed_tc.tag}`).",
                    )
                )

    # 2. Check lake-manifest.json
    if not manifest_path.exists():
        issues.append(
            PairCheckIssue(
                severity="error",
                source="manifest",
                field="file",
                message=f"Manifest file not found: {manifest_path}",
            )
        )
    else:
        try:
            raw_mf = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(
                PairCheckIssue(
                    severity="error",
                    source="manifest",
                    field="$",
                    message=f"Invalid JSON: {exc}",
                )
            )
            raw_mf = None

        if raw_mf is not None:
            if not isinstance(raw_mf, dict):
                issues.append(
                    PairCheckIssue(
                        severity="error",
                        source="manifest",
                        field="$",
                        message="Manifest root must be a JSON object.",
                    )
                )
            else:
                ver = raw_mf.get("version")
                if ver is None:
                    issues.append(
                        PairCheckIssue(
                            severity="error",
                            source="manifest",
                            field="version",
                            message="Missing required `version` field.",
                        )
                    )
                else:
                    manifest_version = str(ver)
                    if manifest_version not in KNOWN_MANIFEST_VERSIONS:
                        issues.append(
                            PairCheckIssue(
                                severity="warning",
                                source="manifest",
                                field="version",
                                message=f"Unrecognized Lake manifest version `{manifest_version}`.",
                            )
                        )

                pkgs = raw_mf.get("packages")
                if not isinstance(pkgs, list):
                    issues.append(
                        PairCheckIssue(
                            severity="error",
                            source="manifest",
                            field="packages",
                            message="`packages` must be a JSON list.",
                        )
                    )
                else:
                    package_count = len(pkgs)
                    seen_names: Set[str] = set()
                    for idx, item in enumerate(pkgs):
                        if not isinstance(item, dict):
                            issues.append(
                                PairCheckIssue(
                                    severity="error",
                                    source="manifest",
                                    field=f"packages[{idx}]",
                                    message="Package entry must be a JSON object.",
                                )
                            )
                            continue
                        name = item.get("name")
                        if not isinstance(name, str) or not name.strip():
                            issues.append(
                                PairCheckIssue(
                                    severity="error",
                                    source="manifest",
                                    field=f"packages[{idx}].name",
                                    message="Package entry missing non-empty string `name`.",
                                )
                            )
                            continue
                        pkg_name = name.strip()
                        if pkg_name in seen_names:
                            issues.append(
                                PairCheckIssue(
                                    severity="error",
                                    source="manifest",
                                    field=f"packages[{idx}].name",
                                    message=f"Duplicate package name `{pkg_name}`.",
                                )
                            )
                        seen_names.add(pkg_name)

                        pkg_type = str(item.get("type") or ("git" if "url" in item else "path"))
                        if pkg_type == "git":
                            url = item.get("url")
                            rev = item.get("rev")
                            if not isinstance(url, str) or not url.strip():
                                issues.append(
                                    PairCheckIssue(
                                        severity="error",
                                        source="manifest",
                                        field=f"packages[{idx}].url",
                                        message=f"Git package `{pkg_name}` is missing `url`.",
                                    )
                                )
                            elif not _URL_RE.match(url.strip()):
                                issues.append(
                                    PairCheckIssue(
                                        severity="warning",
                                        source="manifest",
                                        field=f"packages[{idx}].url",
                                        message=f"Git package `{pkg_name}` has non-standard URL `{url}`.",
                                    )
                                )

                            if not isinstance(rev, str) or not rev.strip():
                                issues.append(
                                    PairCheckIssue(
                                        severity="error",
                                        source="manifest",
                                        field=f"packages[{idx}].rev",
                                        message=f"Git package `{pkg_name}` has unpinned git URL (missing `rev`).",
                                    )
                                )
                            elif not _SHA40_RE.match(rev.strip()):
                                issues.append(
                                    PairCheckIssue(
                                        severity="error",
                                        source="manifest",
                                        field=f"packages[{idx}].rev",
                                        message=f"Git package `{pkg_name}` uses non-SHA pin `{rev}` (expected 40-char commit SHA).",
                                    )
                                )

    has_errors = any(i.severity == "error" for i in issues)
    return PairCheckReport(
        toolchain_path=str(toolchain_path),
        manifest_path=str(manifest_path),
        valid=not has_errors,
        toolchain=parsed_tc,
        manifest_version=manifest_version,
        package_count=package_count,
        issues=tuple(issues),
    )
