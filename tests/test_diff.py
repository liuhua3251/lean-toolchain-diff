"""Unit tests for toolchain parsing, Lake manifest diffing, and impact estimation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lean_toolchain_diff.diff import compute_diff, diff_toolchains, load_manifest
from lean_toolchain_diff.models import parse_semver_short, parse_toolchain

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40


class TestToolchainAndManifestDiff(unittest.TestCase):
    def test_parse_toolchain_stable_rc_nightly_and_custom(self) -> None:
        st = parse_toolchain("leanprover/lean4:v4.35.0")
        self.assertEqual((st.origin, st.channel, st.major, st.minor, st.patch, st.rc), ("leanprover/lean4", "stable", 4, 35, 0, None))

        rc = parse_toolchain("leanprover/lean4:v4.36.0-rc2")
        self.assertEqual((rc.channel, rc.major, rc.minor, rc.patch, rc.rc), ("rc", 4, 36, 0, 2))

        ng = parse_toolchain("leanprover/lean4-nightly:nightly-2026-02-14")
        self.assertEqual((ng.channel, ng.nightly_date), ("nightly", "2026-02-14"))

        cu = parse_toolchain("myorg/lean4:custom-branch")
        self.assertEqual(cu.channel, "custom")

    def test_parse_semver_short(self) -> None:
        self.assertEqual(parse_semver_short("4.34"), (4, 34, 0))
        self.assertEqual(parse_semver_short("v4.35.1"), (4, 35, 1))
        self.assertEqual(parse_semver_short("leanprover/lean4:v4.36.0-rc1"), (4, 36, 0))
        with self.assertRaises(ValueError):
            parse_semver_short("not-a-version")

    def test_toolchain_upgrade_rc_to_stable(self) -> None:
        old = parse_toolchain("leanprover/lean4:v4.35.0-rc1")
        new = parse_toolchain("leanprover/lean4:v4.35.0")
        td = diff_toolchains(old, new)
        self.assertTrue(td.changed)
        self.assertEqual(td.direction, "upgrade")
        self.assertEqual(td.bump_kind, "rc")
        self.assertTrue(td.channel_changed)

    def test_toolchain_downgrade_emits_warning(self) -> None:
        old = parse_toolchain("leanprover/lean4:v4.36.0")
        new = parse_toolchain("leanprover/lean4:v4.35.0")
        td = diff_toolchains(old, new)
        self.assertEqual(td.direction, "downgrade")
        self.assertEqual(td.bump_kind, "minor")
        self.assertTrue(any("downgrade" in w.lower() for w in td.warnings))

    def test_toolchain_nightly_downgrade_and_channel_change(self) -> None:
        old = parse_toolchain("leanprover/lean4-nightly:nightly-2026-03-10")
        new = parse_toolchain("leanprover/lean4-nightly:nightly-2026-03-01")
        td = diff_toolchains(old, new)
        self.assertEqual(td.direction, "downgrade")
        self.assertEqual(td.bump_kind, "nightly")

        ch = diff_toolchains(
            parse_toolchain("leanprover/lean4:v4.35.0"),
            parse_toolchain("leanprover/lean4-nightly:nightly-2026-03-10"),
        )
        self.assertTrue(ch.channel_changed)
        self.assertEqual(ch.bump_kind, "channel")

    def test_loads_manifest_v7_v8_v9_v10_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v7 = root / "v7.json"
            v7.write_text(
                json.dumps({
                    "version": 7,
                    "packagesDir": ".lake/packages",
                    "packages": [
                        {"url": "https://example.com/a", "rev": SHA_A, "name": "alpha", "inputRev": "main", "inherited": False}
                    ],
                }),
                encoding="utf-8",
            )
            m7 = load_manifest(v7)
            self.assertEqual(m7.version, "7")
            self.assertEqual(m7.packages[0].pkg_type, "git")
            self.assertEqual(m7.packages[0].name, "alpha")

            v10 = root / "v10.json"
            v10.write_text(
                json.dumps({
                    "version": "1.1.0",
                    "packagesDir": ".lake/packages",
                    "lakeDir": ".lake",
                    "packages": [
                        {"type": "git", "url": "https://example.com/b", "rev": SHA_B, "name": "beta", "inputRev": "v1.0", "inherited": True, "subDir": "sub"}
                    ],
                }),
                encoding="utf-8",
            )
            m10 = load_manifest(v10)
            self.assertEqual(m10.version, "1.1.0")
            self.assertEqual(m10.packages[0].sub_dir, "sub")
            self.assertTrue(m10.packages[0].inherited)

    def test_diff_detects_added_removed_and_updated_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_m = root / "old.json"
            new_m = root / "new.json"
            old_m.write_text(
                json.dumps({
                    "version": 8,
                    "packages": [
                        {"type": "git", "name": "removed_pkg", "url": "https://example.com/r", "rev": SHA_A, "inputRev": "main", "inherited": False},
                        {"type": "git", "name": "helper", "url": "https://example.com/h1", "rev": SHA_A, "inputRev": "v1", "inherited": False},
                    ],
                }),
                encoding="utf-8",
            )
            new_m.write_text(
                json.dumps({
                    "version": 9,
                    "packages": [
                        {"type": "git", "name": "added_pkg", "url": "https://example.com/a", "rev": SHA_C, "inputRev": "main", "inherited": True},
                        {"type": "git", "name": "helper", "url": "https://example.com/h2", "rev": SHA_B, "inputRev": "v2", "inherited": True},
                    ],
                }),
                encoding="utf-8",
            )
            report = compute_diff(old_m, new_m)
            self.assertEqual(report.added_count, 1)
            self.assertEqual(report.removed_count, 1)
            self.assertEqual(report.updated_count, 1)
            self.assertEqual(report.impact, "package")
            updated = [p for p in report.packages if p.name == "helper"][0]
            self.assertEqual(set(updated.changed_fields), {"rev", "inputRev", "url", "inherited"})

    def test_impact_none_when_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d1, d2 = root / "d1", root / "d2"
            d1.mkdir()
            d2.mkdir()
            for d in (d1, d2):
                (d / "lean-toolchain").write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
                (d / "lake-manifest.json").write_text(
                    json.dumps({"version": 8, "packages": []}), encoding="utf-8"
                )
            report = compute_diff(d1, d2)
            self.assertEqual(report.impact, "none")
            self.assertFalse(report.toolchain.changed)

    def test_impact_downstream_for_core_deps(self) -> None:
        for core_name in ("mathlib", "batteries", "Qq", "aesop", "std"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                old_m = root / "old.json"
                new_m = root / "new.json"
                old_m.write_text(
                    json.dumps({"version": 8, "packages": [{"type": "git", "name": core_name, "url": "https://example.com/c", "rev": SHA_A, "inherited": False}]}),
                    encoding="utf-8",
                )
                new_m.write_text(
                    json.dumps({"version": 8, "packages": [{"type": "git", "name": core_name, "url": "https://example.com/c", "rev": SHA_B, "inherited": False}]}),
                    encoding="utf-8",
                )
                report = compute_diff(old_m, new_m)
                self.assertEqual(report.impact, "downstream", f"Failed for core dep {core_name}")

    def test_impact_full_toolchain_when_toolchain_bumps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d1, d2 = root / "d1", root / "d2"
            d1.mkdir()
            d2.mkdir()
            (d1 / "lean-toolchain").write_text("leanprover/lean4:v4.34.0\n", encoding="utf-8")
            (d2 / "lean-toolchain").write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            report = compute_diff(d1, d2)
            self.assertEqual(report.impact, "full-toolchain")
            self.assertEqual(report.toolchain.direction, "upgrade")
            self.assertEqual(report.toolchain.bump_kind, "minor")


if __name__ == "__main__":
    unittest.main()
