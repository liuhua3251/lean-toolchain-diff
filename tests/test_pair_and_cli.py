"""Unit tests for check-pair validation, reporters, and CLI subcommands."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from lean_toolchain_diff.cli import main
from lean_toolchain_diff.diff import check_pair

SHA_VALID = "0123456789abcdef0123456789abcdef01234567"
SHA_OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def _run_cli(argv: list) -> tuple:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class TestPairCheckAndCLI(unittest.TestCase):
    def test_check_pair_valid_passes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            mf.write_text(
                json.dumps({
                    "version": "1.1.0",
                    "packagesDir": ".lake/packages",
                    "packages": [
                        {"type": "git", "name": "mathlib", "url": "https://github.com/leanprover-community/mathlib4", "rev": SHA_VALID, "inputRev": "v4.35.0", "inherited": False}
                    ],
                }),
                encoding="utf-8",
            )
            report = check_pair(tc, mf)
            self.assertTrue(report.valid)
            self.assertEqual(report.errors, ())
            self.assertEqual(report.warnings, ())

    def test_check_pair_warns_on_rc_and_missing_origin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("v4.36.0-rc1\n", encoding="utf-8")
            mf.write_text(json.dumps({"version": 8, "packages": []}), encoding="utf-8")
            report = check_pair(tc, mf)
            self.assertTrue(report.valid)
            self.assertEqual(len(report.warnings), 2)

    def test_check_pair_rejects_invalid_toolchain_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("leanprover/lean4:definitely-not-a-release\n", encoding="utf-8")
            mf.write_text(json.dumps({"version": 8, "packages": []}), encoding="utf-8")
            report = check_pair(tc, mf)
            self.assertFalse(report.valid)
            self.assertEqual(report.errors[0].source, "toolchain")

    def test_check_pair_rejects_duplicate_package_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            mf.write_text(
                json.dumps({
                    "version": 8,
                    "packages": [
                        {"type": "git", "name": "dup", "url": "https://example.com/a", "rev": SHA_VALID},
                        {"type": "git", "name": "dup", "url": "https://example.com/b", "rev": SHA_OTHER},
                    ],
                }),
                encoding="utf-8",
            )
            report = check_pair(tc, mf)
            self.assertFalse(report.valid)
            self.assertTrue(any("Duplicate package name" in e.message for e in report.errors))

    def test_check_pair_rejects_non_sha_pin_and_unpinned_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            mf.write_text(
                json.dumps({
                    "version": 9,
                    "packages": [
                        {"type": "git", "name": "branch_pin", "url": "https://example.com/a", "rev": "main"},
                        {"type": "git", "name": "no_rev", "url": "https://example.com/b"},
                    ],
                }),
                encoding="utf-8",
            )
            report = check_pair(tc, mf)
            self.assertFalse(report.valid)
            self.assertEqual(len(report.errors), 2)

    def test_cli_diff_fail_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_dir, new_dir = root / "old", root / "new"
            old_dir.mkdir()
            new_dir.mkdir()
            (old_dir / "lean-toolchain").write_text("leanprover/lean4:v4.36.0\n", encoding="utf-8")
            (new_dir / "lean-toolchain").write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            (old_dir / "lake-manifest.json").write_text(
                json.dumps({"version": 8, "packages": [{"type": "git", "name": "gone", "url": "https://example.com/g", "rev": SHA_VALID}]}),
                encoding="utf-8",
            )
            (new_dir / "lake-manifest.json").write_text(
                json.dumps({"version": 8, "packages": []}),
                encoding="utf-8",
            )

            code_ok, _, _ = _run_cli(["diff", str(old_dir), str(new_dir)])
            self.assertEqual(code_ok, 0)

            code_bump, _, _ = _run_cli(["diff", str(old_dir), str(new_dir), "--fail-on-toolchain-bump"])
            self.assertEqual(code_bump, 1)

            code_down, _, _ = _run_cli(["diff", str(old_dir), str(new_dir), "--fail-on-downgrade"])
            self.assertEqual(code_down, 1)

            code_rem, _, _ = _run_cli(["diff", str(old_dir), str(new_dir), "--fail-on-removed"])
            self.assertEqual(code_rem, 1)

    def test_cli_diff_json_and_markdown_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_dir, new_dir = root / "old", root / "new"
            old_dir.mkdir()
            new_dir.mkdir()
            (old_dir / "lean-toolchain").write_text("leanprover/lean4:v4.34.0\n", encoding="utf-8")
            (new_dir / "lean-toolchain").write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")

            code_j, out_j, _ = _run_cli(["diff", str(old_dir), str(new_dir), "--format", "json"])
            self.assertEqual(code_j, 0)
            payload = json.loads(out_j)
            self.assertEqual(payload["diff"]["impact"], "full-toolchain")
            self.assertTrue(payload["diff"]["toolchain"]["changed"])

            code_m, out_m, _ = _run_cli(["diff", str(old_dir), str(new_dir), "--format", "markdown"])
            self.assertEqual(code_m, 0)
            self.assertIn("## lean-toolchain-diff Report", out_m)
            self.assertIn("`full-toolchain`", out_m)

    def test_cli_scan_migrations_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "A.lean").write_text("import Mathlib.Data.Real.Basic\n", encoding="utf-8")

            code_j, out_j, _ = _run_cli(
                ["scan-migrations", str(root), "--from-version", "4.33.0", "--to-version", "4.34.0", "--format", "json"]
            )
            self.assertEqual(code_j, 0)
            data = json.loads(out_j)
            self.assertEqual(data["summary"]["hits"], 1)
            self.assertEqual(data["hits"][0]["rule_id"], "MIG001")

            code_m, out_m, _ = _run_cli(
                ["scan-migrations", str(root), "--from-version", "4.33.0", "--to-version", "4.34.0", "--format", "markdown"]
            )
            self.assertEqual(code_m, 0)
            self.assertIn("`MIG001`", out_m)

    def test_cli_check_pair_formats_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tc = root / "lean-toolchain"
            mf = root / "lake-manifest.json"
            tc.write_text("leanprover/lean4:v4.35.0\n", encoding="utf-8")
            mf.write_text(json.dumps({"version": 8, "packages": []}), encoding="utf-8")

            code_j, out_j, _ = _run_cli(["check-pair", str(tc), str(mf), "--format", "json"])
            self.assertEqual(code_j, 0)
            self.assertEqual(json.loads(out_j)["status"], "pass")

            code_m, out_m, _ = _run_cli(["check-pair", str(tc), str(mf), "--format", "markdown"])
            self.assertEqual(code_m, 0)
            self.assertIn("All toolchain and manifest checks passed.", out_m)

            mf.write_text("{broken json", encoding="utf-8")
            code_bad, _, _ = _run_cli(["check-pair", str(tc), str(mf)])
            self.assertEqual(code_bad, 1)

    def test_cli_missing_path_returns_exit_code_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope"
            code, _, err = _run_cli(["scan-migrations", str(missing)])
            self.assertEqual(code, 2)
            self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()
