"""Stage 3 M2 unit & end-to-end git-worktree tests for `scripts/mine_native_tasks.py`.

Compatible with both `pytest` and `python3 -m unittest`.
"""

from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

import scripts.mine_native_tasks as miner


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _create_synthetic_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True)
    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test User")

    pkg = repo_dir / "src" / "miniapp"
    tests = repo_dir / "tests"
    pkg.mkdir(parents=True)
    tests.mkdir(parents=True)
    (pkg / "__init__.py").write_text("from .calc import compute_tax, parse_rate\n", encoding="utf-8")
    (pkg / "calc.py").write_text(
        "def compute_tax(amount, rate):\n"
        "    return amount * rate + 1\n"
        "\n"
        "def parse_rate(raw):\n"
        "    return float(raw)\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "import unittest\n"
        "from miniapp.calc import compute_tax, parse_rate\n"
        "\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_baseline(self):\n"
        "        self.assertEqual(parse_rate('0.5'), 0.5)\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "initial buggy repo")

    # Commit 2: valid bug fix #421 on compute_tax (MUST BE ACCEPTED)
    (pkg / "calc.py").write_text(
        "def compute_tax(amount, rate):\n"
        "    return round(amount * rate, 2)\n"
        "\n"
        "def parse_rate(raw):\n"
        "    return float(raw)\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "import unittest\n"
        "from miniapp.calc import compute_tax, parse_rate\n"
        "\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_baseline(self):\n"
        "        self.assertEqual(parse_rate('0.5'), 0.5)\n"
        "\n"
        "    def test_compute_tax_precision(self):\n"
        "        self.assertEqual(compute_tax(100, 0.15), 15.0)\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "fix compute_tax off-by-one bug (#421)")

    # Commit 3: duplicate PR #421 on same function (MUST BE REJECTED by PR/file::func dedup)
    (pkg / "calc.py").write_text(
        "def compute_tax(amount, rate):\n"
        "    if amount < 0:\n"
        "        raise ValueError('negative')\n"
        "    return round(amount * rate, 2)\n"
        "\n"
        "def parse_rate(raw):\n"
        "    return float(raw)\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "import unittest\n"
        "from miniapp.calc import compute_tax, parse_rate\n"
        "\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_baseline(self):\n"
        "        self.assertEqual(parse_rate('0.5'), 0.5)\n"
        "\n"
        "    def test_compute_tax_precision(self):\n"
        "        self.assertEqual(compute_tax(100, 0.15), 15.0)\n"
        "\n"
        "    def test_compute_tax_negative(self):\n"
        "        with self.assertRaises(ValueError):\n"
        "            compute_tax(-1, 0.15)\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "reject negative amount in compute_tax (#421)")

    # Commit 4: docs-only commit (MUST BE SKIPPED)
    (repo_dir / "README.md").write_text("# miniapp\n", encoding="utf-8")
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "docs: add readme")

    # Commit 5: non-failing test on base commit (MUST BE REJECTED by base gate)
    (pkg / "calc.py").write_text(
        "def compute_tax(amount, rate):\n"
        "    if amount < 0:\n"
        "        raise ValueError('negative')\n"
        "    return round(amount * rate, 2)\n"
        "\n"
        "def parse_rate(raw):\n"
        "    val = float(raw)\n"
        "    return val\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "import unittest\n"
        "from miniapp.calc import compute_tax, parse_rate\n"
        "\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_baseline(self):\n"
        "        self.assertEqual(parse_rate('0.5'), 0.5)\n"
        "\n"
        "    def test_compute_tax_precision(self):\n"
        "        self.assertEqual(compute_tax(100, 0.15), 15.0)\n"
        "\n"
        "    def test_compute_tax_negative(self):\n"
        "        with self.assertRaises(ValueError):\n"
        "            compute_tax(-1, 0.15)\n"
        "\n"
        "    def test_always_true(self):\n"
        "        self.assertEqual(parse_rate('1.0'), 1.0)\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "refactor parse_rate (#422)")

    # Commit 6: valid bug fix #425 on parse_rate handling trailing % (MUST BE ACCEPTED)
    (pkg / "calc.py").write_text(
        "def compute_tax(amount, rate):\n"
        "    if amount < 0:\n"
        "        raise ValueError('negative')\n"
        "    return round(amount * rate, 2)\n"
        "\n"
        "def parse_rate(raw):\n"
        "    s = str(raw).strip()\n"
        "    if s.endswith('%'):\n"
        "        return float(s[:-1]) / 100.0\n"
        "    return float(s)\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "import unittest\n"
        "from miniapp.calc import compute_tax, parse_rate\n"
        "\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_baseline(self):\n"
        "        self.assertEqual(parse_rate('0.5'), 0.5)\n"
        "\n"
        "    def test_compute_tax_precision(self):\n"
        "        self.assertEqual(compute_tax(100, 0.15), 15.0)\n"
        "\n"
        "    def test_compute_tax_negative(self):\n"
        "        with self.assertRaises(ValueError):\n"
        "            compute_tax(-1, 0.15)\n"
        "\n"
        "    def test_always_true(self):\n"
        "        self.assertEqual(parse_rate('1.0'), 1.0)\n"
        "\n"
        "    def test_parse_rate_percent(self):\n"
        "        self.assertAlmostEqual(parse_rate('25%'), 0.25)\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-m", "fix parse_rate percent handling in src/miniapp/calc.py (#425)")


class TestMineNativeTasks(unittest.TestCase):
    def test_sanitize_problem_statement_strips_paths_and_tests(self) -> None:
        stmt = miner.sanitize_problem_statement(
            "sqlfluff",
            "Fix bug in src/sqlfluff/core/errors.py for test_rule_crash (#9999)",
            "Signed-off-by: Dev\nCo-authored-by: Bot\nHandle nested templated exceptions cleanly.\nSee src/foo.py",
            ["test_rule_crash"],
        )
        self.assertNotIn("src/sqlfluff/core/errors.py", stmt)
        self.assertNotIn("src/foo.py", stmt)
        self.assertNotIn("test_rule_crash", stmt)
        self.assertNotIn("Signed-off-by", stmt)
        self.assertIn("Handle nested templated exceptions cleanly.", stmt)

    def test_mine_end_to_end_with_dedup_and_2x_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos_dir = root / "repos"
            _create_synthetic_git_repo(repos_dir / "miniapp")
            out_dir = root / "out"
            out_dir.mkdir()
            acc_path = out_dir / "accepted.jsonl"
            rej_path = out_dir / "rejected.jsonl"
            exclusions = {"task_ids": set(), "commits": set(), "pr_keys": set(), "file_func_keys": set()}

            accepted = miner.mine_single_repo(
                repo_name="miniapp",
                repos_dir=repos_dir,
                repo_root=root,
                quota=5,
                scan_limit=50,
                timeout_sec=20,
                exclusions=exclusions,
                out_accepted_path=acc_path,
                out_rejected_path=rej_path,
                write_lock=threading.Lock(),
                already_seen_commits=set(),
                existing_accepted_for_repo=[],
                explicit_python=sys.executable,
                use_unittest_fallback=True,
            )

            # Should accept #425 (newest) and #421 (only ONE of the two #421 commits -> dedup works!)
            # Should reject #422 (non-failing base test) and docs commit!
            tids = [r["task_id"] for r in accepted]
            self.assertEqual(len(accepted), 2, f"Expected exactly 2 accepted tasks, got {tids}")
            self.assertIn("miniapp__miniapp-425", tids)
            self.assertIn("miniapp__miniapp-421", tids)

            # Verify zero path leakage in mined problem_statement for #425
            rec425 = next(r for r in accepted if r["task_id"] == "miniapp__miniapp-425")
            self.assertNotIn("src/miniapp/calc.py", rec425["problem_statement"])
            self.assertEqual(rec425["meta"]["verify_diag"]["gold1_rc"], 0)
            self.assertEqual(rec425["meta"]["verify_diag"]["gold2_rc"], 0)

            # Verify exported Python dataset module is valid syntax and contains both tasks
            out_py = out_dir / "native_mined_confirm_tasks.py"
            miner.export_dataset_python_module(out_py, accepted)
            tree = ast.parse(out_py.read_text(encoding="utf-8"))
            assigned = {
                n.target.id if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) else ""
                for n in tree.body
            }
            self.assertIn("NATIVE_MINED_CONFIRM_SPECS_RAW", assigned)
            self.assertIn("NATIVE_MINED_CONFIRM_GOLD_PATCHES", assigned)
            self.assertIn("NATIVE_MINED_CONFIRM_META", assigned)

    def test_load_existing_exclusions_on_project_dataset(self) -> None:
        # Locate either main repo root or sandbox inputs mirror
        candidates = [
            Path(__file__).resolve().parents[1],
            Path("/home/eternity/swe_bench_b/stage3_b_work/inputs"),
        ]
        root = next((c for c in candidates if (c / "src" / "dataset" / "native_holdout_ext20_tasks.py").exists()), None)
        if root is None:
            self.skipTest("dataset specs not present")
        ex = miner.load_existing_exclusions(root)
        self.assertGreaterEqual(len(ex["task_ids"]), 55)
        self.assertIn("sqlfluff__sqlfluff-9244", ex["task_ids"])
        self.assertIn("sqlfluff#9244", ex["pr_keys"])
        self.assertGreaterEqual(len(ex["commits"]), 50)


if __name__ == "__main__":
    unittest.main()
