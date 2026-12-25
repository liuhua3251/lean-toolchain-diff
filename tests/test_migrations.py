"""Unit tests for the Lean 4 / Mathlib upgrade migration scanner."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lean_toolchain_diff.rules import MIGRATION_RULES, filter_rules
from lean_toolchain_diff.scan import scan_migrations, scan_source_migrations


class TestMigrationScanner(unittest.TestCase):
    def test_detects_real_basic_and_sqrt_import_moves(self) -> None:
        src = (
            "import Mathlib.Data.Real.Basic\n"
            "import Mathlib.Data.Real.Sqrt\n"
        )
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG001", "MIG002"])
        self.assertEqual(hits[0].replacement, "Mathlib.Basic.Real.Basic")
        self.assertEqual(hits[1].replacement, "Mathlib.Analysis.Real.Sqrt")

    def test_detects_if_pos_and_dif_pos_renames(self) -> None:
        src = (
            "example := by rw [if_pos h]\n"
            "example := by rw [dif_pos h]\n"
        )
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG003", "MIG004"])
        self.assertEqual(hits[0].replacement, "ite_eq_left")
        self.assertEqual(hits[1].replacement, "dite_eq_left")

    def test_detects_mem_setof_eq_rename(self) -> None:
        src = "example := by simp [Set.mem_setOf_eq]\n"
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG005"])
        self.assertEqual(hits[0].replacement, "Set.mem_ofPred_eq")

    def test_detects_push_neg_migration(self) -> None:
        src = "example : ¬ ∀ x, P x := by push_neg; sorry\n"
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG006"])
        self.assertEqual(hits[0].replacement, "push Not")

    def test_detects_strong_induction_on_branch_note(self) -> None:
        src = "example (n : Nat) : P n := by induction n using Nat.strong_induction_on with | h n ih => exact ih\n"
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG007"])

    def test_detects_module_header_elab_async_and_classic_tactics(self) -> None:
        src = (
            "module\n"
            "set_option Elab.async true\n"
            "example (h : P ∧ Q) : P := by cases' h with hp hq; exact hp\n"
        )
        hits = scan_source_migrations(src, "Main.lean", MIGRATION_RULES)
        self.assertEqual([h.rule_id for h in hits], ["MIG008", "MIG009", "MIG010"])

    def test_version_window_filtering(self) -> None:
        r_33_to_34 = filter_rules(from_version="4.33.0", to_version="4.34.0")
        self.assertEqual([r.rule_id for r in r_33_to_34], ["MIG001", "MIG002"])

        r_34_to_35 = filter_rules(from_version="4.34.0", to_version="4.35.0")
        self.assertEqual([r.rule_id for r in r_34_to_35], ["MIG003", "MIG004", "MIG005"])

        r_35_to_36 = filter_rules(from_version="4.35.0", to_version="4.36.0")
        self.assertEqual([r.rule_id for r in r_35_to_36], ["MIG006", "MIG007"])

    def test_ignores_comments_and_strings(self) -> None:
        src = (
            "-- import Mathlib.Data.Real.Basic\n"
            "/- outer /- nested push_neg -/ if_pos dif_pos -/\n"
            'def note := "Set.mem_setOf_eq Nat.strong_induction_on"\n'
            "theorem ok : True := trivial\n"
        )
        hits = scan_source_migrations(src, "Clean.lean", MIGRATION_RULES)
        self.assertEqual(hits, [])

    def test_scan_migrations_skips_lake_and_git_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".lake").mkdir()
            (root / ".lake" / "Dep.lean").write_text("import Mathlib.Data.Real.Basic\n", encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / "Tmp.lean").write_text("example := by push_neg\n", encoding="utf-8")
            (root / "App.lean").write_text("example := by push_neg\n", encoding="utf-8")

            hits, files_scanned, _ = scan_migrations(root, from_version="4.35.0", to_version="4.36.0")
            self.assertEqual(files_scanned, 1)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].file, "App.lean")
            self.assertEqual(hits[0].rule_id, "MIG006")

    def test_does_not_false_positive_on_longer_identifiers(self) -> None:
        src = "def my_if_pos := 1\ndef push_neg_custom := 2\n"
        hits = scan_source_migrations(src, "Idents.lean", MIGRATION_RULES)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
