"""Stage 3 M1 unit & zero-leakage tests for `src.evaluation.current_repo_index`.

Compatible with both `pytest` (main repo) and `python3 -m unittest` (pure-stdlib sandbox).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tempfile
import unittest

from src.evaluation.current_repo_index import (
    CurrentRepoIndex,
    EvidenceItem,
    EvidencePack,
    build_lexical_slice,
    build_scope_complete_slice,
    build_structural_slice,
    estimate_tokens,
)


@dataclass
class _StubSnapshot:
    snapshot_id: str = "snap_001"
    task_id: str = "demo__task-1"
    repo: str = "demo"
    base_commit: str = "deadbeef"
    bug_patch_sha256: str = ""
    workflow_id: str = "wf_demo"
    localization_mode: str = "oracle_window"
    att0_model: str = "Qwen3-8B"
    sample_idx: int = 0
    code_git_sha: str = "abc123"
    schema_sha256: str = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"
    loc_report: str = ""
    search_candidate_files: list[str] = field(default_factory=list)
    inspected_spans: list[dict] = field(default_factory=list)
    precheck_err: str = ""
    att0_patch: str = ""
    att0_apply_info: dict = field(default_factory=dict)
    att0_stage: str = "repro_fail"
    feedback_ctx: str = ""
    att0_failed: bool = True
    repro_script: str = ""
    repro_valid: bool = True
    repro_status_on_buggy: str = "failed"
    regression_degenerate: bool = False
    n_regression_files: int = 1


def _build_demo_repo(root: Path) -> None:
    """Create a realistic multi-module package mimicking sqlfluff/sympy/requests patterns."""
    pkg = root / "src" / "demo"
    (pkg / "rules").mkdir(parents=True)
    (pkg / "core").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)

    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "core" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "rules" / "__init__.py").write_text("", encoding="utf-8")

    # Config file producer
    (pkg / "core" / "default_config.cfg").write_text(
        "[demo]\n"
        "dialect = ansi\n"
        "preserve_scalar_types = True\n"
        "max_blank_lines = 2\n",
        encoding="utf-8",
    )

    # Base class + attr producer + helper callee
    (pkg / "core" / "base.py").write_text(
        "class BaseProcessor:\n"
        "    type = 'whitespace'\n"
        "    def __init__(self, cfg):\n"
        "        self.indent_budget = 4\n"
        "        self.cfg = cfg\n"
        "\n"
        "    def evaluate(self, seg):\n"
        "        return self.indent_budget\n"
        "\n"
        "def normalize_scalar_value(raw):\n"
        "    if isinstance(raw, (bool, float)) or raw is None:\n"
        "        return raw\n"
        "    return str(raw)\n",
        encoding="utf-8",
    )

    # Anchor module (edited by att0_patch)
    (pkg / "rules" / "spacing.py").write_text(
        "from demo.core.base import BaseProcessor as _BP, normalize_scalar_value\n"
        "\n"
        "class SpacingProcessor(_BP):\n"
        "    def evaluate(self, seg):\n"
        "        mode = self.cfg.get('preserve_scalar_types')\n"
        "        if seg.is_type('whitespace'):\n"
        "            val = normalize_scalar_value(self.indent_budget)\n"
        "            return (mode, val)\n"
        "        return None\n",
        encoding="utf-8",
    )

    # Caller + attr consumer + config consumer in sibling file
    (pkg / "rules" / "runner.py").write_text(
        "from demo.rules.spacing import SpacingProcessor\n"
        "\n"
        "def run_spacing_pipeline(cfg, seg):\n"
        "    proc = SpacingProcessor(cfg)\n"
        "    budget = proc.indent_budget\n"
        "    preserve = cfg.get('preserve_scalar_types')\n"
        "    return proc.evaluate(seg), budget, preserve\n"
        "\n"
        "class SubSpacingProcessor(SpacingProcessor):\n"
        "    def evaluate(self, seg):\n"
        "        return super().evaluate(seg)\n"
        "\n"
        "class AltSpacingProcessor(SpacingProcessor):\n"
        "    def evaluate(self, seg):\n"
        "        return ('alt', 0)\n",
        encoding="utf-8",
    )

    # Hidden test file (MUST NEVER leak into any EvidencePack!)
    (root / "tests" / "test_spacing.py").write_text(
        "def test_secret_hidden_eval_check():\n"
        "    preserve_scalar_types = True\n"
        "    assert preserve_scalar_types\n",
        encoding="utf-8",
    )
    # Temp repro script (MUST NEVER leak!)
    (root / "_bugfixmas_repro.py").write_text(
        "assert False, 'repro failure'\n",
        encoding="utf-8",
    )


class TestCurrentRepoIndex(unittest.TestCase):
    def test_structural_relations_and_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_demo_repo(root)
            snap = _StubSnapshot(
                loc_report="SYMBOL: SpacingProcessor.evaluate in src/demo/rules/spacing.py",
                search_candidate_files=["src/demo/rules/spacing.py"],
                att0_patch=(
                    "diff --git a/src/demo/rules/spacing.py b/src/demo/rules/spacing.py\n"
                    "--- a/src/demo/rules/spacing.py\n"
                    "+++ b/src/demo/rules/spacing.py\n"
                    "@@ -5,3 +5,3 @@ class SpacingProcessor(_BP):\n"
                    "-        mode = self.cfg.get('preserve_scalar_types')\n"
                    "+        mode = self.cfg.get('preserve_scalar_types') or False\n"
                ),
                feedback_ctx=(
                    'Traceback (most recent call last):\n'
                    '  File "/tmp/dag_llm_wt_A_xyz/wt/_bugfixmas_repro.py", line 12, in <module>\n'
                    '    run_spacing_pipeline(cfg, seg)\n'
                    '  File "/tmp/dag_llm_wt_A_xyz/wt/src/demo/rules/runner.py", line 7, in run_spacing_pipeline\n'
                    '    return proc.evaluate(seg), budget, preserve\n'
                    'AssertionError: bad spacing\n'
                ),
            )
            pack = build_structural_slice(root, snap, token_cap=1400, blocked_terms=["test_secret_hidden_eval_check"])
            self.assertIsInstance(pack, EvidencePack)
            self.assertGreater(len(pack.items), 0)
            self.assertLessEqual(pack.est_tokens, 1400)

            rels = {it.relation for it in pack.items}
            # Must capture traceback_frame (in runner.py, ignoring _bugfixmas_repro.py!)
            self.assertIn("traceback_frame", rels)
            # Must capture attr / config / override / callee links across files
            self.assertTrue(
                bool(rels & {"attr_producer", "attr_consumer", "config_producer", "override", "callee", "caller"}),
                f"Expected cross-module structural relations, got {rels}",
            )
            # Config producer from default_config.cfg must be discovered
            self.assertIn("config_producer", rels)
            # Subclass override must be resolved
            self.assertIn("override", rels)
            self.assertIn("caller", rels)

            # Zero-leakage checks
            for it in pack.items:
                self.assertFalse(it.file.startswith("tests/"))
                self.assertNotIn("_bugfixmas_repro.py", it.file)
                self.assertNotIn("test_secret_hidden_eval_check", it.snippet)
            self.assertNotIn("test_secret_hidden_eval_check", pack.text)
            self.assertNotIn("_bugfixmas_repro.py", pack.text)

            # Unresolved counts populated for Router Featurizer
            self.assertGreaterEqual(pack.unresolved_counts["callers_outside"], 1)
            self.assertGreaterEqual(pack.unresolved_counts["overrides_outside"], 1)
            self.assertEqual(pack.unresolved_counts["traceback_frames_outside"], 1)
            self.assertEqual(pack.unresolved_counts["min_ast_hops_tb_to_edit"], 1)

    def test_ambiguity_cap_and_unknown_accounting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "target.py").write_text(
                "class Child(MissingExternalBase):\n"
                "    def dispatch(self, x):\n"
                "        return unresolved_external_helper(x)\n",
                encoding="utf-8",
            )
            # Create 6 separate callers of `dispatch` across files -> must trigger ambiguity cap (<=3)
            for i in range(6):
                (pkg / f"caller_{i}.py").write_text(
                    f"def invoke_{i}(obj, x):\n    return obj.dispatch(x)\n",
                    encoding="utf-8",
                )

            snap = _StubSnapshot(
                att0_patch=(
                    "diff --git a/pkg/target.py b/pkg/target.py\n"
                    "--- a/pkg/target.py\n"
                    "+++ b/pkg/target.py\n"
                    "@@ -2,2 +2,2 @@ class Child(MissingExternalBase):\n"
                    "-        return unresolved_external_helper(x)\n"
                    "+        return unresolved_external_helper(x + 1)\n"
                ),
                feedback_ctx="AssertionError: wrong output",
            )
            pack = build_structural_slice(root, snap, token_cap=1200)
            caller_items = [it for it in pack.items if it.relation == "caller"]
            self.assertLessEqual(len(caller_items), 3)
            self.assertGreaterEqual(pack.n_ambiguous, 1)
            self.assertIn("ambiguous(n=6)", pack.text)
            # MissingExternalBase + unresolved_external_helper + missing repo traceback => n_unknown >= 3
            self.assertGreaterEqual(pack.n_unknown, 3)

    def test_strict_token_cap_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_demo_repo(root)
            snap = _StubSnapshot(
                search_candidate_files=["src/demo/rules/spacing.py"],
                att0_patch=(
                    "diff --git a/src/demo/rules/spacing.py b/src/demo/rules/spacing.py\n"
                    "--- a/src/demo/rules/spacing.py\n"
                    "+++ b/src/demo/rules/spacing.py\n"
                    "@@ -5,3 +5,3 @@\n"
                    "-        mode = self.cfg.get('preserve_scalar_types')\n"
                    "+        mode = False\n"
                ),
                feedback_ctx=(
                    'File "/tmp/wt/src/demo/rules/runner.py", line 7, in run_spacing_pipeline\n'
                    "AssertionError: boom\n"
                ),
            )
            p1 = build_structural_slice(root, snap, token_cap=220)
            p2 = build_structural_slice(root, snap, token_cap=220)
            self.assertEqual(p1.text, p2.text)
            self.assertLessEqual(p1.est_tokens, 220)

            lex1 = build_lexical_slice(root, snap, token_cap=220)
            lex2 = build_lexical_slice(root, snap, token_cap=220)
            self.assertEqual(lex1.text, lex2.text)
            self.assertLessEqual(lex1.est_tokens, 220)

    def test_zero_leakage_blocks_hidden_terms_and_path_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp)
            wt = outer / "worktree"
            wt.mkdir()
            (outer / "secret_outside.py").write_text("SECRET_TOKEN = 'leak'\n", encoding="utf-8")
            _build_demo_repo(wt)

            # Inject a poisoned file containing the blocked hidden test name
            (wt / "src" / "demo" / "rules" / "poison.py").write_text(
                "def helper_touching_secret(seg):\n"
                "    # test_hidden_oracle_fn\n"
                "    return seg.indent_budget\n",
                encoding="utf-8",
            )
            snap = _StubSnapshot(
                search_candidate_files=["../secret_outside.py", "tests/test_spacing.py", "src/demo/rules/spacing.py"],
                att0_patch=(
                    "diff --git a/src/demo/rules/spacing.py b/src/demo/rules/spacing.py\n"
                    "--- a/src/demo/rules/spacing.py\n"
                    "+++ b/src/demo/rules/spacing.py\n"
                    "@@ -7,1 +7,1 @@\n"
                    "-            val = normalize_scalar_value(self.indent_budget)\n"
                    "+            val = self.indent_budget\n"
                ),
                feedback_ctx=(
                    'File "../secret_outside.py", line 1, in <module>\n'
                    'File "tests/test_spacing.py", line 2, in test_secret_hidden_eval_check\n'
                    "AssertionError: test_hidden_oracle_fn failed\n"
                ),
            )
            blocked = ["test_hidden_oracle_fn", "test_secret_hidden_eval_check"]
            spack = build_structural_slice(wt, snap, token_cap=1200, blocked_terms=blocked)
            lpack = build_lexical_slice(wt, snap, token_cap=1200, blocked_terms=blocked)

            for pack in (spack, lpack):
                self.assertNotIn("secret_outside", pack.text)
                self.assertNotIn("SECRET_TOKEN", pack.text)
                self.assertNotIn("test_spacing.py", pack.text)
                self.assertNotIn("test_hidden_oracle_fn", pack.text)
                self.assertNotIn("test_secret_hidden_eval_check", pack.text)

    def test_syntax_error_in_neighbor_file_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_demo_repo(root)
            (root / "src" / "demo" / "rules" / "broken.py").write_text("def oops(:\n", encoding="utf-8")
            idx = CurrentRepoIndex(root, anchor_files=["src/demo/rules/spacing.py"])
            self.assertGreaterEqual(idx.parse_errors, 1)
            self.assertGreater(len(idx.symbols), 0)

    def test_lexical_slice_parity_and_relation_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _build_demo_repo(root)
            snap = _StubSnapshot(
                loc_report="normalize_scalar_value preserve_scalar_types",
                att0_patch=(
                    "diff --git a/src/demo/rules/spacing.py b/src/demo/rules/spacing.py\n"
                    "--- a/src/demo/rules/spacing.py\n"
                    "+++ b/src/demo/rules/spacing.py\n"
                    "@@ -5,2 +5,2 @@\n"
                    "-        mode = self.cfg.get('preserve_scalar_types')\n"
                    "+        mode = None\n"
                ),
                feedback_ctx="AssertionError: preserve_scalar_types failed in run_spacing_pipeline",
            )
            lpack = build_lexical_slice(root, snap, token_cap=900)
            self.assertIsInstance(lpack, EvidencePack)
            self.assertGreater(len(lpack.items), 0)
            self.assertTrue(all(it.relation == "lexical" for it in lpack.items))
            self.assertLessEqual(lpack.est_tokens, 900)

    def test_import_aliased_base_class_override_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "base.py").write_text(
                "class AbstractRule:\n"
                "    def check_node(self, node):\n"
                "        return True\n",
                encoding="utf-8",
            )
            (pkg / "child.py").write_text(
                "from pkg.base import AbstractRule as _AR\n"
                "class ConcreteRule(_AR):\n"
                "    def check_node(self, node):\n"
                "        return False\n",
                encoding="utf-8",
            )
            snap = _StubSnapshot(
                att0_patch=(
                    "diff --git a/pkg/child.py b/pkg/child.py\n"
                    "--- a/pkg/child.py\n"
                    "+++ b/pkg/child.py\n"
                    "@@ -3,2 +3,2 @@ class ConcreteRule(_AR):\n"
                    "-        return False\n"
                    "+        return node is not None\n"
                ),
            )
            pack = build_structural_slice(root, snap, token_cap=1000)
            override_items = [it for it in pack.items if it.relation == "override"]
            self.assertEqual(len(override_items), 1)
            self.assertEqual(override_items[0].dst, "AbstractRule.check_node")
            self.assertEqual(override_items[0].file, "pkg/base.py")

    def test_v2_nested_function_enclosing_scope_and_nameerror_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            # Build a long file (> 160 lines) with top-level imports, outer func, nested inner func, and distant class
            padding = "\n".join(f"    # pad line {i}" for i in range(95))
            tail_padding = "\n".join(f"# tail pad line {i}" for i in range(55))
            (pkg / "mod.py").write_text(
                "from pkg.errors import CustomError\n"
                "import math\n\n"
                "class Mod:\n"
                "    @classmethod\n"
                "    def eval(cls, p, q):\n"
                "        from pkg.helpers import gcd\n"
                f"{padding}\n"
                "        def doit(a, b):\n"
                "            return gcd(a, b)\n"
                "        return doit(p, q)\n\n"
                f"{tail_padding}\n"
                "class SymPyPrinter:\n"
                "    def _print_Not(self, e):\n"
                "        return f'not ({e})'\n",
                encoding="utf-8",
            )
            # att0 edited nested function `doit` around line 104 (far below L1 imports and L6 Mod.eval header!)
            snap = _StubSnapshot(
                loc_report="Root cause in pkg/mod.py: Mod.eval and SymPyPrinter",
                att0_patch=(
                    "diff --git a/pkg/mod.py b/pkg/mod.py\n"
                    "--- a/pkg/mod.py\n"
                    "+++ b/pkg/mod.py\n"
                    "@@ -103,2 +103,2 @@\n"
                    "-        def doit(a, b):\n"
                    "-            return gcd(a, b)\n"
                    "+        def doit(a, b):\n"
                    "+            return PolynomialError\n"
                ),
                feedback_ctx="NameError: name 'PolynomialError' is not defined",
            )
            pack = build_structural_slice(root, snap, token_cap=1200)
            rels = {it.relation for it in pack.items}
            self.assertIn("module_imports", rels)
            self.assertIn("enclosing_scope", rels)
            self.assertIn("same_file_symbol", rels)
            self.assertIn("from pkg.helpers import gcd", pack.text)
            self.assertIn("class SymPyPrinter", pack.text)

    def test_v2_idf_filters_ubiquitous_attributes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "anchor.py").write_text(
                "def compute(x):\n"
                "    return (x.common_prop, x.rare_contract_field)\n",
                encoding="utf-8",
            )
            (pkg / "rare_prod.py").write_text(
                "class Holder:\n"
                "    def __init__(self):\n"
                "        self.rare_contract_field = 42\n",
                encoding="utf-8",
            )
            # 12 noisy readers of `common_prop` -> must be IDF-filtered out so `rare_contract_field` survives!
            for i in range(12):
                (pkg / f"noise_{i}.py").write_text(
                    f"def noise_{i}(obj):\n    return obj.common_prop\n",
                    encoding="utf-8",
                )
            snap = _StubSnapshot(
                att0_patch=(
                    "diff --git a/pkg/anchor.py b/pkg/anchor.py\n"
                    "--- a/pkg/anchor.py\n"
                    "+++ b/pkg/anchor.py\n"
                    "@@ -1,2 +1,2 @@\n"
                    "-    return (x.common_prop, x.rare_contract_field)\n"
                    "+    return (x.common_prop, x.rare_contract_field + 1)\n"
                ),
            )
            pack = build_structural_slice(root, snap, token_cap=1200)
            self.assertIn("rare_contract_field", pack.text)
            self.assertNotIn("attr:common_prop", pack.text)

    def test_v3_scope_complete_promotes_nested_and_omits_filler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "core.py").write_text(
                "import math\n\n"
                "def outer_solver(x):\n"
                "    local_scale = 2\n"
                "    def inner_step(v):\n"
                "        return v * local_scale\n"
                "    return inner_step(x)\n",
                encoding="utf-8",
            )
            (pkg / "distractor.py").write_text(
                "from pkg.core import outer_solver\n"
                "def unrelated_caller(z):\n"
                "    return outer_solver(z)\n",
                encoding="utf-8",
            )
            snap = _StubSnapshot(
                search_candidate_files=["pkg/core.py"],
                att0_patch=(
                    "diff --git a/pkg/core.py b/pkg/core.py\n"
                    "--- a/pkg/core.py\n"
                    "+++ b/pkg/core.py\n"
                    "@@ -5,2 +5,2 @@\n"
                    "-        return v * local_scale\n"
                    "+        return v + local_scale\n"
                ),
                feedback_ctx="NameError: name 'math' is not defined",
            )
            pack = build_scope_complete_slice(root, snap, token_cap=1200)
            self.assertIn("def outer_solver(x):", pack.text)
            self.assertIn("def inner_step(v):", pack.text)
            self.assertIn("import math", pack.text)
            self.assertNotIn("3: def outer_solver", pack.text)
            self.assertNotIn("unrelated_caller", pack.text)
            self.assertLessEqual(pack.est_tokens, 1200)

    def test_v3_scope_complete_zero_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp)
            wt = outer / "wt"
            wt.mkdir()
            (outer / "secret_outside.py").write_text("SECRET_OUTSIDE = 1\n", encoding="utf-8")
            (wt / "pkg").mkdir()
            (wt / "tests").mkdir()
            (wt / "pkg" / "mod.py").write_text(
                "def clean_fn(x):\n    return x + 1\n\n"
                "def poisoned_fn(x):\n    # test_hidden_secret_case\n    return x\n",
                encoding="utf-8",
            )
            (wt / "tests" / "test_mod.py").write_text("def test_hidden_secret_case(): assert True\n", encoding="utf-8")
            snap = _StubSnapshot(
                search_candidate_files=["../secret_outside.py", "tests/test_mod.py", "pkg/mod.py"],
                loc_report="LINE: 5",
                feedback_ctx='File "tests/test_mod.py", line 1, in test_hidden_secret_case\nAssertionError',
            )
            pack = build_scope_complete_slice(wt, snap, token_cap=1200, blocked_terms=["test_hidden_secret_case"])
            self.assertNotIn("SECRET_OUTSIDE", pack.text)
            self.assertNotIn("test_hidden_secret_case", pack.text)
            self.assertNotIn("tests/test_mod.py", pack.text)


if __name__ == "__main__":
    unittest.main()
