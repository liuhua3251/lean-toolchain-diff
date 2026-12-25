"""Curated Lean 4 / Mathlib upgrade migration rule database."""

from __future__ import annotations

from typing import List, Optional, Tuple

from lean_toolchain_diff.models import MigrationRule, parse_semver_short

_IDENT_BEFORE = r"(?<![A-Za-z0-9_'.])"
_IDENT_AFTER = r"(?![A-Za-z0-9_'])"

MIGRATION_RULES: Tuple[MigrationRule, ...] = (
    MigrationRule(
        rule_id="MIG001",
        title="Real.Basic module moved to Mathlib.Basic.Real.Basic",
        category="import",
        severity="error",
        introduced_in=(4, 34, 0),
        old_symbol="Mathlib.Data.Real.Basic",
        replacement="Mathlib.Basic.Real.Basic",
        pattern=r"(?<![A-Za-z0-9_.])Mathlib\.Data\.Real\.Basic(?![A-Za-z0-9_.])",
        guidance="Update import `Mathlib.Data.Real.Basic` to `Mathlib.Basic.Real.Basic`.",
    ),
    MigrationRule(
        rule_id="MIG002",
        title="Real.Sqrt module moved to Mathlib.Analysis.Real.Sqrt",
        category="import",
        severity="error",
        introduced_in=(4, 34, 0),
        old_symbol="Mathlib.Data.Real.Sqrt",
        replacement="Mathlib.Analysis.Real.Sqrt",
        pattern=r"(?<![A-Za-z0-9_.])Mathlib\.Data\.Real\.Sqrt(?![A-Za-z0-9_.])",
        guidance="Update import `Mathlib.Data.Real.Sqrt` to `Mathlib.Analysis.Real.Sqrt`.",
    ),
    MigrationRule(
        rule_id="MIG003",
        title="`if_pos` renamed to `ite_eq_left`",
        category="lemma",
        severity="warning",
        introduced_in=(4, 35, 0),
        old_symbol="if_pos",
        replacement="ite_eq_left",
        pattern=_IDENT_BEFORE + r"if_pos" + _IDENT_AFTER,
        guidance="Replace deprecated `if_pos` with `ite_eq_left` (or verify simp lemma arguments).",
    ),
    MigrationRule(
        rule_id="MIG004",
        title="`dif_pos` renamed to `dite_eq_left`",
        category="lemma",
        severity="warning",
        introduced_in=(4, 35, 0),
        old_symbol="dif_pos",
        replacement="dite_eq_left",
        pattern=_IDENT_BEFORE + r"dif_pos" + _IDENT_AFTER,
        guidance="Replace deprecated `dif_pos` with `dite_eq_left`.",
    ),
    MigrationRule(
        rule_id="MIG005",
        title="`Set.mem_setOf_eq` renamed to `Set.mem_ofPred_eq`",
        category="lemma",
        severity="warning",
        introduced_in=(4, 35, 0),
        old_symbol="Set.mem_setOf_eq",
        replacement="Set.mem_ofPred_eq",
        pattern=r"(?<![A-Za-z0-9_'.])(?:Set\.)?mem_setOf_eq" + _IDENT_AFTER,
        guidance="Replace `Set.mem_setOf_eq` with `Set.mem_ofPred_eq`.",
    ),
    MigrationRule(
        rule_id="MIG006",
        title="`push_neg` superseded by `push Not`",
        category="tactic",
        severity="warning",
        introduced_in=(4, 36, 0),
        old_symbol="push_neg",
        replacement="push Not",
        pattern=_IDENT_BEFORE + r"push_neg" + _IDENT_AFTER,
        guidance="Migrate `push_neg` to `push Not` (and `push_neg at h` to `push Not at h`).",
    ),
    MigrationRule(
        rule_id="MIG007",
        title="`Nat.strong_induction_on` branch name `h` vs `ind`",
        category="tactic",
        severity="warning",
        introduced_in=(4, 36, 0),
        old_symbol="Nat.strong_induction_on",
        replacement="case ind => ... (check branch name `h` vs `ind`)",
        pattern=r"(?<![A-Za-z0-9_'.])Nat\.strong_induction_on" + _IDENT_AFTER,
        guidance="Verify `induction ... using Nat.strong_induction_on` case labels (`ind` vs `h`).",
    ),
    MigrationRule(
        rule_id="MIG008",
        title="Lean 4 module system header (`module` / `import all`)",
        category="module",
        severity="info",
        introduced_in=(4, 33, 0),
        old_symbol="module / import all",
        replacement="Review `public` / `meta` visibility annotations",
        pattern=r"(?m)^[ \t]*(?:module\b|import[ \t]+all\b)",
        guidance="Lean 4 module-system headers (`module` / `import all`) tighten visibility across upgrades; audit `public`/`meta` exports.",
    ),
    MigrationRule(
        rule_id="MIG009",
        title="`Elab.async` elaboration option sensitivity",
        category="option",
        severity="info",
        introduced_in=(4, 33, 0),
        old_symbol="Elab.async",
        replacement="Verify async elaboration compatibility",
        pattern=r"(?<![A-Za-z0-9_'.])Elab\.async" + _IDENT_AFTER,
        guidance="Explicit `Elab.async` toggles may behave differently across Lean 4 releases; verify build determinism.",
    ),
    MigrationRule(
        rule_id="MIG010",
        title="Classic Mathlib tactic (`cases'` / `induction'`)",
        category="tactic",
        severity="info",
        introduced_in=(4, 33, 0),
        old_symbol="cases' / induction'",
        replacement="cases / induction / rcases",
        pattern=_IDENT_BEFORE + r"(?:cases'|induction')" + r"(?![A-Za-z0-9_'])",
        guidance="Classic `cases'`/`induction'` tactics are legacy; prefer structured `cases`, `induction`, or `rcases` for forward compatibility.",
    ),
)


def filter_rules(
    from_version: Optional[str] = None,
    to_version: Optional[str] = None,
) -> List[MigrationRule]:
    """Filter migration rules applicable to an upgrade window `(from_version, to_version]`."""
    from_tuple: Optional[Tuple[int, int, int]] = (
        parse_semver_short(from_version) if from_version else None
    )
    to_tuple: Optional[Tuple[int, int, int]] = (
        parse_semver_short(to_version) if to_version else None
    )

    selected: List[MigrationRule] = []
    for rule in MIGRATION_RULES:
        if from_tuple is not None and rule.introduced_in <= from_tuple:
            continue
        if to_tuple is not None and rule.introduced_in > to_tuple:
            continue
        selected.append(rule)
    return selected
