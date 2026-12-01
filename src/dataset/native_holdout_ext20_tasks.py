"""第一段任务 2：新增 20 道跨四仓库 100% 原生历史留出真题（sympy 8 + requests 4 + sqlfluff 4 + astropy 4）。

与既有 `NATIVE_HIST_HOLDOUT_15_IDS` 零交集合并形成 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35），
总确定性题库扩至 99 题（其中 55 道 100% 零人工注入原生历史 `base_commit` 真题）。
所有 20 题均已 100% 通过确定性黄金补丁门禁（空补丁必挂 -> 官方 gold_patch 必过）。
"""

from __future__ import annotations

from src.dataset.cross_repo_native_historical_tasks import (
    CROSS_REPO_NATIVE_GOLD_PATCHES,
    CROSS_REPO_NATIVE_HIST_15_TASKS,
    NATIVE_HIST_HOLDOUT_15_IDS,
    NATIVE_HIST_TRAIN_20_IDS,
    NATIVE_HISTORICAL_35_GOLD_PATCHES,
    NATIVE_HISTORICAL_35_TASKS,
)
from src.dataset.f2p_patch_evaluator import (
    DEFAULT_F2P_TASKS,
    EXTENDED_STRATIFIED_24_TASKS,
    F2PPatchEvaluator,
    F2PTaskSpec,
    SWEBENCH_HISTORICAL_TASKS,
)

NATIVE_HOLDOUT_EXT20_SPECS_RAW: list[dict] = [{'anchor_hint': '_eval_inverse',
  'base_commit': '410277478e711376b2f25a9e161be9e1cecc6c4c',
  'extra_relpaths': (),
  'fix_commit': 'b1e66de20261664dbd5ae1ff409fa7ed8db509a7',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/matrices/sparse.py`): matrices: fix '
                       'SparseMatrix.applyfunc on zero entries.',
  'pytest_args': ['sympy/matrices/tests/test_sparse.py', '-k', 'test_sparse_applyfunc'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/matrices/sparse.py',
  'task_id': 'sympy__sympy-cb1e66de',
  'test_patch': 'diff --git a/sympy/matrices/tests/test_sparse.py b/sympy/matrices/tests/test_sparse.py\n'
                'index 1b154ef4b9..750788b913 100644\n'
                '--- a/sympy/matrices/tests/test_sparse.py\n'
                '+++ b/sympy/matrices/tests/test_sparse.py\n'
                '@@ -1,8 +1,9 @@\n'
                ' from __future__ import annotations\n'
                '-from sympy.core.numbers import (Float, I, Rational)\n'
                '+from sympy.core.numbers import (Float, I, Rational, pi)\n'
                ' from sympy.core.singleton import S\n'
                ' from sympy.core.symbol import (Symbol, symbols)\n'
                ' from sympy.functions.elementary.complexes import Abs\n'
                '+from sympy.functions.elementary.trigonometric import cos\n'
                ' from sympy.polys.polytools import Poly\n'
                ' from sympy.matrices import \\\n'
                '     Matrix, MutableSparseMatrix, ImmutableSparseMatrix, SparseMatrix, eye, \\\n'
                '@@ -750,3 +751,13 @@ def test_hermitian():\n'
                '     assert a.is_hermitian is None\n'
                '     a[0, 1] = a[1, 0]*I\n'
                '     assert a.is_hermitian is False\n'
                '+\n'
                '+\n'
                '+def test_sparse_applyfunc():\n'
                '+    m = SparseMatrix([[0, 5], [0, 0]])\n'
                '+    assert m.applyfunc(lambda x: x + 1) == SparseMatrix([[1, 6], [1, 1]])\n'
                '+    assert m.applyfunc(lambda x: 2*x) == SparseMatrix([[0, 10], [0, 0]])\n'
                '+    assert m.applyfunc(lambda x: x - 5).todok() == {(0, 0): -5, (1, 0): -5, (1, 1): -5}\n'
                '+\n'
                '+    im = ImmutableSparseMatrix([[0, pi], [0, 0]])\n'
                '+    assert im.applyfunc(cos) == ImmutableSparseMatrix([[1, -1], [1, 1]])\n'},
 {'anchor_hint': '_sorted_factors',
  'base_commit': '2542c76f562a5a52444e22868a463c7aafa4c4a3',
  'extra_relpaths': (),
  'fix_commit': '62e9cfc7f1d9598508720310f4f4717e9716721c',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/polys/polytools.py`): Fix '
                       'factor_list/sqf_list sorting. (#31197).',
  'pytest_args': ['sympy/polys/tests/test_polytools.py', '-k', 'test_factor_list_symbolic_powers'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/polys/polytools.py',
  'task_id': 'sympy__sympy-31197',
  'test_patch': 'diff --git a/sympy/polys/tests/test_polytools.py b/sympy/polys/tests/test_polytools.py\n'
                'index e5391f4a98..5367a3e02d 100644\n'
                '--- a/sympy/polys/tests/test_polytools.py\n'
                '+++ b/sympy/polys/tests/test_polytools.py\n'
                '@@ -4455,3 +4455,10 @@ def test_PurePoly_without_generator_from_coefficients():\n'
                ' \n'
                '     # Poly continues to require an explicit generator for coefficient lists.\n'
                '     raises(GeneratorsNeeded, lambda: Poly([1, 0]))\n'
                '+\n'
                '+\n'
                '+def test_factor_list_symbolic_powers():\n'
                '+    f = 2*x**y*(x + 1)**2\n'
                '+    expected = (2, [(x + 1, 2), (x, y)])\n'
                '+    assert factor_list(f) == expected\n'
                '+    assert sqf_list(f) == expected\n'},
 {'anchor_hint': 'solve_least_squares',
  'base_commit': 'f5084ccc9da1bd11590a4f2dd360fa1d01e71e14',
  'extra_relpaths': (),
  'fix_commit': '76869de47a2dc5cb527e4e5cc360be72cba6f322',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/matrices/sparse.py`): fix(matrices): '
                       'use self.H instead of self.T in SparseMatrix.solve_least_squares.',
  'pytest_args': ['sympy/matrices/tests/test_sparse.py', '-k', 'test_sparse_solve'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/matrices/sparse.py',
  'task_id': 'sympy__sympy-c76869de',
  'test_patch': 'diff --git a/sympy/matrices/tests/test_sparse.py b/sympy/matrices/tests/test_sparse.py\n'
                'index 970a0e508e..1b154ef4b9 100644\n'
                '--- a/sympy/matrices/tests/test_sparse.py\n'
                '+++ b/sympy/matrices/tests/test_sparse.py\n'
                '@@ -677,6 +677,12 @@ def test_sparse_solve():\n'
                '     assert A*s == A[:, 0]\n'
                "     s = A.solve_least_squares(A[:, 0], 'LDL')\n"
                '     assert A*s == A[:, 0]\n'
                '+    # Complex matrices must use the conjugate transpose (self.H), not self.T\n'
                '+    Ac = SparseMatrix([[1], [S.ImaginaryUnit]])\n'
                '+    bc = SparseMatrix([1, 1])\n'
                "+    sc = Ac.solve_least_squares(bc, 'LDL')\n"
                '+    assert sc == SparseMatrix([(1 - S.ImaginaryUnit)/2])\n'
                '+    assert (Ac*sc - bc).norm() == 1\n'
                ' \n'
                ' \n'
                ' def test_lower_triangular_solve():\n'},
 {'anchor_hint': '_print_Derivative',
  'base_commit': 'df03839ae85f76a7a659a006fc767e100cfcd7ae',
  'extra_relpaths': (),
  'fix_commit': 'dfbf10ed7df122dbc5379127ec76179560bf04de',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/printing/mathml.py`): printing: correct '
                       'MathML derivative denominator powers (#31175).',
  'pytest_args': ['sympy/printing/tests/test_mathml.py',
                  '-k',
                  'test_presentation_mathml_derivative_denominator_powers'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/printing/mathml.py',
  'task_id': 'sympy__sympy-31175',
  'test_patch': 'diff --git a/sympy/printing/tests/test_mathml.py b/sympy/printing/tests/test_mathml.py\n'
                'index bb7c377ba7..21d4483590 100644\n'
                '--- a/sympy/printing/tests/test_mathml.py\n'
                '+++ b/sympy/printing/tests/test_mathml.py\n'
                '@@ -770,7 +770,24 @@ def test_print_derivative():\n'
                '     assert mathml(d) == \\\n'
                '         '
                "'<apply><partialdiff/><bvar><ci>y</ci><ci>z</ci><degree><cn>2</cn></degree><ci>x</ci><ci>z</ci><ci>x</ci></bvar><apply><f/><ci>x</ci><ci>y</ci><ci>z</ci></apply></apply>'\n"
                "     assert mathml(d, printer='presentation') == \\\n"
                '-        '
                "'<mrow><mfrac><mrow><msup><mo>&#x2202;</mo><mn>6</mn></msup></mrow><mrow><mo>&#x2202;</mo><mi>y</mi><msup><mo>&#x2202;</mo><mn>2</mn></msup><mi>z</mi><mo>&#x2202;</mo><mi>x</mi><mo>&#x2202;</mo><mi>z</mi><mo>&#x2202;</mo><mi>x</mi></mrow></mfrac><mrow><mi>f</mi><mrow><mo>(</mo><mi>x</mi><mo>,</mo><mi>y</mi><mo>,</mo><mi>z</mi><mo>)</mo></mrow></mrow></mrow>'\n"
                '+        '
                "'<mrow><mfrac><mrow><msup><mo>&#x2202;</mo><mn>6</mn></msup></mrow><mrow><mo>&#x2202;</mo><mi>y</mi><mo>&#x2202;</mo><msup><mi>z</mi><mn>2</mn></msup><mo>&#x2202;</mo><mi>x</mi><mo>&#x2202;</mo><mi>z</mi><mo>&#x2202;</mo><mi>x</mi></mrow></mfrac><mrow><mi>f</mi><mrow><mo>(</mo><mi>x</mi><mo>,</mo><mi>y</mi><mo>,</mo><mi>z</mi><mo>)</mo></mrow></mrow></mrow>'\n"
                '+\n'
                '+\n'
                '+def test_presentation_mathml_derivative_denominator_powers():\n'
                "+    f = Function('f')\n"
                '+    for expr, denominator in [\n'
                "+        (Derivative(f(x), x), '<mrow><mo>&dd;</mo><mi>x</mi></mrow>'),\n"
                '+        (Derivative(f(x), (x, 2)),\n'
                "+         '<mrow><mo>&dd;</mo><msup><mi>x</mi><mn>2</mn></msup></mrow>'),\n"
                '+        (Derivative(f(x, y), (x, 2), y),\n'
                "+         '<mrow><mo>&#x2202;</mo><mi>y</mi><mo>&#x2202;</mo>'\n"
                "+         '<msup><mi>x</mi><mn>2</mn></msup></mrow>'),\n"
                '+        (Derivative(f(x, y), (x, 2), (y, 3)),\n'
                "+         '<mrow><mo>&#x2202;</mo><msup><mi>y</mi><mn>3</mn></msup>'\n"
                "+         '<mo>&#x2202;</mo><msup><mi>x</mi><mn>2</mn></msup></mrow>'),\n"
                '+    ]:\n'
                '+        fraction = mpp._print(expr).childNodes[0]\n'
                '+        assert fraction.childNodes[1].toxml() == denominator\n'
                ' \n'
                ' \n'
                ' def test_presentation_mathml_limits():\n'},
 {'anchor_hint': '_print_Relational',
  'base_commit': '2ee20313984031d2a727a920395d4053cd73f171',
  'extra_relpaths': (),
  'fix_commit': 'a1cc8de17010ef448b17de416355d69a7eda1c67',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/printing/pycode.py`): printing: fix '
                       'Boolean Not spacing in SymPyPrinter.',
  'pytest_args': ['sympy/printing/tests/test_pycode.py', '-k', 'test_sympyprinter_not'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/printing/pycode.py',
  'task_id': 'sympy__sympy-ca1cc8de',
  'test_patch': 'diff --git a/sympy/printing/tests/test_pycode.py b/sympy/printing/tests/test_pycode.py\n'
                'index 227afef9ee..4de6b2bc24 100644\n'
                '--- a/sympy/printing/tests/test_pycode.py\n'
                '+++ b/sympy/printing/tests/test_pycode.py\n'
                '@@ -24,6 +24,7 @@\n'
                ' from sympy.tensor.array.expressions.array_expressions import ArraySymbol, ArrayDiagonal, '
                'ArrayContraction, ZeroArray, OneArray\n'
                ' from sympy.external import import_module\n'
                ' from sympy.functions.special.gamma_functions import loggamma\n'
                '+from sympy.utilities.lambdify import lambdify\n'
                ' \n'
                ' \n'
                ' \n'
                '@@ -573,3 +574,29 @@ def test_piecewise_assign_to():\n'
                ' \n'
                "     assert pyprint == 'x = ((a + b) if c else (0))'\n"
                "     assert symprint == 'x = ((a + b) if c else (0))'\n"
                '+\n'
                '+\n'
                '+def test_sympyprinter_not():\n'
                '+    prntr = SymPyPrinter()\n'
                '+    pyprntr = PythonCodePrinter()\n'
                '+\n'
                "+    assert prntr.doprint(Not(x)) == 'not x'\n"
                "+    assert prntr.doprint(Not(x, evaluate=False)) == 'not x'\n"
                "+    assert prntr.doprint(Not(And(x, y))) == 'not (x and y)'\n"
                "+    assert prntr.doprint(Not(And(x, y), evaluate=False)) == 'not (x and y)'\n"
                "+    assert prntr.doprint(Not(Or(x, y))) == 'not (x or y)'\n"
                "+    assert prntr.doprint(Not(Or(x, y), evaluate=False)) == 'not (x or y)'\n"
                "+    assert prntr.doprint(Not(Not(x, evaluate=False), evaluate=False)) == 'not (not x)'\n"
                "+    assert prntr.doprint(Not(x > y)) == '(x <= y)'\n"
                "+    assert prntr.doprint(Not(x > y, evaluate=False)) == 'not ((x > y))'\n"
                '+\n'
                '+    assert prntr.doprint(Not(x)) == pyprntr.doprint(Not(x))\n'
                '+    assert prntr.doprint(Not(And(x, y))) == pyprntr.doprint(Not(And(x, y)))\n'
                '+\n'
                "+    f = lambdify(x, Not(x), 'sympy')\n"
                '+    assert f(True) is False\n'
                '+    assert f(False) is True\n'
                '+\n'
                "+    f2 = lambdify((x, y), Not(And(x, y)), 'sympy')\n"
                '+    assert f2(True, True) is False\n'
                '+    assert f2(True, False) is True\n'},
 {'anchor_hint': 'crt',
  'base_commit': '70145823b48fec69f83a3e793ea544843d15e06f',
  'extra_relpaths': (),
  'fix_commit': '18ea603fd60690c0409e90a78fe2f65388121329',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/ntheory/modular.py`): ntheory: fix '
                       'crt() returning wrong residue and modulus for non-coprime moduli (#31181).',
  'pytest_args': ['sympy/ntheory/tests/test_modular.py', '-k', 'test_crt_noncoprime_and_edge_cases'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/ntheory/modular.py',
  'task_id': 'sympy__sympy-31181',
  'test_patch': 'diff --git a/sympy/ntheory/tests/test_modular.py b/sympy/ntheory/tests/test_modular.py\n'
                'index c44ac88ff0..74c9c150c4 100644\n'
                '--- a/sympy/ntheory/tests/test_modular.py\n'
                '+++ b/sympy/ntheory/tests/test_modular.py\n'
                '@@ -18,6 +18,42 @@ def mcrt(m, v, r, symmetric=False):\n'
                '     assert crt([656, 350], [811, 133], symmetric=True) == (-56917, 114800)\n'
                ' \n'
                ' \n'
                '+def test_crt_noncoprime_and_edge_cases():\n'
                '+    # Issue #31177: non-coprime moduli where gf_crt satisfies all congruences\n'
                '+    assert crt([3, 6], [0, 3]) == (3, 6)\n'
                '+    assert crt([3, 6], [0, 3], symmetric=True) == (3, 6)\n'
                '+    assert crt([2, 4, 3], [0, 0, 1]) == (4, 12)\n'
                '+    assert crt([2, 4, 3], [0, 0, 1], symmetric=True) == (4, 12)\n'
                '+    assert crt([4, 6], [0, 0]) == (0, 12)\n'
                '+    assert crt([4, 6], [0, 0], symmetric=True) == (0, 12)\n'
                '+\n'
                '+    # Consistent and inconsistent non-coprime systems\n'
                '+    assert crt([3, 6], [2, 5]) == (5, 6)\n'
                '+    assert crt([3, 6], [2, 5], symmetric=True) == (-1, 6)\n'
                '+    assert crt([12, 6, 17], [3, 4, 2]) is None\n'
                '+\n'
                '+    # Negative and non-canonical residues with non-coprime moduli\n'
                '+    assert crt([3, 6], [-3, -3]) == (3, 6)\n'
                '+    assert crt([3, 6], [9, 15]) == (3, 6)\n'
                '+\n'
                '+    # Duplicate moduli (consistent and inconsistent)\n'
                '+    assert crt([5, 5], [0, 0]) == (0, 5)\n'
                '+    assert crt([5, 5], [2, 2]) == (2, 5)\n'
                '+    assert crt([5, 5], [2, 3]) is None\n'
                '+\n'
                '+    # Empty, singleton, and large pairwise-coprime inputs\n'
                '+    assert crt([], []) == (0, 1)\n'
                '+    assert crt([5], [2]) == (2, 5)\n'
                '+    assert crt([5], [4], symmetric=True) == (-1, 5)\n'
                '+    m1, m2 = 10**20 + 7, 10**20 + 9\n'
                '+    r, mod = crt([m1, m2], [12345, 67890])\n'
                '+    assert mod == m1 * m2\n'
                '+    assert r % m1 == 12345 and r % m2 == 67890\n'
                '+\n'
                '+    # Existing check=False semantics remain unchanged\n'
                '+    assert crt([12, 6, 17], [3, 4, 2], check=False) == (954, 1224)\n'
                '+\n'
                '+\n'
                ' def test_modular():\n'
                '     assert solve_congruence(*list(zip([3, 4, 2], [12, 35, 17]))) == (1719, 7140)\n'
                '     assert solve_congruence(*list(zip([3, 4, 2], [12, 6, 17]))) is None\n'},
 {'anchor_hint': 'bc_transpose',
  'base_commit': '02c63e794de784a5f9ccc71dbb7658ec3037d094',
  'extra_relpaths': (),
  'fix_commit': '78db9edea749c0c498666696fed1863b5e176df8',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/matrices/expressions/blockmatrix.py`): '
                       'matrices.expressions: fix bc_inverse() double-inverting BlockDiagMatrix.',
  'pytest_args': ['sympy/matrices/expressions/tests/test_blockmatrix.py',
                  '-k',
                  'test_block_collapse_blockdiag_inverse'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/matrices/expressions/blockmatrix.py',
  'task_id': 'sympy__sympy-c78db9ed',
  'test_patch': 'diff --git a/sympy/matrices/expressions/tests/test_blockmatrix.py '
                'b/sympy/matrices/expressions/tests/test_blockmatrix.py\n'
                'index d6bc33e6a4..349aa14f10 100644\n'
                '--- a/sympy/matrices/expressions/tests/test_blockmatrix.py\n'
                '+++ b/sympy/matrices/expressions/tests/test_blockmatrix.py\n'
                '@@ -387,9 +387,45 @@ def test_block_collapse_type():\n'
                '     assert bm1.T.__class__ == BlockDiagMatrix\n'
                '     assert block_collapse(bm1 - bm2).__class__ == BlockDiagMatrix\n'
                '     assert block_collapse(Inverse(bm1)).__class__ == BlockDiagMatrix\n'
                '+    assert block_collapse(Inverse(bm1)) == BlockDiagMatrix(\n'
                '+        ImmutableMatrix([1]), ImmutableMatrix([S.Half]))\n'
                '     assert block_collapse(Transpose(bm1)).__class__ == BlockDiagMatrix\n'
                '     assert bc_transpose(Transpose(bm1)).__class__ == BlockDiagMatrix\n'
                '     assert bc_inverse(Inverse(bm1)).__class__ == BlockDiagMatrix\n'
                '+    assert bc_inverse(Inverse(bm1)) == BlockDiagMatrix(\n'
                '+        ImmutableMatrix([1]), ImmutableMatrix([S.Half]))\n'
                '+\n'
                '+\n'
                '+def test_block_collapse_blockdiag_inverse():\n'
                '+    # Issue #31178: bc_inverse must invert expr.arg, not expr\n'
                "+    A, B, C, D = [MatrixSymbol(s, 2, 2) for s in 'ABCD']\n"
                '+\n'
                '+    M = BlockDiagMatrix(A, B)\n'
                '+    assert block_collapse(Inverse(M)) == BlockDiagMatrix(A.I, B.I)\n'
                '+    assert block_collapse(Inverse(M)) != M\n'
                '+\n'
                '+    M1 = BlockDiagMatrix(A, B)\n'
                '+    M2 = BlockDiagMatrix(C, D)\n'
                '+    assert block_collapse((M1 + M2).I) == BlockDiagMatrix((A + C).I, (B + D).I)\n'
                '+    assert block_collapse(Inverse(M1 * M2)) == BlockDiagMatrix(C.I * A.I, D.I * B.I)\n'
                '+\n'
                '+    # 1x1 BlockDiagMatrix\n'
                '+    BD1 = BlockDiagMatrix(A)\n'
                '+    assert block_collapse(Inverse(BD1)) == BlockDiagMatrix(A.I)\n'
                '+\n'
                '+    # Concrete numeric blocks\n'
                '+    N1 = BlockDiagMatrix(Matrix([[2, 0], [0, 3]]), Matrix([[4]]))\n'
                '+    N2 = BlockDiagMatrix(Matrix([[1, 0], [0, 1]]), Matrix([[1]]))\n'
                '+    assert block_collapse(Inverse(N1)).as_explicit() == N1.as_explicit().inv()\n'
                '+    assert block_collapse((N1 + N2).I).as_explicit() == (N1 + N2).as_explicit().inv()\n'
                '+    assert block_collapse(Inverse(N1 * N2)).as_explicit() == (N1 * '
                'N2).as_explicit().inv()\n'
                '+\n'
                '+    # Singular and non-square block-diagonal matrices raise NonInvertibleMatrixError\n'
                '+    N_sing = BlockDiagMatrix(Matrix([[1, 0], [0, 0]]), Matrix([[2]]))\n'
                '+    raises(NonInvertibleMatrixError, lambda: block_collapse(Inverse(N_sing)))\n'
                "+    P = MatrixSymbol('P', 2, 3)\n"
                "+    Q = MatrixSymbol('Q', 3, 2)\n"
                '+    raises(NonInvertibleMatrixError, lambda: block_collapse(Inverse(BlockDiagMatrix(P, '
                'Q))))\n'
                ' \n'
                ' def test_invalid_block_matrix():\n'
                '     raises(ValueError, lambda: BlockMatrix([\n'},
 {'anchor_hint': '_',
  'base_commit': '48070617c9e974ebb90fdb393da4fc6a39f8b4c6',
  'extra_relpaths': (),
  'fix_commit': '475d07861d9d13baa195ef031aa03f468f404f92',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/sets/handlers/union.py`): Handle '
                       'uncertain endpoint membership when simplifying interval unions (#31134).',
  'pytest_args': ['sympy/sets/tests/test_sets.py', '-k', 'test_union_interval_symbolic_endpoints'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/sets/handlers/union.py',
  'task_id': 'sympy__sympy-31134',
  'test_patch': 'diff --git a/sympy/sets/tests/test_sets.py b/sympy/sets/tests/test_sets.py\n'
                'index 840b75c86e..ce0ad3521b 100644\n'
                '--- a/sympy/sets/tests/test_sets.py\n'
                '+++ b/sympy/sets/tests/test_sets.py\n'
                '@@ -303,6 +303,16 @@ def test_union():\n'
                '     assert Union(S.Reals, S.Integers) == S.Reals\n'
                ' \n'
                ' \n'
                '+def test_union_interval_symbolic_endpoints():\n'
                '+    interval = Interval.open(-1, 1)\n'
                '+    for endpoint, closed_interval in (\n'
                '+            (-1, Interval.Ropen(-1, 1)), (1, Interval.Lopen(-1, 1))):\n'
                '+        result = Union(interval, FiniteSet(x, endpoint))\n'
                '+        assert result == Union(closed_interval, FiniteSet(x), evaluate=False)\n'
                '+        for value in (-2, -1, 0, 1, 2, I, -oo, oo):\n'
                '+            assert result.subs(x, value) == Union(interval, FiniteSet(value, endpoint))\n'
                '+\n'
                '+\n'
                ' def test_union_iter():\n'
                '     # Use Range because it is ordered\n'
                '     u = Union(Range(3), Range(5), Range(4), evaluate=False)\n'},
 {'anchor_hint': 'from_rotation_matrix',
  'base_commit': '43239d67766e39b50d0a160be525be975c832e1e',
  'extra_relpaths': (),
  'fix_commit': '181b216260760a59fb5e54d653ff5806ee4383fc',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/algebras/quaternion.py`): algebras: fix '
                       'Quaternion.from_rotation_matrix for 180-degree rotations. Context: Fixes #31130 When '
                       'converting a 180-degree rotation matrix (rotation by pi radians around any unit axis '
                       'u) to a Quaternion via Quaternion.from_rotation_matrix, the matrix is symmetric (M = '
                       '2*u*u.T - I = M.T) and trace(M) = -1. Because trace(M) = -1, the scalar part a = 0. '
                       'Because M is symmetric, all antisymmetric off-diagonal differences (M[j, k] - ',
  'pytest_args': ['sympy/algebras/tests/test_quaternion.py', '-k', 'test_quaternion_construction'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/algebras/quaternion.py',
  'task_id': 'sympy__sympy-c181b216',
  'test_patch': 'diff --git a/sympy/algebras/tests/test_quaternion.py '
                'b/sympy/algebras/tests/test_quaternion.py\n'
                'index 72544169fd..3ec3bcdf59 100644\n'
                '--- a/sympy/algebras/tests/test_quaternion.py\n'
                '+++ b/sympy/algebras/tests/test_quaternion.py\n'
                '@@ -35,6 +35,26 @@ def test_quaternion_construction():\n'
                '     assert q3 == Quaternion(\n'
                '         sqrt(2)*sqrt(cos(phi) + 1)/2, 0, 0, sqrt(2 - 2*cos(phi))*sign(sin(phi))/2)\n'
                ' \n'
                '+    # 180-degree rotations (symmetric rotation matrices)\n'
                '+    Rx = Matrix([[1, 0, 0], [0, -1, 0], [0, 0, -1]])\n'
                '+    Ry = Matrix([[-1, 0, 0], [0, 1, 0], [0, 0, -1]])\n'
                '+    Rz = Matrix([[-1, 0, 0], [0, -1, 0], [0, 0, 1]])\n'
                '+    assert Quaternion.from_rotation_matrix(Rx) == Quaternion(0, 1, 0, 0)\n'
                '+    assert Quaternion.from_rotation_matrix(Ry) == Quaternion(0, 0, 1, 0)\n'
                '+    assert Quaternion.from_rotation_matrix(Rz) == Quaternion(0, 0, 0, 1)\n'
                '+\n'
                '+    for q_orig in [\n'
                '+        Quaternion(0, 1, 0, 0),\n'
                '+        Quaternion(0, 0, 1, 0),\n'
                '+        Quaternion(0, 0, 0, 1),\n'
                '+        Quaternion(0, sqrt(2)/2, sqrt(2)/2, 0),\n'
                '+        Quaternion(0, sqrt(3)/3, sqrt(3)/3, sqrt(3)/3),\n'
                '+    ]:\n'
                '+        R_mat = q_orig.to_rotation_matrix()\n'
                '+        q_rec = Quaternion.from_rotation_matrix(R_mat)\n'
                '+        assert q_rec.norm() == 1\n'
                '+        assert (R_mat - q_rec.to_rotation_matrix()).applyfunc(simplify) == Matrix.zeros(3, '
                '3)\n'
                '+\n'
                "     nc = Symbol('nc', commutative=False)\n"
                '     raises(ValueError, lambda: Quaternion(w, x, nc, z))\n'
                ' \n'},
 {'anchor_hint': 'Subs',
  'base_commit': 'bad9365d788889cdf450cd9a24a734004b876e2b',
  'extra_relpaths': (),
  'fix_commit': 'd41110f35552d6eae4dae7206cb692d992f17ffa',
  'problem_statement': 'Native historical bug fix in `sympy` (`sympy/core/function.py`): Fix Subs symbol '
                       'handling for derivatives with composite arguments (#31087).',
  'pytest_args': ['sympy/core/tests/test_function.py', '-k', 'test_Subs_composite_arguments_derivative'],
  'python_executable': None,
  'repo_name': 'sympy',
  'target_relpath': 'sympy/core/function.py',
  'task_id': 'sympy__sympy-31087',
  'test_patch': 'diff --git a/sympy/core/tests/test_function.py b/sympy/core/tests/test_function.py\n'
                'index 6c84dc7bdf..146310a51c 100644\n'
                '--- a/sympy/core/tests/test_function.py\n'
                '+++ b/sympy/core/tests/test_function.py\n'
                '@@ -505,6 +505,8 @@ def test_Subs():\n'
                '     assert len(Subs(f(x, y), (x, y), (0, 1)).variables) == 2\n'
                '     assert Subs(f(x, y), (x, y), (0, 1)).point == Tuple(0, 1)\n'
                ' \n'
                "+    assert Subs(x + Symbol('_0'), x, 0) != Subs(2*x, x, 0)\n"
                '+\n'
                '     assert Subs(f(x), x, 0) == Subs(f(y), y, 0)\n'
                '     assert Subs(f(x, y), (x, y), (0, 1)) == Subs(f(x, y), (y, x), (1, 0))\n'
                '     assert Subs(f(x)*y, (x, y), (0, 1)) == Subs(f(y)*x, (y, x), (0, 1))\n'
                '@@ -550,6 +552,52 @@ def test_Subs():\n'
                '         f(x, g(x)), g(x))*Derivative(g(x), x) + Subs(Derivative(\n'
                '         f(y, g(x)), y), y, x)\n'
                ' \n'
                '+\n'
                '+\n'
                '+def test_Subs_composite_arguments_derivative():\n'
                "+    x, y, z = symbols('x y z')\n"
                "+    f = Function('f')\n"
                '+\n'
                '+    # Regression test: differentiating a function with multiple\n'
                '+    # composite arguments must not introduce spurious free symbols.\n'
                '+    result = f(x + y, x*y).diff(y).diff(x)\n'
                '+    assert result.free_symbols == {x, y}\n'
                '+\n'
                '+    # Check that repeated differentiation with different composite\n'
                '+    # arguments and differentiation orders does not introduce\n'
                '+    # unexpected free symbols.\n'
                '+    cases = [\n'
                '+        # Different differentiation order.\n'
                '+        (f(x + y, x*y), (x, y), {x, y}),\n'
                '+\n'
                '+        # Composite arguments involving powers and constants.\n'
                '+        (f(x**2 + y, x*y + 1), (y, x), {x, y}),\n'
                '+\n'
                '+        # Multiple arguments containing the same composite expression.\n'
                '+        (f(x + y, x + y), (y, x), {x, y}),\n'
                '+\n'
                '+        # Three composite arguments with overlapping free symbols.\n'
                '+        (f(x + y, x*y, x*z + y), (y, x), {x, y, z}),\n'
                '+\n'
                '+        # Nested composite expressions.\n'
                '+        (f((x + y)**2, x*y + x), (y, x), {x, y}),\n'
                '+\n'
                '+        # Repeated differentiation of the same expression.\n'
                '+        (f(x + y, x*y), (y, x, y), {x, y}),\n'
                '+\n'
                '+        # Different powers and a different differentiation order.\n'
                '+        (f(x**2 + y**2, x*y + y**3), (x, y, x), {x, y}),\n'
                '+    ]\n'
                '+\n'
                '+    for expr, variables, allowed_symbols in cases:\n'
                '+        result = expr\n'
                '+        for variable in variables:\n'
                '+            result = result.diff(variable)\n'
                '+\n'
                '+        assert result.free_symbols <= allowed_symbols\n'
                '+\n'
                '+\n'
                '+\n'
                ' def test_doitdoit():\n'
                '     done = Derivative(f(x, g(x)), x, g(x)).doit()\n'
                '     assert done == done.doit()\n'},
 {'anchor_hint': 'get_netrc_auth',
  'base_commit': '1b40fdd004bfc8ba5301bcf8a6908264e9b6b877',
  'extra_relpaths': (),
  'fix_commit': '47914226c2968802f2cdee3f6f0f6e06e4472f64',
  'problem_statement': 'Native historical bug fix in `requests` (`src/requests/utils.py`): Fix empty netrc '
                       'entry usage (#7205).',
  'pytest_args': ['tests/test_utils.py', '-k', 'test_empty_default_credentials_ignored'],
  'python_executable': None,
  'repo_name': 'requests',
  'target_relpath': 'src/requests/utils.py',
  'task_id': 'requests__requests-7205',
  'test_patch': 'diff --git a/tests/test_utils.py b/tests/test_utils.py\n'
                'index f9a287a..c477c40 100644\n'
                '--- a/tests/test_utils.py\n'
                '+++ b/tests/test_utils.py\n'
                '@@ -170,6 +170,16 @@ class TestGetNetrcAuth:\n'
                '         auth = get_netrc_auth("http://example.com:@evil.com/&apos;")\n'
                '         assert auth is None\n'
                ' \n'
                '+    def test_empty_default_credentials_ignored(self, tmp_path, monkeypatch):\n'
                '+        """Empty default credentials should not be returned."""\n'
                '+        netrc_path = tmp_path / ".netrc"\n'
                '+        monkeypatch.setenv("NETRC", str(netrc_path))\n'
                '+        with open(netrc_path, "w") as f:\n'
                '+            f.write("machine example.com login user password pass\\ndefault\\n")\n'
                '+\n'
                '+        auth = get_netrc_auth("http://httpbin.org/")\n'
                '+        assert auth is None\n'
                '+\n'
                ' \n'
                ' class TestToKeyValList:\n'
                '     @pytest.mark.parametrize(\n'},
 {'anchor_hint': 'SessionRedirectMixin',
  'base_commit': '302225334678490ec66b3614a9dddb8a02c5f4fe',
  'extra_relpaths': (),
  'fix_commit': '74ea7cf7a6a27a4eeb2ae24e162bcc942a6706d5',
  'problem_statement': 'Native historical bug fix in `requests` (`requests/sessions.py`): Merge pull request '
                       'from GHSA-j8r2-6x86-q33q.',
  'pytest_args': ['tests/test_requests.py', '-k', 'test_proxy_authorization_not_appended_to_https_request'],
  'python_executable': None,
  'repo_name': 'requests',
  'target_relpath': 'requests/sessions.py',
  'task_id': 'requests__requests-c74ea7cf',
  'test_patch': 'diff --git a/tests/test_requests.py b/tests/test_requests.py\n'
                'index b1c8dd4..b420c44 100644\n'
                '--- a/tests/test_requests.py\n'
                '+++ b/tests/test_requests.py\n'
                '@@ -647,6 +647,26 @@ class TestRequests:\n'
                ' \n'
                '         assert sent_headers.get("Proxy-Authorization") == proxy_auth_value\n'
                ' \n'
                '+\n'
                '+    @pytest.mark.parametrize(\n'
                '+        "url,has_proxy_auth",\n'
                '+        (\n'
                "+            ('http://example.com', True),\n"
                "+            ('https://example.com', False),\n"
                '+        ),\n'
                '+    )\n'
                '+    def test_proxy_authorization_not_appended_to_https_request(self, url, '
                'has_proxy_auth):\n'
                '+        session = requests.Session()\n'
                '+        proxies = {\n'
                "+            'http': 'http://test:pass@localhost:8080',\n"
                "+            'https': 'http://test:pass@localhost:8090',\n"
                '+        }\n'
                "+        req = requests.Request('GET', url)\n"
                '+        prep = req.prepare()\n'
                '+        session.rebuild_proxies(prep, proxies)\n'
                '+\n'
                "+        assert ('Proxy-Authorization' in prep.headers) is has_proxy_auth\n"
                '+\n'
                '     def test_basicauth_with_netrc(self, httpbin):\n'
                '         auth = ("user", "pass")\n'
                '         wrong_auth = ("wronguser", "wrongpass")\n'},
 {'anchor_hint': 'process_spacing',
  'base_commit': 'a43f9f197494256650a38d35c01179a8523996bd',
  'extra_relpaths': (),
  'fix_commit': '56a22f93ae8e54b3095baeae56d740b668c53d3a',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/utils/reflow/respace.py`): '
                       'Fix LT01 silently skipping files with templated whitespace (#9077). Context: '
                       'Co-authored-by: Shivy <shivy2025@outlook.com> Co-authored-by: Claude Opus 5.5 '
                       '<noreply@anthropic.com>',
  'pytest_args': ['test/utils/reflow/respace_test.py',
                  '-k',
                  'test_reflow__process_spacing_equal_whitespace_kept_by_identity'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/utils/reflow/respace.py',
  'task_id': 'sqlfluff__sqlfluff-9077',
  'test_patch': 'diff --git a/test/utils/reflow/respace_test.py b/test/utils/reflow/respace_test.py\n'
                'index 82fe037..a3fb7d5 100644\n'
                '--- a/test/utils/reflow/respace_test.py\n'
                '+++ b/test/utils/reflow/respace_test.py\n'
                '@@ -39,6 +39,29 @@ def test_reflow__process_spacing_duplicate_whitespace_fix_anchors():\n'
                '     assert all(anchor is not w1 for anchor in anchors)\n'
                ' \n'
                ' \n'
                '+def test_reflow__process_spacing_equal_whitespace_kept_by_identity():\n'
                '+    """Pruning a duplicate whitespace must keep the retained one.\n'
                '+\n'
                '+    Distinct whitespace segments compare equal when they share a raw and a\n'
                '+    position, as a literal space and an adjacent templated space can. Only\n'
                '+    the duplicate is removed, and the returned ``last_whitespace`` remains in\n'
                '+    the buffer.\n'
                '+    """\n'
                '+    # Two distinct segments sharing a position marker compare equal.\n'
                '+    tree = Linter(dialect="ansi").parse_string("select 1\\n").tree\n'
                '+    pos = next(seg for seg in tree.raw_segments if seg.is_type("whitespace")).pos_marker\n'
                '+    w1 = WhitespaceSegment(" ", pos_marker=pos)\n'
                '+    w2 = WhitespaceSegment(" ", pos_marker=pos)\n'
                '+    assert w1 == w2 and w1 is not w2\n'
                '+    buffer, last_whitespace, results = process_spacing([w1, w2])\n'
                '+\n'
                '+    assert last_whitespace is w1\n'
                '+    assert len(buffer) == 1 and buffer[0] is w1\n'
                '+    # w1 == w2, so check the anchor by identity.\n'
                '+    anchors = [fix.anchor for r in results for fix in r.fixes]\n'
                '+    assert len(anchors) == 1 and anchors[0] is w2\n'
                '+\n'
                '+\n'
                ' def parse_ansi_string(sql, config):\n'
                '     """Parse an ansi sql string for testing."""\n'
                '     linter = Linter(config=config)\n'},
 {'anchor_hint': 'render',
  'base_commit': 'a56611a39fb752a1d112c503a09c5dae5b5762fc',
  'extra_relpaths': (),
  'fix_commit': 'fbf351eba2184f1db8bd5f9c7653c04eae3f75db',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/cli/commands.py`): fix(cli): '
                       'report skipped input in render instead of crashing (#9066). Context: Co-authored-by: '
                       'lss680455-create <263544822+lss680455-create@users.noreply.github.com>',
  'pytest_args': ['test/cli/commands_test.py', '-k', 'test__cli__command_render_large_file_skip'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/cli/commands.py',
  'task_id': 'sqlfluff__sqlfluff-9066',
  'test_patch': 'diff --git a/test/cli/commands_test.py b/test/cli/commands_test.py\n'
                'index 4007f89..9e542c4 100644\n'
                '--- a/test/cli/commands_test.py\n'
                '+++ b/test/cli/commands_test.py\n'
                '@@ -3494,3 +3494,168 @@ def test__cli__command_fix_large_file_skip_fail(tmpdir):\n'
                '         ret_code=1,\n'
                '         args=[fix, ["--config", config_path, sql_path]],\n'
                '     )\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_large_file_skip(tmpdir):\n'
                '+    """Test that `render` reports a byte-limit skip without a traceback.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    # Create a SQL file larger than the byte limit.\n'
                '+    sql_path = str(tmpdir / "big.sql")\n'
                '+    with open(sql_path, "w") as f:\n'
                '+        f.write("SELECT 1;\\n")\n'
                '+\n'
                '+    # Write a config file that sets the byte limit very low.\n'
                '+    config_path = str(tmpdir / "extra.cfg")\n'
                '+    with open(config_path, "w") as f:\n'
                '+        f.write("[sqlfluff]\\ndialect = ansi\\nlarge_file_skip_byte_limit = 5\\n")\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=0,\n'
                '+        args=[render, ["--config", config_path, sql_path]],\n'
                '+    )\n'
                '+    # The skip should be reported rather than raising `SQLFluffSkipFile`.\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_large_file_skip_fail(tmpdir):\n'
                '+    """Test that `render` returns exit code 1 when large_file_skip_fail is set.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    # Create a SQL file larger than the byte limit.\n'
                '+    sql_path = str(tmpdir / "big.sql")\n'
                '+    with open(sql_path, "w") as f:\n'
                '+        f.write("SELECT 1;\\n")\n'
                '+\n'
                '+    # Write a config file that sets the byte limit very low and\n'
                '+    # enables large_file_skip_fail.\n'
                '+    config_path = str(tmpdir / "extra.cfg")\n'
                '+    with open(config_path, "w") as f:\n'
                '+        f.write(\n'
                '+            "[sqlfluff]\\n"\n'
                '+            "dialect = ansi\\n"\n'
                '+            "large_file_skip_byte_limit = 5\\n"\n'
                '+            "large_file_skip_fail = True\\n"\n'
                '+        )\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=1,\n'
                '+        args=[render, ["--config", config_path, sql_path]],\n'
                '+    )\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_char_limit_skip(tmpdir):\n'
                '+    """Test that `render` reports a char-limit skip without an IndexError.\n'
                '+\n'
                '+    The templater skips the file (rendering no variants) instead of raising,\n'
                '+    which used to crash on `rendered.templated_variants[0]`.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    config_path = str(tmpdir / "extra.cfg")\n'
                '+    with open(config_path, "w") as f:\n'
                '+        f.write("[sqlfluff]\\ndialect = ansi\\nlarge_file_skip_char_limit = 10\\n")\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=0,\n'
                '+        args=[render, ["--config", config_path, "-"]],\n'
                '+        cli_input="SELECT 1 FROM tbl_with_a_long_name\\n",\n'
                '+    )\n'
                '+    # The skip should be reported rather than raising IndexError.\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_char_limit_skip_fail(tmpdir):\n'
                '+    """Test that a char-limit skip exits 1 when large_file_skip_fail is set.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    config_path = str(tmpdir / "extra.cfg")\n'
                '+    with open(config_path, "w") as f:\n'
                '+        f.write(\n'
                '+            "[sqlfluff]\\n"\n'
                '+            "dialect = ansi\\n"\n'
                '+            "large_file_skip_char_limit = 10\\n"\n'
                '+            "large_file_skip_fail = True\\n"\n'
                '+        )\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=1,\n'
                '+        args=[render, ["--config", config_path, "-"]],\n'
                '+        cli_input="SELECT 1 FROM tbl_with_a_long_name\\n",\n'
                '+    )\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_char_limit_skip_fail_file_config(tmp_path, monkeypatch):\n'
                '+    """A file-level `large_file_skip_fail` also fails char-limit skips.\n'
                '+\n'
                '+    The char-limit check uses the per-file config, so the exit-code check must\n'
                '+    read `large_file_skip_fail` from that same config rather than the root one.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    (tmp_path / ".sqlfluff").write_text("[sqlfluff]\\ndialect = ansi\\n")\n'
                '+    subdir = tmp_path / "sub"\n'
                '+    subdir.mkdir()\n'
                '+    (subdir / ".sqlfluff").write_text(\n'
                '+        "[sqlfluff]\\nlarge_file_skip_char_limit = 10\\nlarge_file_skip_fail = True\\n"\n'
                '+    )\n'
                '+    (subdir / "query.sql").write_text("SELECT 1 FROM tbl_with_a_long_name\\n")\n'
                '+    monkeypatch.chdir(tmp_path)\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=1,\n'
                '+        args=[render, ["sub/query.sql"]],\n'
                '+    )\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_byte_limit_skip_fail_file_config(tmp_path, monkeypatch):\n'
                '+    """A file-level `large_file_skip_fail` also fails byte-limit skips.\n'
                '+\n'
                '+    The byte-limit check also uses the per-file config (nested `.sqlfluff`), so\n'
                '+    the exit-code check must read `large_file_skip_fail` from that config too.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    (tmp_path / ".sqlfluff").write_text("[sqlfluff]\\ndialect = ansi\\n")\n'
                '+    subdir = tmp_path / "sub"\n'
                '+    subdir.mkdir()\n'
                '+    (subdir / ".sqlfluff").write_text(\n'
                '+        "[sqlfluff]\\nlarge_file_skip_byte_limit = 5\\nlarge_file_skip_fail = True\\n"\n'
                '+    )\n'
                '+    (subdir / "big.sql").write_text("SELECT 1;\\n")\n'
                '+    monkeypatch.chdir(tmp_path)\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=1,\n'
                '+        args=[render, ["sub/big.sql"]],\n'
                '+    )\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'
                '+\n'
                '+\n'
                '+def test__cli__command_render_char_limit_skip_fail_inline_config(tmp_path, monkeypatch):\n'
                '+    """An inline `large_file_skip_fail` also fails char-limit skips.\n'
                '+\n'
                '+    Inline config directives are applied to the per-file config before\n'
                '+    templating, so the exit-code check must read the per-file config.\n'
                '+\n'
                '+    https://github.com/sqlfluff/sqlfluff/issues/8979\n'
                '+    """\n'
                '+    (tmp_path / ".sqlfluff").write_text("[sqlfluff]\\ndialect = ansi\\n")\n'
                '+    (tmp_path / "query.sql").write_text(\n'
                '+        "-- sqlfluff:large_file_skip_char_limit:10\\n"\n'
                '+        "-- sqlfluff:large_file_skip_fail:True\\n"\n'
                '+        "SELECT 1 FROM tbl_with_a_long_name\\n"\n'
                '+    )\n'
                '+    monkeypatch.chdir(tmp_path)\n'
                '+\n'
                '+    result = invoke_assert_code(\n'
                '+        ret_code=1,\n'
                '+        args=[render, ["query.sql"]],\n'
                '+    )\n'
                '+    assert "Skipping to avoid parser lock" in result.output\n'},
 {'anchor_hint': '_crawl_indent_points',
  'base_commit': '97551769341f0425a31b72703ad7ce3267b3dd4b',
  'extra_relpaths': (),
  'fix_commit': '4d500c1369be381e6399ccb715c07d55ee655d4c',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/utils/reflow/reindent.py`): '
                       'Fix LT02 blank-line growth after empty inline templates (#8944).',
  'pytest_args': ['test/utils/reflow/reindent_test.py', '-k', 'test_reflow_empty_inline_loop_comma'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/utils/reflow/reindent.py',
  'task_id': 'sqlfluff__sqlfluff-8944',
  'test_patch': 'diff --git a/test/utils/reflow/reindent_test.py b/test/utils/reflow/reindent_test.py\n'
                'index c7f988c..3b7f688 100644\n'
                '--- a/test/utils/reflow/reindent_test.py\n'
                '+++ b/test/utils/reflow/reindent_test.py\n'
                '@@ -1042,3 +1042,32 @@ def '
                'test_reflow__indent_compensation_skipped_at_level_zero(default_config):\n'
                ' \n'
                '     result = seq.reindent()\n'
                '     assert result is not None\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize("dialect", ["ansi", "redshift", "snowflake"])\n'
                '+@pytest.mark.parametrize("count", [1, 2, 3])\n'
                '+def test_reflow_empty_inline_loop_comma(dialect, count):\n'
                '+    """A suppressed inline comma must not grow blank lines on each fix (#5371)."""\n'
                '+    sql = (\n'
                '+        "select\\n"\n'
                '+        f"{{% for i in range({count}) %}}\\n"\n'
                '+        \'        0 as col{{ i }}{{ "," if not loop.last }}\\n\'\n'
                '+        "{% endfor %}\\n"\n'
                '+    )\n'
                '+    linter = Linter(config=FluffConfig(overrides={"dialect": dialect, "rules": "LT02"}))\n'
                '+    parsed = linter.parse_string(sql)\n'
                '+    assert not parsed.violations\n'
                '+    assert parsed.tree\n'
                '+    expected_tokens = [\n'
                '+        segment.raw for segment in parsed.tree.raw_segments if segment.is_code\n'
                '+    ]\n'
                '+    # Independent of template spelling, the rendered query has one target per iteration.\n'
                '+    assert expected_tokens == ["select"] + [\n'
                '+        token\n'
                '+        for i in range(count)\n'
                '+        for token in (["0", "as", f"col{i}"] + ([","] if i < count - 1 else []))\n'
                '+    ]\n'
                '+    for _ in range(2):\n'
                '+        fixed = linter.lint_string(sql, fix=True)\n'
                '+        assert not fixed.violations\n'
                '+        assert fixed.fix_string()[0] == sql\n'},
 {'anchor_hint': 'Rule_LT09',
  'base_commit': '5ecad33baf2e4c609bae3d67ef33910824d6a0ee',
  'extra_relpaths': (),
  'fix_commit': '79d7d9e722d3d882b9f1af964cf27899ff9275ad',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/rules/layout/LT09.py`): '
                       'fix(LT09): do not rejoin single select target when line length exceeds limit (#8624) '
                       '(#8863). Context: Signed-off-by: askarshabdanov1-collab <askarshabdanov1@gmail.com>',
  'pytest_args': ['test/rules/std_LT05_LT09_combo_test.py',
                  '-k',
                  'test__rules__std_LT05_LT09_long_single_target_converges'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/rules/layout/LT09.py',
  'task_id': 'sqlfluff__sqlfluff-8624',
  'test_patch': 'diff --git a/test/rules/std_LT05_LT09_combo_test.py '
                'b/test/rules/std_LT05_LT09_combo_test.py\n'
                'index 99a106d..2d2ee89 100644\n'
                '--- a/test/rules/std_LT05_LT09_combo_test.py\n'
                '+++ b/test/rules/std_LT05_LT09_combo_test.py\n'
                '@@ -35,16 +35,52 @@ def test__rules__std_LT05_LT09_long_line_fix():\n'
                ' \n'
                ' \n'
                ' def test__rules__std_LT05_LT09_long_line_fix2():\n'
                '-    """Verify clash between LT05 & LT09 does not add multiple newlines (see #1424)."""\n'
                '+    """Verify LT09 does not rejoin an overlong single select target."""\n'
                '     sql = (\n'
                '         "SELECT\\n    100000000000000000000000000000000000000000000000000000000000000000"\n'
                '         "0000000000000000000000000000000000\\n"\n'
                '     )\n'
                '     result = sqlfluff.fix(sql)\n'
                '     assert result == (\n'
                '-        "SELECT 10000000000000000000000000000000000000000000000000000000000000000000000"\n'
                '-        "00000000000000000000000000000\\n"\n'
                '+        "SELECT\\n    100000000000000000000000000000000000000000000000000000000000000000"\n'
                '+        "0000000000000000000000000000000000\\n"\n'
                '+    )\n'
                '+\n'
                '+\n'
                '+def test__rules__std_LT05_LT09_long_single_target_converges():\n'
                '+    """Verify LT09 does not undo LT05 for a long single select target."""\n'
                '+    sql = "SELECT a_really_long_column_name_that_goes_past_the_limit_okay AS '
                'alias_padding_x;\\n"\n'
                '+    expected = (\n'
                '+        "SELECT\\n"\n'
                '+        "    a_really_long_column_name_that_goes_past_the_limit_okay AS '
                'alias_padding_x;\\n"\n'
                '     )\n'
                '+    config = FluffConfig(overrides={"dialect": "postgres", "rules": "LT05,LT09"})\n'
                '+\n'
                '+    result = sqlfluff.fix(sql, config=config)\n'
                '+    assert result == expected\n'
                '+    assert sqlfluff.fix(result, config=config) == expected\n'
                '+\n'
                '+\n'
                '+def test__rules__std_LT05_LT09_target_with_terminator_exceeds_max_line_length():\n'
                '+    """Verify LT09 accounts for trailing statement terminator when projecting line '
                'length."""\n'
                '+    # SELECT (7 chars) + 73 chars = 80 chars. Semicolon ; makes it 81 chars (> 80).\n'
                '+    col = "x" * 73\n'
                '+    sql = f"SELECT\\n    {col};\\n"\n'
                '+    config = FluffConfig(overrides={"dialect": "postgres", "rules": "LT05,LT09"})\n'
                '+    result = sqlfluff.fix(sql, config=config)\n'
                '+    assert result == sql\n'
                '+    assert sqlfluff.fix(result, config=config) == sql\n'
                '+\n'
                '+\n'
                '+def test__rules__std_LT05_LT09_distinct_modifier_exceeds_max_line_length():\n'
                '+    """Verify LT09 accounts for clause modifier when projecting line length."""\n'
                '+    # SELECT (7) + DISTINCT (9) + 65 chars = 81 chars (> 80).\n'
                '+    col = "x" * 65\n'
                '+    sql = f"SELECT\\n    DISTINCT\\n    {col};\\n"\n'
                '+    config = FluffConfig(overrides={"dialect": "postgres", "rules": "LT05,LT09"})\n'
                '+    result = sqlfluff.fix(sql, config=config)\n'
                '+    assert result == sql\n'
                '+    assert sqlfluff.fix(result, config=config) == sql\n'
                ' \n'
                ' \n'
                ' @pytest.mark.parametrize(\n'},
 {'anchor_hint': 'Rule_RF02',
  'base_commit': 'a7b9f42e60803194a67867c06622a93e3f7b5aaf',
  'extra_relpaths': (),
  'fix_commit': 'ace2a86979c57a19ead9d9d35e11cfab9d5369db',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/rules/references/RF02.py`): '
                       'RF02: list ignore_words and ignore_words_regex in config_keywords (#8907).',
  'pytest_args': ['test/core/rules/docstring_test.py', '-k', 'test_default_config_keys_are_config_keywords'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/rules/references/RF02.py',
  'task_id': 'sqlfluff__sqlfluff-8907',
  'test_patch': 'diff --git a/test/core/rules/docstring_test.py b/test/core/rules/docstring_test.py\n'
                'index 91c7087..caeb806 100644\n'
                '--- a/test/core/rules/docstring_test.py\n'
                '+++ b/test/core/rules/docstring_test.py\n'
                '@@ -5,6 +5,7 @@ import re\n'
                ' import pytest\n'
                ' \n'
                ' from sqlfluff import lint\n'
                '+from sqlfluff.core.helpers.dict import nested_combine\n'
                ' from sqlfluff.core.plugin.host import get_plugin_manager\n'
                ' \n'
                ' # NOTE: python 3.13 treats docstring whitespace differently to previous\n'
                '@@ -65,3 +66,23 @@ def test_backtick_replace():\n'
                '     # ``DISTINCT`` used with parentheses.\n'
                "     # Check the double bacticks (``) get replaced by a single quote (').\n"
                '     assert result[0]["description"] == "\'DISTINCT\' used with parentheses."\n'
                '+\n'
                '+\n'
                '+def test_default_config_keys_are_config_keywords():\n'
                '+    """Test each rule declares the keys its default config section sets.\n'
                '+\n'
                '+    The **Configuration** section of the rule docs is built from\n'
                '+    ``config_keywords``, so an undeclared key is missing from the docs.\n'
                '+    """\n'
                '+    plugin_manager = get_plugin_manager()\n'
                '+    defaults = nested_combine(*plugin_manager.hook.load_default_config())\n'
                '+    rule_defaults = defaults["rules"]\n'
                '+    for plugin_rules in plugin_manager.hook.get_rules():\n'
                '+        for rule in plugin_rules:\n'
                '+            section = rule_defaults.get(rule.get_config_ref(), {})\n'
                '+            assert isinstance(section, dict)\n'
                '+            undeclared = set(section) - set(rule.config_keywords)\n'
                '+            assert not undeclared, (\n'
                '+                f"{rule.__name__} default config sets {sorted(undeclared)} "\n'
                '+                "but config_keywords does not list them"\n'
                '+            )\n'},
 {'anchor_hint': 'Rule_CV06',
  'base_commit': 'e4fe050c39023fca36734036592be6c2cb597dad',
  'extra_relpaths': (),
  'fix_commit': '97ff778e9a349c37e83636ab76e599e45fae1c11',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/rules/convention/CV06.py`): '
                       'Clarify CV06 diagnostics for misplaced semicolons (#8911). Context: Co-authored-by: '
                       'sugarzzzcccsss <309755127+sugarzzzcccsss@users.noreply.github.com>',
  'pytest_args': ['test/rules/std_CV06_test.py', '-k', 'test__rules__CV06_description'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/rules/convention/CV06.py',
  'task_id': 'sqlfluff__sqlfluff-8911',
  'test_patch': 'diff --git a/test/rules/std_CV06_test.py b/test/rules/std_CV06_test.py\n'
                'index 62cd8f0..0804060 100644\n'
                '--- a/test/rules/std_CV06_test.py\n'
                '+++ b/test/rules/std_CV06_test.py\n'
                '@@ -1,4 +1,4 @@\n'
                '-"""Execution-level regressions for CV06 semicolon placement."""\n'
                '+"""Regressions for CV06 semicolon diagnostics and placement."""\n'
                ' \n'
                ' import sqlite3\n'
                ' from contextlib import closing\n'
                '@@ -8,6 +8,66 @@ import pytest\n'
                ' from sqlfluff.core import FluffConfig, Linter\n'
                ' \n'
                ' \n'
                '+@pytest.mark.parametrize("dialect", ["ansi", "oracle"])\n'
                '+@pytest.mark.parametrize(\n'
                '+    "sql,multiline_newline,description,fixed",\n'
                '+    [\n'
                '+        (\n'
                '+            "SELECT a FROM foo ;\\n",\n'
                '+            False,\n'
                '+            "Semi-colon should be immediately after the statement.",\n'
                '+            "SELECT a FROM foo;\\n",\n'
                '+        ),\n'
                '+        (\n'
                '+            "SELECT a\\nFROM foo\\n;\\n",\n'
                '+            False,\n'
                '+            "Semi-colon should be immediately after the statement.",\n'
                '+            "SELECT a\\nFROM foo;\\n",\n'
                '+        ),\n'
                '+        (\n'
                '+            "SELECT a\\nFROM foo;\\n",\n'
                '+            True,\n'
                '+            "Semi-colon should be on a new line after a multi-line statement.",\n'
                '+            "SELECT a\\nFROM foo\\n;\\n",\n'
                '+        ),\n'
                '+        (\n'
                '+            "SELECT a\\nFROM foo\\n",\n'
                '+            False,\n'
                '+            "Statements must end with a semi-colon.",\n'
                '+            "SELECT a\\nFROM foo;\\n",\n'
                '+        ),\n'
                '+        ("SELECT a FROM foo;\\n", True, None, "SELECT a FROM foo;\\n"),\n'
                '+        ("SELECT a\\nFROM foo\\n;\\n", True, None, "SELECT a\\nFROM foo\\n;\\n"),\n'
                '+    ],\n'
                '+    ids=["space", "newline", "own-line", "missing", "single-line", "correct"],\n'
                '+)\n'
                '+def test__rules__CV06_description(\n'
                '+    sql: str,\n'
                '+    multiline_newline: bool,\n'
                '+    description: str | None,\n'
                '+    fixed: str,\n'
                '+    dialect: str,\n'
                '+) -> None:\n'
                '+    """Distinguish misplaced terminators from missing ones without changing fixes."""\n'
                '+    config = FluffConfig(\n'
                '+        configs={\n'
                '+            "rules": {\n'
                '+                "convention.terminator": {\n'
                '+                    "multiline_newline": multiline_newline,\n'
                '+                    "require_final_semicolon": True,\n'
                '+                }\n'
                '+            }\n'
                '+        },\n'
                '+        overrides={"dialect": dialect, "rules": "CV06", "templater": "raw"},\n'
                '+    )\n'
                '+    linter = Linter(config=config)\n'
                '+    violations = linter.lint_string(sql).violations\n'
                '+    expected = [("CV06", description)] if description else []\n'
                '+    assert [(v.rule_code(), v.description) for v in violations] == expected\n'
                '+    assert linter.lint_string(sql, fix=True).fix_string()[0] == fixed\n'
                '+    assert not linter.lint_string(fixed).violations\n'
                '+\n'
                '+\n'
                ' @pytest.mark.parametrize("dialect", ["ansi", "sqlite"])\n'
                ' @pytest.mark.parametrize(\n'
                '     "sql,expected",\n'},
 {'anchor_hint': 'Rule_CP03',
  'base_commit': '91483afb5fd966e211335866d8edb69a07e8faba',
  'extra_relpaths': (),
  'fix_commit': '05456f0f51f1c321eeabaeb9bee95e0f21811bb9',
  'problem_statement': 'Native historical bug fix in `sqlfluff` '
                       '(`src/sqlfluff/rules/capitalisation/CP03.py`): fix(clickhouse): preserve '
                       'case-sensitive function names (#8852).',
  'pytest_args': ['test/rules/cp03_rust_dispatch_test.py',
                  '-k',
                  'test__cp03_dispatch__clickhouse_function_names_preserved'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/rules/capitalisation/CP03.py',
  'task_id': 'sqlfluff__sqlfluff-8852',
  'test_patch': 'diff --git a/test/rules/cp03_rust_dispatch_test.py b/test/rules/cp03_rust_dispatch_test.py\n'
                'index d21b095..681222b 100644\n'
                '--- a/test/rules/cp03_rust_dispatch_test.py\n'
                '+++ b/test/rules/cp03_rust_dispatch_test.py\n'
                '@@ -122,3 +122,45 @@ def test__cp03_dispatch__not_hijacked_by_cp01_rust_path():\n'
                '         )\n'
                '     assert cp03_spy.called\n'
                '     assert not cp01_spy.called\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize("policy", ["consistent", "upper", "lower"])\n'
                '+@pytest.mark.parametrize(\n'
                '+    "use_rust_parser,use_rust_rules",\n'
                '+    [\n'
                '+        (False, False),\n'
                '+        pytest.param(\n'
                '+            True,\n'
                '+            False,\n'
                '+            marks=pytest.mark.skipif(\n'
                '+                not _HAS_RUST_PARSER, reason="Rust parser not available"\n'
                '+            ),\n'
                '+        ),\n'
                '+        pytest.param(\n'
                '+            True,\n'
                '+            True,\n'
                '+            marks=pytest.mark.skipif(\n'
                '+                not _HAS_RUST_PARSER, reason="Rust parser not available"\n'
                '+            ),\n'
                '+        ),\n'
                '+    ],\n'
                '+)\n'
                '+def test__cp03_dispatch__clickhouse_function_names_preserved(\n'
                '+    policy, use_rust_rules, use_rust_parser\n'
                '+):\n'
                '+    """Case-sensitive function names survive linting and repeated autofixes."""\n'
                '+    config = FluffConfig.from_string(\n'
                '+        "[sqlfluff]\\ndialect=clickhouse\\nrules=CP03\\n"\n'
                '+        f"use_rust_parser={use_rust_parser}\\nuse_rust_rules={use_rust_rules}\\n"\n'
                '+        "[sqlfluff:rules:capitalisation.functions]\\n"\n'
                '+        f"extended_capitalisation_policy={policy}\\n"\n'
                '+    )\n'
                '+    linter = Linter(config=config)\n'
                '+    sql = "SELECT randCanonical(), randBinomial(24, 0.5);\\n"\n'
                '+    result = linter.lint_string(sql, fix=True)\n'
                '+    assert not result.violations\n'
                '+    fixed = result.fix_string()[0]\n'
                '+    assert fixed == sql\n'
                '+    relinted = linter.lint_string(fixed, fix=True)\n'
                '+    assert not relinted.violations\n'
                '+    assert relinted.fix_string()[0] == fixed\n'},
 {'anchor_hint': 'IgnoreMask',
  'base_commit': 'eb7c71bb40ce3e4df31f6a08c0303c6dff92b503',
  'extra_relpaths': (),
  'fix_commit': '32e44c312df6a3d188ec1c9400aa96c3b23de498',
  'problem_statement': 'Native historical bug fix in `sqlfluff` (`src/sqlfluff/core/rules/noqa.py`): Fix '
                       'line-range noqa directive matching with disable_noqa_except (#8834) (#8837).',
  'pytest_args': ['test/core/rules/noqa_test.py', '-k', 'test_linter_disable_noqa_except_line_range'],
  'python_executable': None,
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/rules/noqa.py',
  'task_id': 'sqlfluff__sqlfluff-8834',
  'test_patch': 'diff --git a/test/core/rules/noqa_test.py b/test/core/rules/noqa_test.py\n'
                'index da969fb..f1e98e6 100644\n'
                '--- a/test/core/rules/noqa_test.py\n'
                '+++ b/test/core/rules/noqa_test.py\n'
                '@@ -617,3 +617,43 @@ def test_linter_disable_noqa_except():\n'
                '         result_disable_noqa_except_core.get_violations()\n'
                '     )\n'
                '     assert len(violations_disable_noqa_except_core) == 0\n'
                '+\n'
                '+\n'
                '+def test_linter_disable_noqa_except_line_range():\n'
                '+    """Test line-range noqa directives with disable_noqa_except (#8834)."""\n'
                '+    lntr_disable_noqa_except_cp01 = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={\n'
                '+                "disable_noqa_except": "CP01",\n'
                '+                "rules": "LT01, CP01",\n'
                '+                "dialect": "ansi",\n'
                '+            }\n'
                '+        )\n'
                '+    )\n'
                '+    lntr_disable_noqa_except_lt01 = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={\n'
                '+                "disable_noqa_except": "LT01",\n'
                '+                "rules": "LT01, CP01",\n'
                '+                "dialect": "ansi",\n'
                '+            }\n'
                '+        )\n'
                '+    )\n'
                '+    # This query raises CP01 and LT01 violations on line 3.\n'
                '+    # It contains a range directive disabling LT01.\n'
                '+    sql = """select 1 -- noqa: disable=LT01\n'
                '+;\n'
                '+SELECT a+b FROM t\n'
                '+"""\n'
                '+\n'
                '+    # When disable_noqa_except is CP01, the range directive for LT01 is not\n'
                '+    # allowed and should have no effect (both CP01 and LT01 violations remain).\n'
                '+    result_cp01 = lntr_disable_noqa_except_cp01.lint_string(sql)\n'
                '+    violations_cp01 = result_cp01.get_violations()\n'
                '+    assert [v.rule_code() for v in violations_cp01] == ["CP01", "LT01", "LT01", "CP01"]\n'
                '+\n'
                '+    # When disable_noqa_except is LT01, the range directive for LT01 is\n'
                '+    # allowed, so LT01 violations are suppressed while CP01 violations remain.\n'
                '+    result_lt01 = lntr_disable_noqa_except_lt01.lint_string(sql)\n'
                '+    violations_lt01 = result_lt01.get_violations()\n'
                '+    assert [v.rule_code() for v in violations_lt01] == ["CP01", "CP01"]\n'}]

NATIVE_HOLDOUT_EXT20_GOLD_PATCHES: dict[str, str] = {'requests__requests-7205': 'diff --git a/src/requests/utils.py b/src/requests/utils.py\n'
                            'index 4d3039b..d113a6f 100644\n'
                            '--- a/src/requests/utils.py\n'
                            '+++ b/src/requests/utils.py\n'
                            '@@ -231,7 +231,7 @@ def get_netrc_auth(url, raise_errors=False):\n'
                            ' \n'
                            '         try:\n'
                            '             _netrc = netrc(netrc_path).authenticators(host)\n'
                            '-            if _netrc:\n'
                            '+            if _netrc and any(_netrc):\n'
                            '                 # Return with login / password\n'
                            '                 login_i = 0 if _netrc[0] else 1\n'
                            '                 return (_netrc[login_i], _netrc[2])\n',
 'requests__requests-c74ea7cf': 'diff --git a/requests/sessions.py b/requests/sessions.py\n'
                                'index 6cb3b4d..dbcf2a7 100644\n'
                                '--- a/requests/sessions.py\n'
                                '+++ b/requests/sessions.py\n'
                                '@@ -324,7 +324,9 @@ class SessionRedirectMixin:\n'
                                '         except KeyError:\n'
                                '             username, password = None, None\n'
                                ' \n'
                                '-        if username and password:\n'
                                '+        # urllib3 handles proxy authorization for us in the standard '
                                'adapter.\n'
                                '+        # Avoid appending this to TLS tunneled requests where it may be '
                                'leaked.\n'
                                "+        if not scheme.startswith('https') and username and password:\n"
                                '             headers["Proxy-Authorization"] = _basic_auth_str(username, '
                                'password)\n'
                                ' \n'
                                '         return new_proxies\n',
 'sqlfluff__sqlfluff-8624': 'diff --git a/src/sqlfluff/rules/layout/LT09.py '
                            'b/src/sqlfluff/rules/layout/LT09.py\n'
                            'index e5f7a71..1cbca1d 100644\n'
                            '--- a/src/sqlfluff/rules/layout/LT09.py\n'
                            '+++ b/src/sqlfluff/rules/layout/LT09.py\n'
                            '@@ -1,6 +1,6 @@\n'
                            ' """Implementation of Rule LT09."""\n'
                            ' \n'
                            '-from collections.abc import Sequence\n'
                            '+from collections.abc import Iterator, Sequence\n'
                            ' from typing import NamedTuple, Optional\n'
                            ' \n'
                            ' from sqlfluff.core.parser import BaseSegment, NewlineSegment, '
                            'WhitespaceSegment\n'
                            '@@ -317,6 +317,54 @@ class Rule_LT09(BaseRule):\n'
                            '             # autofixed in the future if/when we have the time.\n'
                            '             return LintResult(anchor=select_clause.get())\n'
                            ' \n'
                            '+        # Do not rejoin a single target when that would recreate a '
                            'line-length\n'
                            '+        # violation. LT05 may have moved the target below SELECT to keep an\n'
                            '+        # overlong line from oscillating between the two layouts.\n'
                            '+        select_keyword = select_children[select_targets_info.select_idx]\n'
                            '+        if select_keyword.pos_marker and context.config.get("max_line_length") '
                            '> 0:\n'
                            '+            prefix = "".join(\n'
                            '+                segment.raw\n'
                            '+                for segment in select_children[\n'
                            '+                    select_targets_info.select_idx : '
                            'select_targets_info.first_new_line_idx\n'
                            '+                ]\n'
                            '+            )\n'
                            '+            clause_modifier = select_children.select(\n'
                            '+                sp.is_type("select_clause_modifier")\n'
                            '+            ).first()\n'
                            '+            if (\n'
                            '+                clause_modifier\n'
                            '+                and select_children.index(clause_modifier.get())\n'
                            '+                >= select_targets_info.first_new_line_idx\n'
                            '+            ):\n'
                            '+                prefix += f" {clause_modifier[0].raw}"\n'
                            '+\n'
                            '+            def following_segments() -> Iterator[BaseSegment]:\n'
                            '+                yield from select_children[target_idx + 1 :]\n'
                            '+                child_seg = select_clause.get()\n'
                            '+                for parent in reversed(context.parent_stack):\n'
                            '+                    idx = parent.segments.index(child_seg)\n'
                            '+                    for sibling_idx in range(idx + 1, len(parent.segments)):\n'
                            '+                        yield parent.segments[sibling_idx]\n'
                            '+                    child_seg = parent\n'
                            '+\n'
                            '+            trailing_len = 0\n'
                            '+            for seg in following_segments():\n'
                            '+                if "\\n" in seg.raw:\n'
                            '+                    trailing_len += len(seg.raw.split("\\n", '
                            '1)[0].rstrip("\\r"))\n'
                            '+                    break\n'
                            '+                trailing_len += len(seg.raw)\n'
                            '+\n'
                            '+            resulting_line_length = (\n'
                            '+                select_keyword.pos_marker.working_line_pos\n'
                            '+                - 1\n'
                            '+                + len(prefix)\n'
                            '+                + 1\n'
                            '+                + len(target_seg.raw)\n'
                            '+                + trailing_len\n'
                            '+            )\n'
                            '+            if resulting_line_length > context.config.get("max_line_length"):\n'
                            '+                return LintResult(anchor=select_clause.get())\n'
                            '+\n'
                            '         # Prepare the select clause which will be inserted\n'
                            '         insert_buff = [WhitespaceSegment(), target_seg]\n'
                            '         # Delete the first select target from its original location.\n',
 'sqlfluff__sqlfluff-8834': 'diff --git a/src/sqlfluff/core/rules/noqa.py b/src/sqlfluff/core/rules/noqa.py\n'
                            'index 5b62257..ad53809 100644\n'
                            '--- a/src/sqlfluff/core/rules/noqa.py\n'
                            '+++ b/src/sqlfluff/core/rules/noqa.py\n'
                            '@@ -308,7 +308,7 @@ class IgnoreMask:\n'
                            '                 (\n'
                            '                     ignore\n'
                            '                     for ignore in ignore_mask\n'
                            '-                    if not ignore.rules or (v.rule_code() in ignore.rules)\n'
                            '+                    if ignore.rules is None or (v.rule_code() in '
                            'ignore.rules)\n'
                            '                 ),\n'
                            '                 key=lambda ignore: ignore.line_no,\n'
                            '             )\n',
 'sqlfluff__sqlfluff-8852': 'diff --git a/src/sqlfluff/rules/capitalisation/CP03.py '
                            'b/src/sqlfluff/rules/capitalisation/CP03.py\n'
                            'index 6374c13..e7e45ee 100644\n'
                            '--- a/src/sqlfluff/rules/capitalisation/CP03.py\n'
                            '+++ b/src/sqlfluff/rules/capitalisation/CP03.py\n'
                            '@@ -18,6 +18,10 @@ except ImportError:  # pragma: no cover\n'
                            ' class Rule_CP03(Rule_CP01):\n'
                            '     """Inconsistent capitalisation of function names.\n'
                            ' \n'
                            '+    .. note::\n'
                            '+       This rule is disabled for ClickHouse because its function names are\n'
                            '+       case-sensitive.\n'
                            '+\n'
                            '     **Anti-pattern**\n'
                            ' \n'
                            "     In this example, the two ``SUM`` functions don't have the same "
                            'capitalisation.\n'
                            '@@ -59,6 +63,12 @@ class Rule_CP03(Rule_CP01):\n'
                            '     ]\n'
                            '     _description_elem = "Function names"\n'
                            ' \n'
                            '+    def _eval(self, context: RuleContext) -> Optional[list[LintResult]]:\n'
                            '+        """Preserve case-sensitive ClickHouse function names."""\n'
                            '+        if context.dialect.name == "clickhouse":\n'
                            '+            return None\n'
                            '+        return super()._eval(context)\n'
                            '+\n'
                            '     def _eval_rust(self, context: RuleContext) -> Optional[list[LintResult]]:\n'
                            '         """Rust-native CP03 detection over the arena.\n'
                            ' \n'
                            '@@ -72,6 +82,8 @@ class Rule_CP03(Rule_CP01):\n'
                            "         there's nothing for a future capitalisation subclass to hijack, same "
                            'as\n'
                            "         CP04's.\n"
                            '         """\n'
                            '+        if context.dialect.name == "clickhouse":\n'
                            '+            return []\n'
                            '         if not _HAS_SQLFLUFFRS:\n'
                            '             return None  # pragma: no cover\n'
                            '         if self.name != "capitalisation.functions":\n',
 'sqlfluff__sqlfluff-8907': 'diff --git a/src/sqlfluff/rules/references/RF02.py '
                            'b/src/sqlfluff/rules/references/RF02.py\n'
                            'index 8223542..8bf46c1 100644\n'
                            '--- a/src/sqlfluff/rules/references/RF02.py\n'
                            '+++ b/src/sqlfluff/rules/references/RF02.py\n'
                            '@@ -44,6 +44,8 @@ class Rule_RF02(Rule_AL04):\n'
                            '     groups = ("all", "references")\n'
                            '     # Crawl behaviour is defined in AL04\n'
                            '     config_keywords = [\n'
                            '+        "ignore_words",\n'
                            '+        "ignore_words_regex",\n'
                            '         "subqueries_ignore_external_references",\n'
                            '     ]\n'
                            '     _dialects_with_row_references = [\n',
 'sqlfluff__sqlfluff-8911': 'diff --git a/src/sqlfluff/rules/convention/CV06.py '
                            'b/src/sqlfluff/rules/convention/CV06.py\n'
                            'index b41300b..703f7ef 100644\n'
                            '--- a/src/sqlfluff/rules/convention/CV06.py\n'
                            '+++ b/src/sqlfluff/rules/convention/CV06.py\n'
                            '@@ -259,6 +259,7 @@ class Rule_CV06(BaseRule):\n'
                            '         return LintResult(\n'
                            '             anchor=info.anchor_segment,\n'
                            '             fixes=fixes,\n'
                            '+            description="Semi-colon should be immediately after the '
                            'statement.",\n'
                            '         )\n'
                            ' \n'
                            '     def _handle_semicolon_newline(\n'
                            '@@ -340,6 +341,9 @@ class Rule_CV06(BaseRule):\n'
                            '         return LintResult(\n'
                            '             anchor=anchor_segment,\n'
                            '             fixes=fixes,\n'
                            '+            description=(\n'
                            '+                "Semi-colon should be on a new line after a multi-line '
                            'statement."\n'
                            '+            ),\n'
                            '         )\n'
                            ' \n'
                            '     def _create_semicolon_and_delete_whitespace(\n',
 'sqlfluff__sqlfluff-8944': 'diff --git a/src/sqlfluff/utils/reflow/reindent.py '
                            'b/src/sqlfluff/utils/reflow/reindent.py\n'
                            'index 8775249..088c78e 100644\n'
                            '--- a/src/sqlfluff/utils/reflow/reindent.py\n'
                            '+++ b/src/sqlfluff/utils/reflow/reindent.py\n'
                            '@@ -1019,6 +1019,10 @@ def _crawl_indent_points(\n'
                            '             # Is the next element a comment? If so - delay the decision until '
                            "we've\n"
                            '             # got any indents from after the comment too.\n'
                            '             #\n'
                            '+            # Empty rendered expressions also cannot take an indent. Their '
                            'source\n'
                            '+            # may be an inline conditional comma which renders on other loop\n'
                            '+            # iterations; forcing a break here would append one on every fix.\n'
                            '+            #\n'
                            '             # Also, some templaters might insert custom marker slices that are '
                            'of zero\n'
                            '             # source string length as a way of marking locations in the middle '
                            'of\n'
                            "             # templated output.  These don't correspond to real source code, "
                            'so we\n'
                            '@@ -1026,8 +1030,17 @@ def _crawl_indent_points(\n'
                            '             # to the comment case.\n'
                            '             if "comment" in elements[idx + 1].class_types or (\n'
                            '                 "placeholder" in elements[idx + 1].class_types\n'
                            '-                and cast(TemplateSegment, elements[idx + '
                            '1].segments[0]).source_str\n'
                            '-                == ""\n'
                            '+                and (\n'
                            '+                    cast(TemplateSegment, elements[idx + '
                            '1].segments[0]).source_str\n'
                            '+                    == ""\n'
                            '+                    or (\n'
                            '+                        not has_newline\n'
                            '+                        and cast(\n'
                            '+                            TemplateSegment, elements[idx + 1].segments[0]\n'
                            '+                        ).block_type\n'
                            '+                        == "templated"\n'
                            '+                    )\n'
                            '+                )\n'
                            '             ):\n'
                            '                 cached_indent_stats = indent_stats\n'
                            '                 # Create parts of a point to use later.\n',
 'sqlfluff__sqlfluff-9066': 'diff --git a/src/sqlfluff/cli/commands.py b/src/sqlfluff/cli/commands.py\n'
                            'index 84203ae..341299d 100644\n'
                            '--- a/src/sqlfluff/cli/commands.py\n'
                            '+++ b/src/sqlfluff/cli/commands.py\n'
                            '@@ -42,6 +42,7 @@ from sqlfluff.core import (\n'
                            '     dialect_selector,\n'
                            ' )\n'
                            ' from sqlfluff.core.config import progress_bar_configuration\n'
                            '+from sqlfluff.core.errors import SQLFluffSkipFile\n'
                            ' from sqlfluff.core.linter import LintingResult, ParsedString\n'
                            ' from sqlfluff.core.linter.linted_file import TMP_PRS_ERROR_TYPES\n'
                            ' from sqlfluff.core.plugin.host import get_plugin_manager\n'
                            '@@ -2045,7 +2046,24 @@ def render(\n'
                            '                     stdin_filename, require_dialect=False\n'
                            '                 )\n'
                            '         else:\n'
                            '-            raw_sql, file_config, _ = lnt.load_raw_file_and_config(path, '
                            'lnt.config)\n'
                            '+            try:\n'
                            '+                raw_sql, file_config, _ = lnt.load_raw_file_and_config(path, '
                            'lnt.config)\n'
                            '+            except SQLFluffSkipFile as skip_file_err:\n'
                            '+                # Mirror the skip handling used by `lint` and `parse`: report\n'
                            '+                # the reason as a warning rather than crashing with a '
                            'traceback.\n'
                            '+                logging.getLogger("sqlfluff").warning(str(skip_file_err))\n'
                            "+                # The byte limit is checked against the file's own config "
                            '(see\n'
                            '+                # `Linter.load_raw_file_and_config`), so resolve the same\n'
                            '+                # file-level config to decide whether the skip should fail.\n'
                            "+                # Inline config can't apply here: the file is never read.\n"
                            '+                skip_config = lnt.config.make_child_from_path(\n'
                            '+                    path, require_dialect=False\n'
                            '+                )\n'
                            '+                sys.exit(\n'
                            '+                    EXIT_FAIL\n'
                            '+                    if skip_config.get("large_file_skip_fail")\n'
                            '+                    else EXIT_SUCCESS\n'
                            '+                )\n'
                            '             fname = path\n'
                            ' \n'
                            '         # EXPERIMENTAL: let Rust drive the render (file reading + templater\n'
                            '@@ -2092,6 +2110,16 @@ def render(\n'
                            '             for v in rendered.templater_violations:\n'
                            '                 click.echo(formatter.format_violation(v))\n'
                            '             sys.exit(EXIT_FAIL)\n'
                            '+        elif not rendered.templated_variants:\n'
                            '+            # The input can be skipped without raising (e.g. when it is over\n'
                            '+            # `large_file_skip_char_limit`). The linter reports the reason as '
                            'a\n'
                            '+            # warning and returns no variants, so follow the same exit code\n'
                            '+            # policy as `lint` rather than indexing an empty list. The skip '
                            'is\n'
                            "+            # decided using the file's own config (including inline\n"
                            '+            # directives), so read `large_file_skip_fail` from there too.\n'
                            '+            sys.exit(\n'
                            '+                EXIT_FAIL if file_config.get("large_file_skip_fail") else '
                            'EXIT_SUCCESS\n'
                            '+            )\n'
                            '         else:\n'
                            '             _num_variants = len(rendered.templated_variants)\n'
                            '             if _num_variants > 1:\n',
 'sqlfluff__sqlfluff-9077': 'diff --git a/src/sqlfluff/utils/reflow/respace.py '
                            'b/src/sqlfluff/utils/reflow/respace.py\n'
                            'index 1dc1274..65d27c9 100644\n'
                            '--- a/src/sqlfluff/utils/reflow/respace.py\n'
                            '+++ b/src/sqlfluff/utils/reflow/respace.py\n'
                            '@@ -377,10 +377,13 @@ def process_spacing(\n'
                            '                 )\n'
                            '             )\n'
                            ' \n'
                            '-    # Turn the removal buffer updated segment buffer, last whitespace\n'
                            '-    # and associated fixes.\n'
                            '+    # Return the buffer without the removed segments, the remaining\n'
                            '+    # whitespace (if any) and the associated fixes. Removed segments are\n'
                            '+    # matched by identity, because a literal space and an adjacent templated\n'
                            '+    # space can compare equal, and only the duplicate should be removed.\n'
                            '+    removal_ids = {id(s) for s in removal_buffer}\n'
                            '     return (\n'
                            '-        [s for s in segment_buffer if s not in removal_buffer],\n'
                            '+        [s for s in segment_buffer if id(s) not in removal_ids],\n'
                            '         # We should have removed all other whitespace by now.\n'
                            '         last_whitespace[0] if last_whitespace else None,\n'
                            '         result_buffer,\n',
 'sympy__sympy-31087': 'diff --git a/sympy/core/function.py b/sympy/core/function.py\n'
                       'index 81e0fac65f..4268e264ea 100644\n'
                       '--- a/sympy/core/function.py\n'
                       '+++ b/sympy/core/function.py\n'
                       '@@ -2333,6 +2333,10 @@ class Subs(Expr):\n'
                       '     >>> s, ss\n'
                       '     (Subs(x, x, 0), Subs(y, y, 0))\n'
                       '     """\n'
                       '+\n'
                       '+    # Ensure generated substitution symbols do not collide with existing free '
                       'symbols in the expression.\n'
                       '+\n'
                       '+\n'
                       '     def __new__(cls, expr, variables, point, **assumptions):\n'
                       '         if not is_sequence(variables, Tuple):\n'
                       '             variables = [variables]\n'
                       '@@ -2383,9 +2387,9 @@ def mystr(expr, **settings):\n'
                       '             # because the new symbol that would be created is _1 but _1\n'
                       '             # is already mapped to 0 so __0 and __1 are used for the new\n'
                       '             # symbols\n'
                       '-            if any(r in expr.free_symbols and\n'
                       '-                   r in variables and\n'
                       '-                   Symbol(pre + mystr(point[variables.index(r)])) != r\n'
                       '+            if any(r in expr.free_symbols and (\n'
                       '+                   r not in variables or\n'
                       '+                   s_pts[point[variables.index(r)]] != r)\n'
                       '                    for _, r in reps):\n'
                       '                 pre += "_"\n'
                       '                 continue\n'
                       '@@ -2510,8 +2514,13 @@ def __hash__(self):\n'
                       '         return super().__hash__()\n'
                       ' \n'
                       '     def _hashable_content(self):\n'
                       '-        return (self._expr.xreplace(self.canonical_variables),\n'
                       '-            ) + tuple(ordered([(v, p) for v, p in\n'
                       '+        # Include substitution metadata to distinguish Subs objects that may '
                       'otherwise have identical canonicalized expressions.\n'
                       '+\n'
                       '+        return (\n'
                       '+            self._expr.xreplace(self.canonical_variables),\n'
                       '+            len(self.variables),\n'
                       '+            tuple(sorted(self.point, key=default_sort_key)),\n'
                       '+        ) + tuple(ordered([(v, p) for v, p in\n'
                       '             zip(self.variables, self.point) if not self.expr.has(v)]))\n'
                       ' \n'
                       '     def _eval_subs(self, old, new):\n',
 'sympy__sympy-31134': 'diff --git a/sympy/sets/handlers/union.py b/sympy/sets/handlers/union.py\n'
                       'index 430ff4e78a..cf51a63b39 100644\n'
                       '--- a/sympy/sets/handlers/union.py\n'
                       '+++ b/sympy/sets/handlers/union.py\n'
                       '@@ -125,8 +125,8 @@ def _(a, b):\n'
                       '                                       a.end.is_finite)\n'
                       '     if open_left_in_b_and_finite or open_right_in_b_and_finite:\n'
                       '         # Fill in my end points and return\n'
                       '-        open_left = a.left_open and a.start not in b\n'
                       '-        open_right = a.right_open and a.end not in b\n'
                       '+        open_left = a.left_open and not open_left_in_b_and_finite\n'
                       '+        open_right = a.right_open and not open_right_in_b_and_finite\n'
                       '         new_a = Interval(a.start, a.end, open_left, open_right)\n'
                       '         return {new_a, b}\n'
                       '     return None\n',
 'sympy__sympy-31175': 'diff --git a/sympy/printing/mathml.py b/sympy/printing/mathml.py\n'
                       'index 514f33e85e..1149a8233f 100644\n'
                       '--- a/sympy/printing/mathml.py\n'
                       '+++ b/sympy/printing/mathml.py\n'
                       '@@ -1150,17 +1150,15 @@ def _print_Derivative(self, e):\n'
                       '         dim = 0  # Total diff dimension, for numerator\n'
                       '         for sym, num in reversed(e.variable_count):\n'
                       '             dim += num\n'
                       '-            if num >= 2:\n'
                       "-                x = self.dom.createElement('msup')\n"
                       "-                xx = self.dom.createElement('mo')\n"
                       '-                xx.appendChild(self.dom.createTextNode(d))\n'
                       '-                x.appendChild(xx)\n'
                       '-                x.appendChild(self._print(num))\n'
                       '-            else:\n'
                       "-                x = self.dom.createElement('mo')\n"
                       '-                x.appendChild(self.dom.createTextNode(d))\n'
                       "+            x = self.dom.createElement('mo')\n"
                       '+            x.appendChild(self.dom.createTextNode(d))\n'
                       '             m.appendChild(x)\n'
                       '             y = self._print(sym)\n'
                       '+            if num >= 2:\n'
                       "+                power = self.dom.createElement('msup')\n"
                       '+                power.appendChild(y)\n'
                       '+                power.appendChild(self._print(num))\n'
                       '+                y = power\n'
                       '             m.appendChild(y)\n'
                       ' \n'
                       "         mnum = self.dom.createElement('mrow')\n",
 'sympy__sympy-31181': 'diff --git a/sympy/ntheory/modular.py b/sympy/ntheory/modular.py\n'
                       'index d69495e1e4..f890505c37 100644\n'
                       '--- a/sympy/ntheory/modular.py\n'
                       '+++ b/sympy/ntheory/modular.py\n'
                       '@@ -31,9 +31,9 @@ def crt(m, v, symmetric=False, check=True):\n'
                       '     returned, else \\|f\\| will be less than or equal to the LCM of the\n'
                       '     moduli, and thus f may be negative.\n'
                       ' \n'
                       '-    If the moduli are not co-prime the correct result will be returned\n'
                       '-    if/when the test of the result is found to be incorrect. This result\n'
                       '-    will be None if there is no solution.\n'
                       '+    If the moduli are not co-prime, ``solve_congruence`` is used to return\n'
                       '+    the canonical solution modulo the LCM of the moduli (or ``None`` if no\n'
                       '+    solution exists).\n'
                       ' \n'
                       '     The keyword ``check`` can be set to False if it is known that the moduli\n'
                       '     are coprime.\n'
                       '@@ -69,10 +69,10 @@ def crt(m, v, symmetric=False, check=True):\n'
                       "     Note: the order of gf_crt's arguments is reversed relative to crt,\n"
                       '     and that solve_congruence takes residue, modulus pairs.\n'
                       ' \n'
                       "-    Programmer's note: rather than checking that all pairs of moduli share\n"
                       '-    no GCD (an O(n**2) test) and rather than factoring all moduli and seeing\n'
                       '-    that there is no factor in common, a check that the result gives the\n'
                       '-    indicated residuals is performed -- an O(n) operation.\n'
                       "+    Programmer's note: rather than checking all O(n**2) pairs of moduli for\n"
                       '+    common factors, pairwise coprimality is tested by checking ``gcd(mm, mi)``\n'
                       '+    against the running product ``mm`` (n GCD calls), falling back to\n'
                       '+    ``solve_congruence`` when any common factor is found.\n'
                       ' \n'
                       '     See Also\n'
                       '     ========\n'
                       '@@ -83,17 +83,22 @@ def crt(m, v, symmetric=False, check=True):\n'
                       '     if check:\n'
                       '         m = list(map(as_int, m))\n'
                       '         v = list(map(as_int, v))\n'
                       '-\n'
                       '-    result = gf_crt(v, m, ZZ)\n'
                       '-    mm = prod(m)\n'
                       '-\n'
                       '-    if check:\n'
                       '-        if not all(v % m == result % m for v, m in zip(v, m)):\n'
                       '+        mm = 1\n'
                       '+        coprime = True\n'
                       '+        for mi in m:\n'
                       '+            if gcd(mm, mi) != 1:\n'
                       '+                coprime = False\n'
                       '+                break\n'
                       '+            mm *= mi\n'
                       '+        if not coprime:\n'
                       '             result = solve_congruence(*list(zip(v, m)),\n'
                       '                     check=False, symmetric=symmetric)\n'
                       '             if result is None:\n'
                       '                 return result\n'
                       '-            result, mm = result\n'
                       '+            return int(result[0]), int(result[1])\n'
                       '+    else:\n'
                       '+        mm = prod(m)\n'
                       '+    result = gf_crt(v, m, ZZ)\n'
                       ' \n'
                       '     if symmetric:\n'
                       '         return int(symmetric_residue(result, mm)), int(mm)\n',
 'sympy__sympy-31197': 'diff --git a/sympy/polys/polytools.py b/sympy/polys/polytools.py\n'
                       'index d99f1124fb..b3b3c658aa 100644\n'
                       '--- a/sympy/polys/polytools.py\n'
                       '+++ b/sympy/polys/polytools.py\n'
                       '@@ -12,6 +12,7 @@\n'
                       '     S, Expr, Add, Tuple\n'
                       ' )\n'
                       ' from sympy.core.basic import Basic\n'
                       '+from sympy.core.sorting import default_sort_key\n'
                       ' from sympy.core.decorators import _sympifyit\n'
                       ' from sympy.core.exprtools import Factors, factor_nc, factor_terms\n'
                       ' from sympy.core.evalf import (\n'
                       '@@ -6728,12 +6729,12 @@ def _sorted_factors(factors, method):\n'
                       '         def key(obj):\n'
                       '             poly, exp = obj\n'
                       '             rep = poly.rep.to_list()\n'
                       '-            return (exp, len(rep), len(poly.gens), str(poly.domain), rep)\n'
                       '+            return (default_sort_key(exp), len(rep), len(poly.gens), '
                       'str(poly.domain), rep)\n'
                       '     else:\n'
                       '         def key(obj):\n'
                       '             poly, exp = obj\n'
                       '             rep = poly.rep.to_list()\n'
                       '-            return (len(rep), len(poly.gens), exp, str(poly.domain), rep)\n'
                       '+            return (len(rep), len(poly.gens), default_sort_key(exp), '
                       'str(poly.domain), rep)\n'
                       ' \n'
                       '     return sorted(factors, key=key)\n'
                       ' \n',
 'sympy__sympy-c181b216': 'diff --git a/sympy/algebras/quaternion.py b/sympy/algebras/quaternion.py\n'
                          'index fdf0b4cbf5..edfc89796c 100644\n'
                          '--- a/sympy/algebras/quaternion.py\n'
                          '+++ b/sympy/algebras/quaternion.py\n'
                          '@@ -690,9 +690,19 @@ def from_rotation_matrix(cls, M):\n'
                          '         c = sqrt(absQ - M[0, 0] + M[1, 1] - M[2, 2]) / 2\n'
                          '         d = sqrt(absQ - M[0, 0] - M[1, 1] + M[2, 2]) / 2\n'
                          ' \n'
                          '-        b = b * sign(M[2, 1] - M[1, 2])\n'
                          '-        c = c * sign(M[0, 2] - M[2, 0])\n'
                          '-        d = d * sign(M[1, 0] - M[0, 1])\n'
                          '+        if a.is_zero or a == 0:\n'
                          '+            if b.is_zero is False or b != 0:\n'
                          '+                s10 = M[0, 1] + M[1, 0]\n'
                          '+                s20 = M[0, 2] + M[2, 0]\n'
                          '+                c = c * sign(s10) if s10 != 0 else c\n'
                          '+                d = d * sign(s20) if s20 != 0 else d\n'
                          '+            elif c.is_zero is False or c != 0:\n'
                          '+                s21 = M[1, 2] + M[2, 1]\n'
                          '+                d = d * sign(s21) if s21 != 0 else d\n'
                          '+        else:\n'
                          '+            b = b * sign(M[2, 1] - M[1, 2])\n'
                          '+            c = c * sign(M[0, 2] - M[2, 0])\n'
                          '+            d = d * sign(M[1, 0] - M[0, 1])\n'
                          ' \n'
                          '         return Quaternion(a, b, c, d)\n'
                          ' \n',
 'sympy__sympy-c76869de': 'diff --git a/sympy/matrices/sparse.py b/sympy/matrices/sparse.py\n'
                          'index 38b5509bd5..c924209e8b 100644\n'
                          '--- a/sympy/matrices/sparse.py\n'
                          '+++ b/sympy/matrices/sparse.py\n'
                          "@@ -414,7 +414,7 @@ def solve_least_squares(self, rhs, method='LDL'):\n"
                          '         1.5\n'
                          ' \n'
                          '         """\n'
                          '-        t = self.T\n'
                          '+        t = self.H\n'
                          '         return (t*self).inv(method=method)*t*rhs\n'
                          ' \n'
                          "     def solve(self, rhs, method='LDL'):\n",
 'sympy__sympy-c78db9ed': 'diff --git a/sympy/matrices/expressions/blockmatrix.py '
                          'b/sympy/matrices/expressions/blockmatrix.py\n'
                          'index 9464100afa..18a55704d2 100644\n'
                          '--- a/sympy/matrices/expressions/blockmatrix.py\n'
                          '+++ b/sympy/matrices/expressions/blockmatrix.py\n'
                          '@@ -830,7 +830,7 @@ def bc_transpose(expr):\n'
                          ' \n'
                          ' def bc_inverse(expr):\n'
                          '     if isinstance(expr.arg, BlockDiagMatrix):\n'
                          '-        return expr.inverse()\n'
                          '+        return expr.arg.inverse()\n'
                          ' \n'
                          '     expr2 = blockinverse_1x1(expr)\n'
                          '     if expr != expr2:\n',
 'sympy__sympy-ca1cc8de': 'diff --git a/sympy/printing/pycode.py b/sympy/printing/pycode.py\n'
                          'index c3002c5b0a..cbd6553731 100644\n'
                          '--- a/sympy/printing/pycode.py\n'
                          '+++ b/sympy/printing/pycode.py\n'
                          '@@ -259,6 +259,10 @@ def _print_Relational(self, expr):\n'
                          "             return '({lhs} {op} {rhs})'.format(op=expr.rel_op, lhs=lhs, "
                          'rhs=rhs)\n'
                          '         return super()._print_Relational(expr)\n'
                          ' \n'
                          '+    def _print_Not(self, expr):\n'
                          '+        PREC = precedence(expr)\n'
                          "+        return self._operators['not'] + ' ' + self.parenthesize(expr.args[0], "
                          'PREC)\n'
                          '+\n'
                          '     def _print_ITE(self, expr):\n'
                          '         from sympy.functions.elementary.piecewise import Piecewise\n'
                          '         return self._print(expr.rewrite(Piecewise))\n'
                          '@@ -642,10 +646,6 @@ def _print_sign(self, e):\n'
                          "         return '(0.0 if {e} == 0 else {f}(1, {e}))'.format(\n"
                          "             f=self._module_format('math.copysign'), e=self._print(e.args[0]))\n"
                          ' \n'
                          '-    def _print_Not(self, expr):\n'
                          '-        PREC = precedence(expr)\n'
                          "-        return self._operators['not'] + ' ' + self.parenthesize(expr.args[0], "
                          'PREC)\n'
                          '-\n'
                          '     def _print_IndexedBase(self, expr):\n'
                          '         return expr.name\n'
                          ' \n',
 'sympy__sympy-cb1e66de': 'diff --git a/sympy/matrices/sparse.py b/sympy/matrices/sparse.py\n'
                          'index c924209e8b..c5b2a65d7c 100644\n'
                          '--- a/sympy/matrices/sparse.py\n'
                          '+++ b/sympy/matrices/sparse.py\n'
                          '@@ -253,38 +253,6 @@ def _eval_inverse(self, **kwargs):\n'
                          "                         iszerofunc=kwargs.get('iszerofunc', _iszero),\n"
                          "                         try_block_diag=kwargs.get('try_block_diag', False))\n"
                          ' \n'
                          '-    def applyfunc(self, f):\n'
                          '-        """Apply a function to each element of the matrix.\n'
                          '-\n'
                          '-        Examples\n'
                          '-        ========\n'
                          '-\n'
                          '-        >>> from sympy import SparseMatrix\n'
                          '-        >>> m = SparseMatrix(2, 2, lambda i, j: i*2+j)\n'
                          '-        >>> m\n'
                          '-        Matrix([\n'
                          '-        [0, 1],\n'
                          '-        [2, 3]])\n'
                          '-        >>> m.applyfunc(lambda i: 2*i)\n'
                          '-        Matrix([\n'
                          '-        [0, 2],\n'
                          '-        [4, 6]])\n'
                          '-\n'
                          '-        """\n'
                          '-        if not callable(f):\n'
                          '-            raise TypeError("`f` must be callable.")\n'
                          '-\n'
                          '-        # XXX: This only applies the function to the nonzero elements of the\n'
                          '-        # matrix so is inconsistent with DenseMatrix.applyfunc e.g.\n'
                          '-        #   zeros(2, 2).applyfunc(lambda x: x + 1)\n'
                          '-        dok = {}\n'
                          '-        for k, v in self.todok().items():\n'
                          '-            fv = f(v)\n'
                          '-            if fv != 0:\n'
                          '-                dok[k] = fv\n'
                          '-\n'
                          '-        return self.from_dok(self.rows, self.cols, dok)\n'
                          '-\n'
                          '     def as_immutable(self):\n'
                          '         """Returns an Immutable version of this Matrix."""\n'
                          '         from .immutable import ImmutableSparseMatrix\n'}

NATIVE_HOLDOUT_EXT20_IDS: list[str] = [item["task_id"] for item in NATIVE_HOLDOUT_EXT20_SPECS_RAW]

NATIVE_HOLDOUT_EXT20_TASKS: dict[str, F2PTaskSpec] = {
    item["task_id"]: F2PTaskSpec(
        task_id=item["task_id"],
        repo_name=item["repo_name"],
        target_relpath=item["target_relpath"],
        pytest_args=list(item["pytest_args"]),
        bug_patch="",
        anchor_hint=item.get("anchor_hint"),
        problem_statement=item.get("problem_statement", ""),
        python_executable=None,
        extra_relpaths=tuple(item.get("extra_relpaths", ())),
        base_commit=item["base_commit"],
        test_patch=item["test_patch"],
    )
    for item in NATIVE_HOLDOUT_EXT20_SPECS_RAW
}

NATIVE_HIST_HOLDOUT_35_IDS: list[str] = list(NATIVE_HIST_HOLDOUT_15_IDS) + NATIVE_HOLDOUT_EXT20_IDS
NATIVE_HISTORICAL_55_IDS: list[str] = list(NATIVE_HIST_TRAIN_20_IDS) + NATIVE_HIST_HOLDOUT_35_IDS

NATIVE_HISTORICAL_55_TASKS: dict[str, F2PTaskSpec] = {
    **NATIVE_HISTORICAL_35_TASKS,
    **NATIVE_HOLDOUT_EXT20_TASKS,
}

NATIVE_HISTORICAL_55_GOLD_PATCHES: dict[str, str] = {
    **NATIVE_HISTORICAL_35_GOLD_PATCHES,
    **NATIVE_HOLDOUT_EXT20_GOLD_PATCHES,
}


def build_f2p_evaluator_with_native_55(
    repos_dir: str = "dataset/repos",
    timeout_sec: int = 30,
) -> F2PPatchEvaluator:
    """构造包含全部 99 题（含 55 道跨 4 仓原生历史真题：Train-20 + Holdout-35）的评测器。"""
    all_tasks = {
        **DEFAULT_F2P_TASKS,
        **EXTENDED_STRATIFIED_24_TASKS,
        **SWEBENCH_HISTORICAL_TASKS,
        **CROSS_REPO_NATIVE_HIST_15_TASKS,
        **NATIVE_HOLDOUT_EXT20_TASKS,
    }
    return F2PPatchEvaluator(repos_dir=repos_dir, tasks=all_tasks, timeout_sec=timeout_sec)
