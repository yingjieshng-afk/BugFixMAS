"""Phase 9 / I-5：跨四仓库 35 道 100% 零人工注入原生历史真题库（requests 5 + sqlfluff 5 + astropy 5 + sympy 20）。

构建准则：
- 全部从各官方仓库真实历史 Bug 修复 PR 提取：40 位父提交 `base_commit = fix_commit~1`、真实 `test_patch`、真实 `gold_patch`、`bug_patch=""`；
- 严格零交集分层切分：
  - `NATIVE_HIST_TRAIN_20_IDS`   : sympy 10 + requests 3 + sqlfluff 3 + astropy 4 = 20 题
  - `NATIVE_HIST_HOLDOUT_15_IDS` : sympy 10 (原 SWEBENCH_HIST_HOLDOUT_10_IDS) + requests 2 + sqlfluff 2 + astropy 1 = 15 题
"""
from __future__ import annotations

from src.dataset.f2p_patch_evaluator import (
    DEFAULT_F2P_TASKS,
    EXTENDED_STRATIFIED_24_TASKS,
    F2PPatchEvaluator,
    F2PTaskSpec,
    SWEBENCH_HISTORICAL_TASKS,
)
from src.dataset.swebench_historical_tasks import (
    SWEBENCH_GOLD_PATCHES,
    SWEBENCH_HIST_HOLDOUT_10_IDS,
    SWEBENCH_HISTORICAL_10_IDS,
)

CROSS_REPO_NATIVE_HIST_15_SPECS_RAW: list[dict] = [{'task_id': 'requests__requests-7427',
  'repo_name': 'requests',
  'fix_commit': 'a4f9a5999bdb9bf2d6e7c8aa973b28cacb17134f',
  'base_commit': '3816cfa1abd42dca21b9e837f26c59b246016aaf',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py',
                  '-k',
                  'test_should_bypass_proxies_no_proxy_domain_boundary or '
                  'test_should_bypass_proxies_no_proxy'],
  'test_patch': 'diff --git a/tests/test_utils.py b/tests/test_utils.py\n'
                'index 2745ef1..091a9fd 100644\n'
                '--- a/tests/test_utils.py\n'
                '+++ b/tests/test_utils.py\n'
                '@@ -844,6 +844,29 @@ def test_should_bypass_proxies_no_proxy(url, expected, monkeypatch):\n'
                '     assert should_bypass_proxies(url, no_proxy=no_proxy) == expected\n'
                ' \n'
                ' \n'
                '+@pytest.mark.parametrize(\n'
                '+    "url, expected",\n'
                '+    (\n'
                '+        ("http://localhost/", True),\n'
                '+        ("http://anotherdomain.com:8888/", True),\n'
                '+        ("http://newdomain.com:1234/", True),\n'
                '+        ("http://www.newdomain.com:1234/", True),\n'
                '+        ("http://foo.d.o.t/", True),\n'
                '+        ("http://d.o.t/", True),\n'
                '+        ("http://prelocalhost/", False),\n'
                '+        ("http://newdomain.com/", False),\n'
                '+        ("http://newdomain.com:1235/", False),\n'
                '+    ),\n'
                '+)\n'
                '+def test_should_bypass_proxies_no_proxy_domain_boundary(url, expected):\n'
                '+    """Ensure no_proxy matching respects domain boundaries and does not\n'
                '+    greedily match domains that merely endswith the no_proxy entry.\n'
                '+    See CPython bpo-39057.\n'
                '+    """\n'
                '+    no_proxy = "localhost, anotherdomain.com, newdomain.com:1234, .d.o.t"\n'
                '+    assert should_bypass_proxies(url, no_proxy=no_proxy) == expected\n'
                '+\n'
                '+\n'
                ' @pytest.mark.skipif(os.name != "nt", reason="Test only on Windows")\n'
                ' @pytest.mark.parametrize(\n'
                '     "url, expected, override",\n',
  'anchor_hint': 'should_bypass_proxies',
  'problem_statement': 'Proxy bypass domain-boundary bug in `requests.utils.should_bypass_proxies` '
                       '(bpo-39057 / #7427): matching `no_proxy` entries with raw `.endswith(host)` greedily '
                       'matches unrelated domains that merely share a suffix (e.g., `http://prelocalhost/` '
                       'matching `localhost`) or mishandles leading-dot entries like `.d.o.t` and explicit '
                       '`host:port` entries.',
  'python_executable': None},
 {'task_id': 'requests__requests-7315',
  'repo_name': 'requests',
  'fix_commit': 'fd628095d7b9ddbf3e987d8a4bf0e6062768916f',
  'base_commit': 'e8d2c015eecda8273612dd4562425e00cd164ba5',
  'target_relpath': 'src/requests/adapters.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_adapters.py', '-k', 'test_request_url_handles_leading_path_separators'],
  'test_patch': 'diff --git a/tests/test_adapters.py b/tests/test_adapters.py\n'
                'index 6c55d5a..303e4cc 100644\n'
                '--- a/tests/test_adapters.py\n'
                '+++ b/tests/test_adapters.py\n'
                '@@ -1,8 +1,8 @@\n'
                ' import requests.adapters\n'
                ' \n'
                ' \n'
                '-def test_request_url_trims_leading_path_separators():\n'
                '+def test_request_url_handles_leading_path_separators():\n'
                '     """See also https://github.com/psf/requests/issues/6643."""\n'
                '     a = requests.adapters.HTTPAdapter()\n'
                '     p = requests.Request(method="GET", url="http://127.0.0.1:10000//v:h").prepare()\n'
                '-    assert "/v:h" == a.request_url(p, {})\n'
                '+    assert "//v:h" == a.request_url(p, {})\n',
  'anchor_hint': 'def request_url',
  'problem_statement': 'Leading path separator stripping regression in '
                       '`requests.adapters.HTTPAdapter.request_url` (#7315): URLs whose `request.path_url` '
                       'starts with multiple slashes (such as `http://127.0.0.1:10000//v:h`) have leading '
                       'slashes collapsed to `/v:h` instead of preserving `//v:h`.',
  'python_executable': None},
 {'task_id': 'requests__requests-6592',
  'repo_name': 'requests',
  'fix_commit': '3b5978fc5d1c121d70e83ddf59379cf36418b4ce',
  'base_commit': '1ddf014f477c322197400c365aef9fab56e25e40',
  'target_relpath': 'src/requests/status_codes.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_requests.py', '-k', 'test_status_code_425'],
  'test_patch': 'diff --git a/tests/test_requests.py b/tests/test_requests.py\n'
                'index a71fe7d..34796dc 100644\n'
                '--- a/tests/test_requests.py\n'
                '+++ b/tests/test_requests.py\n'
                '@@ -2795,3 +2795,18 @@ class TestPreparingURLs:\n'
                '         with pytest.raises(requests.exceptions.JSONDecodeError) as excinfo:\n'
                '             r.json()\n'
                '         assert excinfo.value.doc == r.text\n'
                '+\n'
                '+    def test_status_code_425(self):\n'
                '+        r1 = requests.codes.get("TOO_EARLY")\n'
                '+        r2 = requests.codes.get("too_early")\n'
                '+        r3 = requests.codes.get("UNORDERED")\n'
                '+        r4 = requests.codes.get("unordered")\n'
                '+        r5 = requests.codes.get("UNORDERED_COLLECTION")\n'
                '+        r6 = requests.codes.get("unordered_collection")\n'
                '+\n'
                '+        assert r1 == 425\n'
                '+        assert r2 == 425\n'
                '+        assert r3 == 425\n'
                '+        assert r4 == 425\n'
                '+        assert r5 == 425\n'
                '+        assert r6 == 425\n',
  'anchor_hint': '_codes =',
  'problem_statement': 'Missing RFC 8470 status code alias in `requests.status_codes` (#6592): HTTP status '
                       'code `425` only registers `unordered_collection` and `unordered`, so '
                       "`requests.codes.get('TOO_EARLY')` and `requests.codes.get('too_early')` return "
                       '`None` instead of `425`.',
  'python_executable': None},
 {'task_id': 'requests__requests-7309',
  'repo_name': 'requests',
  'fix_commit': 'f0198e6dfc431a2293dc16e1b1e8fcddc910a7f3',
  'base_commit': 'bc7dd0fc4d56e808bcdd85ac2d797b3107c89259',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py',
                  '-k',
                  'test_parse_dict_header or test__parse_content_type_header or '
                  'test_get_encoding_from_headers'],
  'test_patch': 'diff --git a/tests/test_utils.py b/tests/test_utils.py\n'
                'index 31ba00c..2745ef1 100644\n'
                '--- a/tests/test_utils.py\n'
                '+++ b/tests/test_utils.py\n'
                '@@ -596,7 +596,6 @@ def test_parse_dict_header(value, expected):\n'
                '                 {\n'
                '                     "boundary": "something",\n'
                '                     "boundary2": "something_else",\n'
                '-                    "no_equals": True,\n'
                '                 },\n'
                '             ),\n'
                '         ),\n'
                '@@ -607,7 +606,6 @@ def test_parse_dict_header(value, expected):\n'
                '                 {\n'
                '                     "boundary": "something",\n'
                '                     "boundary2": "something_else",\n'
                '-                    "no_equals": True,\n'
                '                 },\n'
                '             ),\n'
                '         ),\n'
                '@@ -618,7 +616,6 @@ def test_parse_dict_header(value, expected):\n'
                '                 {\n'
                '                     "boundary": "something",\n'
                '                     "boundary2": "something_else",\n'
                '-                    "no_equals": True,\n'
                '                 },\n'
                '             ),\n'
                '         ),\n'
                '@@ -629,7 +626,6 @@ def test_parse_dict_header(value, expected):\n'
                '                 {\n'
                '                     "boundary": "something",\n'
                '                     "boundary2": "something_else",\n'
                '-                    "no_equals": True,\n'
                '                 },\n'
                '             ),\n'
                '         ),\n'
                '@@ -649,6 +645,10 @@ def test__parse_content_type_header(value, expected):\n'
                '             "utf-8",\n'
                '         ),\n'
                '         (CaseInsensitiveDict({"content-type": "text/plain"}), "ISO-8859-1"),\n'
                '+        (\n'
                '+            CaseInsensitiveDict({"content-type": "text/html; charset"}),\n'
                '+            "ISO-8859-1",\n'
                '+        ),\n'
                '     ),\n'
                ' )\n'
                ' def test_get_encoding_from_headers(value, expected):\n',
  'anchor_hint': 'def _parse_content_type_header',
  'problem_statement': 'Malformed `Content-Type` parameter parsing bug in '
                       '`requests.utils._parse_content_type_header` (#7309): bare parameter tokens without '
                       '`=` (e.g. `Content-Type: text/html; charset`) are stored in `params_dict` with '
                       'boolean value `True` instead of being ignored, causing `get_encoding_from_headers` '
                       'to fail.',
  'python_executable': None},
 {'task_id': 'requests__requests-6628',
  'repo_name': 'requests',
  'fix_commit': '3ff3ff21dd45957c9e143cd500291959bb15f690',
  'base_commit': '96b22fa18c00831656ee4b286bf1c9062459b00a',
  'target_relpath': 'src/requests/exceptions.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_requests.py', '-k', 'test_json_decode_errors_are_serializable_deserializable'],
  'test_patch': 'diff --git a/tests/test_requests.py b/tests/test_requests.py\n'
                'index 34796dc..77aac3f 100644\n'
                '--- a/tests/test_requests.py\n'
                '+++ b/tests/test_requests.py\n'
                '@@ -2810,3 +2810,13 @@ class TestPreparingURLs:\n'
                '         assert r4 == 425\n'
                '         assert r5 == 425\n'
                '         assert r6 == 425\n'
                '+\n'
                '+\n'
                '+def test_json_decode_errors_are_serializable_deserializable():\n'
                '+    json_decode_error = requests.exceptions.JSONDecodeError(\n'
                '+        "Extra data",\n'
                '+        \'{"responseCode":["706"],"data":null}{"responseCode":["706"],"data":null}\',\n'
                '+        36,\n'
                '+    )\n'
                '+    deserialized_error = pickle.loads(pickle.dumps(json_decode_error))\n'
                '+    assert repr(json_decode_error) == repr(deserialized_error)\n',
  'anchor_hint': 'class JSONDecodeError',
  'problem_statement': '`requests.exceptions.JSONDecodeError` instances cannot be unpickled (#6628): calling '
                       '`pickle.loads(pickle.dumps(err))` fails because MRO resolves `__reduce__` to '
                       '`IOError.__reduce__` rather than `CompatJSONDecodeError.__reduce__`, dropping '
                       'positional arguments required for instantiation.',
  'python_executable': None},
 {'task_id': 'sqlfluff__sqlfluff-9231',
  'repo_name': 'sqlfluff',
  'fix_commit': 'ccfe958df1deb101d04365546eba98886525f794',
  'base_commit': '9b2826575fe64d29ea2560cc363bc3fd66f5014c',
  'target_relpath': 'src/sqlfluff/rules/layout/LT12.py',
  'extra_relpaths': (),
  'pytest_args': ['test/rules/std_LT12_test.py',
                  '-k',
                  'test_rules_LT12_empty_file_no_violation or test_rules_LT12_LT13_empty_file_fix_is_stable '
                  'or test_rules_LT12_trailing_empty_template_still_needs_newline or '
                  'test_rules_LT12_empty_file_default_rules_fix_is_stable'],
  'test_patch': 'diff --git a/test/rules/std_LT12_test.py b/test/rules/std_LT12_test.py\n'
                'new file mode 100644\n'
                'index 0000000..7b01eb2\n'
                '--- /dev/null\n'
                '+++ b/test/rules/std_LT12_test.py\n'
                '@@ -0,0 +1,65 @@\n'
                '+"""Tests for rule LT12 (layout.end_of_file) on an empty file.\n'
                '+\n'
                "+An empty file has no content to terminate, so LT12 shouldn't ask for a trailing\n"
                '+newline. If it does, LT13 removes that newline as a leading one, and successive\n'
                '+`fix` runs flip the file between empty and a single newline forever.\n'
                '+"""\n'
                '+\n'
                '+import pytest\n'
                '+\n'
                '+from sqlfluff.core import FluffConfig, Linter\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize("templater", ["raw", "jinja"])\n'
                '+def test_rules_LT12_empty_file_no_violation(templater):\n'
                '+    """An empty file has nothing to terminate."""\n'
                '+    linter = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={"dialect": "ansi", "rules": "LT12", "templater": templater}\n'
                '+        )\n'
                '+    )\n'
                '+    result = linter.lint_string("", fix=True)\n'
                '+    assert not result.get_violations()\n'
                '+    assert result.fix_string()[0] == ""\n'
                '+\n'
                '+\n'
                '+def test_rules_LT12_LT13_empty_file_fix_is_stable():\n'
                '+    """LT12 and LT13 must agree on the result for an empty file."""\n'
                '+    linter = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={"dialect": "ansi", "rules": "LT12,LT13", "templater": "raw"}\n'
                '+        )\n'
                '+    )\n'
                '+    first = linter.lint_string("", fix=True).fix_string()[0]\n'
                '+    second = linter.lint_string(first, fix=True).fix_string()[0]\n'
                '+    assert first == second == ""\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize(\n'
                '+    "source",\n'
                '+    [\n'
                '+        "SELECT 1\\n{% if false %}x{% endif %}",\n'
                '+        "SELECT 1\\n{{ \'\' }}",\n'
                '+        "SELECT 1{% if false %}x{% endif %}",\n'
                '+    ],\n'
                '+)\n'
                '+def test_rules_LT12_trailing_empty_template_still_needs_newline(source):\n'
                '+    """A trailing block that renders to nothing doesn\'t make the file empty."""\n'
                '+    linter = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={"dialect": "ansi", "rules": "LT12", "templater": "jinja"}\n'
                '+        )\n'
                '+    )\n'
                '+    result = linter.lint_string(source, fix=True)\n'
                '+    assert [v.rule_code() for v in result.get_violations()] == ["LT12"]\n'
                '+    assert result.fix_string()[0].endswith("\\n")\n'
                '+\n'
                '+\n'
                '+def test_rules_LT12_empty_file_default_rules_fix_is_stable():\n'
                '+    """With every rule enabled, `fix` leaves an empty file empty."""\n'
                '+    linter = Linter(\n'
                '+        config=FluffConfig(overrides={"dialect": "ansi", "templater": "raw"})\n'
                '+    )\n'
                '+    first = linter.lint_string("", fix=True).fix_string()[0]\n'
                '+    second = linter.lint_string(first, fix=True).fix_string()[0]\n'
                '+    assert first == second == ""\n',
  'anchor_hint': 'class Rule_LT12',
  'problem_statement': 'Rule `LT12` (`layout.end_of_file`) adds a trailing newline to completely empty files '
                       'when a trailing placeholder segment is encountered (#9231), causing `LT12` and '
                       "`LT13` to oscillate endlessly between `''` and `'\\n'` on `lint_string('', "
                       'fix=True)`.',
  'python_executable': None},
 {'task_id': 'sqlfluff__sqlfluff-9244',
  'repo_name': 'sqlfluff',
  'fix_commit': 'f407c1a6b305a9798ca247f438df1b85ec9684c7',
  'base_commit': 'c95c3311af8ea7799ad1d4f8362207b501b7ca61',
  'target_relpath': 'src/sqlfluff/core/config/fluffconfig.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/config/set_value_types_test.py',
                  '-k',
                  'test_set_value_scalar_types or test_set_value_controls_jinja_dbt_builtins'],
  'test_patch': 'diff --git a/test/core/config/set_value_types_test.py '
                'b/test/core/config/set_value_types_test.py\n'
                'new file mode 100644\n'
                'index 0000000..0f1a088\n'
                '--- /dev/null\n'
                '+++ b/test/core/config/set_value_types_test.py\n'
                '@@ -0,0 +1,62 @@\n'
                '+"""Regression tests for values set through the configuration API."""\n'
                '+\n'
                '+from decimal import Decimal\n'
                '+\n'
                '+import pytest\n'
                '+\n'
                '+from sqlfluff.core import FluffConfig, Linter\n'
                '+\n'
                '+\n'
                '+class _CustomFloat(float):\n'
                '+    def __int__(self):\n'
                '+        return 7\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize(\n'
                '+    "value, expected",\n'
                '+    [\n'
                '+        (True, True),\n'
                '+        (False, False),\n'
                '+        (2.75, 2.75),\n'
                '+        (None, None),\n'
                '+        (2, 2),\n'
                '+        (" true ", True),\n'
                '+        ("false", False),\n'
                '+        ("02", 2),\n'
                '+        ("2.75", 2.75),\n'
                '+        ("None", None),\n'
                '+        ("text", "text"),\n'
                '+        (b"12", 12),\n'
                '+        (Decimal("2.75"), 2),\n'
                '+        (_CustomFloat(2.75), 7),\n'
                '+    ],\n'
                '+)\n'
                '+def test_set_value_scalar_types(value, expected):\n'
                '+    """Preserve typed scalars and keep the existing coercions."""\n'
                '+    config = FluffConfig(overrides={"dialect": "ansi"}, ignore_local_config=True)\n'
                '+    path = ("templater", "jinja", "context", "value")\n'
                '+    config.set_value(path, value)\n'
                '+    missing = object()\n'
                '+    actual = config.get(path[-1], section=path[:-1], default=missing)\n'
                '+\n'
                '+    assert actual is not missing\n'
                '+    assert type(actual) is type(expected)\n'
                '+    assert actual == expected\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize("enabled", [True, False])\n'
                '+def test_set_value_controls_jinja_dbt_builtins(enabled):\n'
                '+    """Render with the assigned Python boolean."""\n'
                '+    config = FluffConfig(overrides={"dialect": "ansi"}, ignore_local_config=True)\n'
                '+    config.set_value(("templater", "jinja", "apply_dbt_builtins"), enabled)\n'
                '+    rendered = Linter(config=config).render_string(\n'
                '+        "select * from {{ ref(\'table\') }}", "<string>", config, "utf8"\n'
                '+    )\n'
                '+\n'
                '+    if enabled:\n'
                '+        assert not rendered.templater_violations\n'
                '+        assert rendered.templated_variants[0].templated_str == "select * from table"\n'
                '+    else:\n'
                '+        assert [violation.desc() for violation in rendered.templater_violations] == [\n'
                '+            "Undefined jinja template variable: \'ref\'"\n'
                '+        ]\n',
  'anchor_hint': 'def set_value',
  'problem_statement': 'Typed scalar corruption in `FluffConfig.set_value` (#9244): passing native Python '
                       '`bool`, `float`, or `None` values to `config.set_value(path, val)` routes them '
                       'unconditionally through `coerce_value(val)` instead of storing built-in `bool`, '
                       '`float`, and `None` scalars directly while keeping string/int coercions.',
  'python_executable': None},
 {'task_id': 'sqlfluff__sqlfluff-9084',
  'repo_name': 'sqlfluff',
  'fix_commit': '581780d5e338556b7282df5f8c7ea60a3fcad06b',
  'base_commit': '25e6340be2d9390ed8abe1e8f6058ae00ec1081d',
  'target_relpath': 'src/sqlfluff/core/errors.py',
  'extra_relpaths': ('src/sqlfluff/core/linter/linter.py', 'src/sqlfluff/core/rules/base.py'),
  'pytest_args': ['test/cli/commands_test.py',
                  'test/core/errors_test.py',
                  '-k',
                  'test__cli__command_lint_templated_rule_exception or test___main___help or '
                  'test__lint_error_pickle or test_rule_exception_in_templated_area'],
  'test_patch': 'diff --git a/test/cli/commands_test.py b/test/cli/commands_test.py\n'
                'index 989f7ce..62451a6 100644\n'
                '--- a/test/cli/commands_test.py\n'
                '+++ b/test/cli/commands_test.py\n'
                '@@ -3059,6 +3059,49 @@ def test__cli__command_lint_serialize_gitlab_parse_error():\n'
                '     ]\n'
                ' \n'
                ' \n'
                '+def test__cli__command_lint_templated_rule_exception(tmp_path, monkeypatch):\n'
                '+    """A rule crash remains in JSON, fails lint, and does not stop other files."""\n'
                '+    from sqlfluff.rules.capitalisation.CP01 import Rule_CP01\n'
                '+\n'
                '+    original_eval = Rule_CP01._eval\n'
                '+\n'
                '+    def fail_on_template(self, context):\n'
                '+        if not context.segment.pos_marker.is_literal():\n'
                '+            raise RuntimeError("rule failed")\n'
                '+        return original_eval(self, context)\n'
                '+\n'
                '+    monkeypatch.setattr(Rule_CP01, "_eval", fail_on_template)\n'
                '+    monkeypatch.setattr(Rule_CP01, "_eval_rust", lambda self, context: None)\n'
                '+    (tmp_path / "a.sql").write_text("{{ \'select\' }} 1\\n", encoding="utf8")\n'
                '+    (tmp_path / "b.sql").write_text("select 2\\n", encoding="utf8")\n'
                '+    result = invoke_assert_code(\n'
                '+        args=[\n'
                '+            lint,\n'
                '+            (\n'
                '+                str(tmp_path),\n'
                '+                "--ignore-local-config",\n'
                '+                "--dialect",\n'
                '+                "ansi",\n'
                '+                "--rules",\n'
                '+                "CP01",\n'
                '+                "--format",\n'
                '+                "json",\n'
                '+                "--processes",\n'
                '+                "1",\n'
                '+                "--disable-progress-bar",\n'
                '+            ),\n'
                '+        ],\n'
                '+        ret_code=1,\n'
                '+    )\n'
                '+    records = json.loads(result.stdout)\n'
                '+    assert len(records) == 2\n'
                '+    assert records[0]["violations"][0]["description"].startswith(\n'
                '+        "Unexpected exception: rule failed;"\n'
                '+    )\n'
                '+    assert records[0]["violations"][0]["code"] == "CP01"\n'
                '+    assert records[1]["violations"] == []\n'
                '+\n'
                '+\n'
                ' def test___main___help():\n'
                '     """Test that the CLI can be access via __main__."""\n'
                '     # nonzero exit is good enough\n'
                'diff --git a/test/core/errors_test.py b/test/core/errors_test.py\n'
                'index 815ba7a..e287039 100644\n'
                '--- a/test/core/errors_test.py\n'
                '+++ b/test/core/errors_test.py\n'
                '@@ -6,7 +6,13 @@ import pickle\n'
                ' import pytest\n'
                ' \n'
                ' from sqlfluff.core import Linter\n'
                '-from sqlfluff.core.errors import SQLBaseError, SQLLexError, SQLLintError, SQLParseError\n'
                '+from sqlfluff.core.errors import (\n'
                '+    SQLBaseError,\n'
                '+    SQLLexError,\n'
                '+    SQLLintError,\n'
                '+    SQLParseError,\n'
                '+    _SQLRuleError,\n'
                '+)\n'
                ' from sqlfluff.core.parser import PositionMarker, RawSegment, WhitespaceSegment\n'
                ' from sqlfluff.core.rules import BaseRule, LintFix\n'
                ' from sqlfluff.core.templaters import TemplatedFile\n'
                '@@ -139,11 +145,12 @@ def test__parse_error_pickle(ignore):\n'
                '     "ignore",\n'
                '     [True, False],\n'
                ' )\n'
                '-def test__lint_error_pickle(ignore):\n'
                '+@pytest.mark.parametrize("error_class", [SQLLintError, _SQLRuleError])\n'
                '+def test__lint_error_pickle(ignore, error_class):\n'
                '     """Test lint error pickling."""\n'
                '     template = TemplatedFile.from_string("foobar")\n'
                '     segment = RawSegment("foobar", PositionMarker(slice(0, 6), slice(0, 6), template))\n'
                '-    err = SQLLintError("Foo", segment=segment, rule=Rule_T078)\n'
                '+    err = error_class("Foo", segment=segment, rule=Rule_T078)\n'
                '     # Set ignore to true if configured.\n'
                '     # NOTE: This not copying was one of the reasons for this test.\n'
                '     err.ignore = ignore\n'
                'diff --git a/test/core/rules/rules_test.py b/test/core/rules/rules_test.py\n'
                'index abf6d1c..8e6f676 100644\n'
                '--- a/test/core/rules/rules_test.py\n'
                '+++ b/test/core/rules/rules_test.py\n'
                '@@ -426,6 +426,100 @@ def test_rule_exception_is_caught_to_validation():\n'
                '     assert linter.lint_string("select 1").check_tuples() == [("T000", 1, 1)]\n'
                ' \n'
                ' \n'
                '+@pytest.mark.parametrize("ignore_templated_areas", [True, False])\n'
                '+@pytest.mark.parametrize("sql", ["SELECT 2, {{ 1 }}\\n", "SELECT {{ 1 }}, 2\\n"])\n'
                '+@pytest.mark.parametrize("crash", [True, False])\n'
                '+def test_rule_exception_in_templated_area(ignore_templated_areas, sql, crash):\n'
                '+    """Template filtering suppresses ordinary findings, but not rule failures."""\n'
                '+\n'
                '+    class Rule_T000(BaseRule):\n'
                '+        """Report numbers, optionally failing on a templated one."""\n'
                '+\n'
                '+        groups = ("all",)\n'
                '+        crawl_behaviour = SegmentSeekerCrawler({"numeric_literal"})\n'
                '+\n'
                '+        def _eval(self, context):\n'
                '+            if crash and not context.segment.pos_marker.is_literal():\n'
                '+                raise RuntimeError("rule failed")\n'
                '+            return LintResult(anchor=context.segment, description="Found a number.")\n'
                '+\n'
                '+    linter = Linter(\n'
                '+        config=FluffConfig(\n'
                '+            overrides={\n'
                '+                "dialect": "ansi",\n'
                '+                "rules": "T000",\n'
                '+                "ignore_templated_areas": ignore_templated_areas,\n'
                '+            }\n'
                '+        ),\n'
                '+        user_rules=[Rule_T000],\n'
                '+    )\n'
                '+    violations = linter.lint_string(sql).get_violations()\n'
                '+    descriptions = [v.desc().splitlines()[0] for v in violations]\n'
                '+    expected = []\n'
                '+    if not crash or sql.startswith("SELECT 2"):\n'
                '+        expected.append("Found a number.")\n'
                '+    if crash:\n'
                '+        expected.append("Unexpected exception: rule failed;")\n'
                '+    elif not ignore_templated_areas:\n'
                '+        expected.append("Found a number.")\n'
                '+    assert descriptions == expected\n'
                '+    assert all(v.rule_code() == "T000" and not v.fixable for v in violations)\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize("ignore", [False, True])\n'
                '+def test_rule_exception_in_templated_area_noqa(ignore):\n'
                '+    """Explicit noqa still controls a rule failure in a templated area."""\n'
                '+\n'
                '+    class Rule_T000(BaseRule):\n'
                '+        """Fail on a numeric literal."""\n'
                '+\n'
                '+        groups = ("all",)\n'
                '+        crawl_behaviour = SegmentSeekerCrawler({"numeric_literal"})\n'
                '+\n'
                '+        def _eval(self, context):\n'
                '+            raise RuntimeError("rule failed")\n'
                '+\n'
                '+    linter = Linter(dialect="ansi", rules=["T000"], user_rules=[Rule_T000])\n'
                '+    sql = "SELECT {{ 1 }}" + (" -- noqa: T000" if ignore else "") + "\\n"\n'
                '+    linted = linter.lint_string(sql)\n'
                '+    assert len(linted.get_violations()) == (0 if ignore else 1)\n'
                '+    assert len(linted.get_violations(filter_ignore=False)) == 1\n'
                '+\n'
                '+\n'
                '+def test_rust_rule_exception_in_templated_area(monkeypatch):\n'
                '+    """Rust dispatch failures survive the same template filter as Python failures."""\n'
                '+\n'
                '+    class Rule_T000(BaseRule):\n'
                '+        """Fail while dispatching a rule to Rust."""\n'
                '+\n'
                '+        groups = ("all",)\n'
                '+        crawl_behaviour = RootOnlyCrawler()\n'
                '+\n'
                '+        def _eval_rust(self, context):\n'
                '+            raise RuntimeError("rust rule failed")\n'
                '+\n'
                '+    linter = Linter(dialect="ansi", rules=["T000"], user_rules=[Rule_T000])\n'
                '+    parsed = linter.parse_string("SELECT {{ 1 }}\\n")\n'
                '+    assert parsed.tree\n'
                '+    monkeypatch.setattr(parsed.tree, "_rs_tree", object(), raising=False)\n'
                '+    monkeypatch.setattr(\n'
                '+        BaseRule, "_rust_rules_enabled", staticmethod(lambda config: True)\n'
                '+    )\n'
                '+    rule = linter.get_rulepack().rules[0]\n'
                '+    errors, _, _, _ = rule.crawl(\n'
                '+        parsed.tree,\n'
                '+        dialect=linter.dialect,\n'
                '+        fix=False,\n'
                '+        templated_file=parsed.parsed_variants[0].templated_file,\n'
                '+        ignore_mask=None,\n'
                '+        fname=None,\n'
                '+        config=linter.config,\n'
                '+    )\n'
                '+    assert len(errors) == 1\n'
                '+    assert errors[0].desc().startswith("Unexpected exception: rust rule failed;")\n'
                '+    assert Linter.remove_templated_errors(errors) == errors\n'
                '+\n'
                '+\n'
                ' def test_rule_must_belong_to_all_group():\n'
                '     """Assert correct \'groups\' config for rule."""\n'
                '     std_rule_set = get_ruleset()\n',
  'anchor_hint': 'remove_templated_errors',
  'problem_statement': 'Cross-module rule crash suppression bug in templated SQL areas (#9084): when a rule '
                       'raises an unexpected exception inside a templated span and '
                       '`ignore_templated_areas=True`, `BaseRule` wraps it as an ordinary `SQLLintError` '
                       'which `Linter.remove_templated_errors` then discards instead of retaining rule '
                       'failures across `src/sqlfluff/core/errors.py`, `src/sqlfluff/core/linter/linter.py`, '
                       'and `src/sqlfluff/core/rules/base.py`.',
  'python_executable': None},
 {'task_id': 'sqlfluff__sqlfluff-9259',
  'repo_name': 'sqlfluff',
  'fix_commit': '29ed891c0bb5c7095f2efc81b6fd1627fab3e03c',
  'base_commit': '0794e48e8cdace41dc5307b3fe33d4746bf37aa6',
  'target_relpath': 'src/sqlfluff/utils/reflow/respace.py',
  'extra_relpaths': (),
  'pytest_args': ['test/utils/reflow/respace_test.py',
                  '-k',
                  'test_reflow__inline_without_space_requires_a_block or '
                  'test_reflow__find_alignment_siblings_matches_path_to'],
  'test_patch': 'diff --git a/test/utils/reflow/respace_test.py b/test/utils/reflow/respace_test.py\n'
                'index a3fb7d5..c263be9 100644\n'
                '--- a/test/utils/reflow/respace_test.py\n'
                '+++ b/test/utils/reflow/respace_test.py\n'
                '@@ -13,6 +13,7 @@ from sqlfluff.utils.reflow.elements import ReflowPoint\n'
                ' from sqlfluff.utils.reflow.helpers import fixes_from_results\n'
                ' from sqlfluff.utils.reflow.respace import (\n'
                '     _find_alignment_siblings,\n'
                '+    handle_respace__inline_without_space,\n'
                '     process_spacing,\n'
                ' )\n'
                ' from sqlfluff.utils.reflow.sequence import ReflowSequence\n'
                '@@ -306,3 +307,20 @@ def test_reflow__find_alignment_siblings_matches_path_to(\n'
                '         ]\n'
                '         actual = _find_alignment_siblings(parent, segment_type, align_scope)\n'
                '         assert [id(s) for s in actual] == [id(s) for s in expected]\n'
                '+\n'
                '+\n'
                '+def test_reflow__inline_without_space_requires_a_block():\n'
                '+    """Without either neighbouring block there is nothing to anchor a fix on.\n'
                '+\n'
                '+    That case must raise `NotImplementedError` rather than fall through to an\n'
                '+    `UnboundLocalError` on the result that was never created.\n'
                '+    """\n'
                '+    with pytest.raises(NotImplementedError, match="missing _after_ and _before_"):\n'
                '+        handle_respace__inline_without_space(\n'
                '+            pre_constraint="single",\n'
                '+            post_constraint="single",\n'
                '+            prev_block=None,\n'
                '+            next_block=None,\n'
                '+            segment_buffer=[],\n'
                '+            existing_results=[],\n'
                '+        )\n',
  'anchor_hint': 'def handle_respace__inline_without_space',
  'problem_statement': 'Missing `raise` statement in '
                       '`sqlfluff.utils.reflow.respace.handle_respace__inline_without_space` (#9259): when '
                       'both `prev_block` and `next_block` are `None`, the `else` branch instantiates '
                       '`NotImplementedError(...)` without raising it, falling through to an '
                       '`UnboundLocalError` on `new_result`.',
  'python_executable': None},
 {'task_id': 'sqlfluff__sqlfluff-8871',
  'repo_name': 'sqlfluff',
  'fix_commit': 'b3669f122e8f05630ed6ac56b72fc9cd39f8e917',
  'base_commit': 'c0a2818794f191a69f2d045ecce3f2b4510db2b9',
  'target_relpath': 'src/sqlfluff/core/templaters/placeholder.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/templaters/placeholder_test.py',
                  '-k',
                  'test__templater_setup or test__templater_styles or test__templater_clear_inherited_style '
                  'or test__templater_custom_regex'],
  'test_patch': 'diff --git a/test/core/templaters/placeholder_test.py '
                'b/test/core/templaters/placeholder_test.py\n'
                'index 2aeab52..728718d 100644\n'
                '--- a/test/core/templaters/placeholder_test.py\n'
                '+++ b/test/core/templaters/placeholder_test.py\n'
                '@@ -462,9 +462,18 @@ def test__templater_custom_regex():\n'
                '     assert str(outstr) == "SELECT bla FROM blob WHERE id = john"\n'
                ' \n'
                ' \n'
                '-def test__templater_setup():\n'
                '+@pytest.mark.parametrize(\n'
                '+    "context",\n'
                '+    [\n'
                '+        {},\n'
                '+        {"param_style": None},\n'
                '+        {"param_regex": None},\n'
                '+        {"param_style": None, "param_regex": None},\n'
                '+    ],\n'
                '+)\n'
                '+def test__templater_setup(context):\n'
                '     """Test the exception raised when config is incomplete or ambiguous."""\n'
                '-    t = PlaceholderTemplater(override_context=dict(name="\'john\'"))\n'
                '+    t = PlaceholderTemplater(override_context={"name": "\'john\'", **context})\n'
                '     with pytest.raises(\n'
                '         ValueError,\n'
                '         match=(\n'
                '@@ -483,8 +492,49 @@ def test__templater_setup():\n'
                '         t.process(in_str="SELECT 2+2", fname="test")\n'
                ' \n'
                ' \n'
                '-def test__templater_styles():\n'
                '+@pytest.mark.parametrize("param_style", ["pperccent", ""])\n'
                '+def test__templater_styles(param_style):\n'
                '     """Test the exception raised when parameter style is unknown."""\n'
                '-    t = PlaceholderTemplater(override_context=dict(param_style="pperccent"))\n'
                '+    t = PlaceholderTemplater(override_context=dict(param_style=param_style))\n'
                '     with pytest.raises(ValueError, match=r"Unknown param_style"):\n'
                '         t.process(in_str="SELECT 2+2", fname="test")\n'
                '+\n'
                '+\n'
                '+@pytest.mark.parametrize(\n'
                '+    "parent_settings,child_settings,sql",\n'
                '+    [\n'
                '+        (\n'
                '+            "param_style = colon_optional_quotes",\n'
                '+            "param_style = None\\nparam_regex = __(?P<param_name>[\\\\w_]+)__",\n'
                '+            "SELECT __my_name__",\n'
                '+        ),\n'
                '+        (\n'
                '+            "param_regex = __(?P<param_name>[\\\\w_]+)__",\n'
                '+            "param_regex = None\\nparam_style = colon_optional_quotes",\n'
                '+            "SELECT :my_name",\n'
                '+        ),\n'
                '+    ],\n'
                '+)\n'
                '+def test__templater_clear_inherited_style(\n'
                '+    tmp_path, monkeypatch, parent_settings, child_settings, sql\n'
                '+):\n'
                '+    """A nested config can clear a placeholder style or regex with None (#6691)."""\n'
                '+    monkeypatch.chdir(tmp_path)\n'
                '+    (tmp_path / ".sqlfluff").write_text(\n'
                '+        "[sqlfluff]\\ndialect = ansi\\ntemplater = placeholder\\n"\n'
                '+        "[sqlfluff:templater:placeholder]\\nmy_name = \'john\'\\n"\n'
                '+        f"{parent_settings}\\n",\n'
                '+        encoding="utf-8",\n'
                '+    )\n'
                '+    nested_path = tmp_path / "nested"\n'
                '+    nested_path.mkdir()\n'
                '+    (nested_path / ".sqlfluff").write_text(\n'
                '+        f"[sqlfluff:templater:placeholder]\\n{child_settings}\\n",\n'
                '+        encoding="utf-8",\n'
                '+    )\n'
                '+    config = FluffConfig.from_path(str(nested_path))\n'
                '+    outstr, violations = PlaceholderTemplater().process(\n'
                '+        in_str=sql, fname=str(nested_path / "query.sql"), config=config\n'
                '+    )\n'
                '+    assert str(outstr) == "SELECT \'john\'"\n'
                '+    assert not violations\n',
  'anchor_hint': 'class PlaceholderTemplater',
  'problem_statement': 'Nested config inheritance bug in `PlaceholderTemplater.get_context` (#8871): setting '
                       '`param_style = None` or `param_regex = None` in a child `.sqlfluff` config fails to '
                       "clear the parent setting because `get_context` checks key presence (`'param_regex' "
                       'in live_context`) instead of checking `is not None`.',
  'python_executable': None},
 {'task_id': 'astropy__astropy-20538',
  'repo_name': 'astropy',
  'fix_commit': '2767e754facdd0517866cf539d5a436c23ed537b',
  'base_commit': '3a96dc9bab418d037eec18b3864c0cdd3ba90b45',
  'target_relpath': 'astropy/logger.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/tests/test_logger.py',
                  '-k',
                  'test_set_defaults_with_overridden_warnings_hook or test_warnings_logging or '
                  'test_set_defaults_with_overridden_exception_hook or test_warnings_logging_overridden'],
  'test_patch': 'diff --git a/astropy/tests/test_logger.py b/astropy/tests/test_logger.py\n'
                'index de3b80a76..ae44a5d4e 100644\n'
                '--- a/astropy/tests/test_logger.py\n'
                '+++ b/astropy/tests/test_logger.py\n'
                '@@ -65,6 +65,22 @@ def test_warnings_logging_overridden():\n'
                '         log.disable_warnings_logging()\n'
                ' \n'
                ' \n'
                '+def test_set_defaults_with_overridden_warnings_hook():\n'
                '+    log.enable_warnings_logging()\n'
                '+\n'
                '+    def third_party_hook(*args, **kwargs):\n'
                '+        pass\n'
                '+\n'
                '+    warnings.showwarning = third_party_hook\n'
                '+\n'
                '+    with conf.set_temp("log_warnings", False):\n'
                '+        log._set_defaults()\n'
                '+\n'
                '+    assert warnings.showwarning is third_party_hook\n'
                '+    assert log._showwarning_orig is None\n'
                '+    assert not log.warnings_logging_enabled()\n'
                '+\n'
                '+\n'
                ' def test_warnings_logging():\n'
                '     # Without warnings logging\n'
                '     with pytest.warns(AstropyUserWarning, match="This is a warning") as warn_list:\n'
                '@@ -194,7 +210,28 @@ def test_exception_logging_overridden():\n'
                '         log.disable_exception_logging()\n'
                ' \n'
                ' \n'
                '-@pytest.mark.xfail("_WITHIN_IPYTHON")\n'
                '+@pytest.mark.xfail(\n'
                '+    "_WITHIN_IPYTHON", reason="Cannot override exception handler in IPython"\n'
                '+)\n'
                '+def test_set_defaults_with_overridden_exception_hook():\n'
                '+    log.enable_exception_logging()\n'
                '+\n'
                '+    def third_party_hook(etype, evalue, tb):\n'
                '+        pass\n'
                '+\n'
                '+    sys.excepthook = third_party_hook\n'
                '+\n'
                '+    with conf.set_temp("log_exceptions", False):\n'
                '+        log._set_defaults()\n'
                '+\n'
                '+    assert sys.excepthook is third_party_hook\n'
                '+    assert log._excepthook_orig is None\n'
                '+    assert not log.exception_logging_enabled()\n'
                '+\n'
                '+\n'
                '+@pytest.mark.xfail(\n'
                '+    "_WITHIN_IPYTHON", reason="Cannot override exception handler in IPython"\n'
                '+)\n'
                ' def test_exception_logging():\n'
                '     # Without exception logging\n'
                '     with pytest.raises(Exception, match="This is an Exception"):\n'
                '@@ -232,7 +269,9 @@ def test_exception_logging():\n'
                '     assert len(log_list) == 0\n'
                ' \n'
                ' \n'
                '-@pytest.mark.xfail("_WITHIN_IPYTHON")\n'
                '+@pytest.mark.xfail(\n'
                '+    "_WITHIN_IPYTHON", reason="Cannot override exception handler in IPython"\n'
                '+)\n'
                ' def test_exception_logging_origin():\n'
                '     # The point here is to get an exception raised from another location\n'
                "     # and make sure the error's origin is reported correctly\n",
  'anchor_hint': 'def _set_defaults',
  'problem_statement': '`AstropyLogger._set_defaults` raises unhandled `LoggingError` when resetting hooks '
                       '(#20538): if a third-party library (such as `pytest-cov`) overrides '
                       '`warnings.showwarning` or `sys.excepthook` after Astropy enabled logging, '
                       '`disable_warnings_logging()` / `disable_exception_logging()` raises `LoggingError` '
                       'instead of leaving the third-party hook in place and clearing `_showwarning_orig` / '
                       '`_excepthook_orig`.',
  'python_executable': None},
 {'task_id': 'astropy__astropy-19351',
  'repo_name': 'astropy',
  'fix_commit': '0a6949a66396a53951e18481de519561686a2512',
  'base_commit': '8934f26638c6b9365ab659100ac75cfbaa901ae0',
  'target_relpath': 'astropy/utils/shapes.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_shapes.py',
                  '-k',
                  'test_take_out_raises or test_unbroadcast or test_check_broadcast_deprecation'],
  'test_patch': 'diff --git a/astropy/utils/tests/test_shapes.py b/astropy/utils/tests/test_shapes.py\n'
                'index b4f1b0456..8f14eabdb 100644\n'
                '--- a/astropy/utils/tests/test_shapes.py\n'
                '+++ b/astropy/utils/tests/test_shapes.py\n'
                '@@ -7,7 +7,28 @@ from hypothesis.extra.numpy import basic_indices\n'
                ' from numpy.testing import assert_equal\n'
                ' \n'
                ' from astropy.utils.exceptions import AstropyDeprecationWarning\n'
                '-from astropy.utils.shapes import check_broadcast, simplify_basic_index, unbroadcast\n'
                '+from astropy.utils.shapes import (\n'
                '+    ShapedLikeNDArray,\n'
                '+    check_broadcast,\n'
                '+    simplify_basic_index,\n'
                '+    unbroadcast,\n'
                '+)\n'
                '+\n'
                '+\n'
                '+class _ShapedDummy(ShapedLikeNDArray):\n'
                '+    def __init__(self, values):\n'
                '+        self._values = np.asarray(values)\n'
                '+\n'
                '+    @property\n'
                '+    def shape(self):\n'
                '+        return self._values.shape\n'
                '+\n'
                '+    def _apply(self, method, *args, **kwargs):\n'
                '+        if callable(method):\n'
                '+            values = method(self._values, *args, **kwargs)\n'
                '+        else:\n'
                '+            values = getattr(self._values, method)(*args, **kwargs)\n'
                '+        return self.__class__(values)\n'
                ' \n'
                ' \n'
                ' def test_check_broadcast_deprecation():\n'
                '@@ -39,6 +60,12 @@ def test_unbroadcast():\n'
                '     assert z.shape == (3, 5)\n'
                ' \n'
                ' \n'
                '+def test_take_out_raises():\n'
                '+    shaped = _ShapedDummy([1, 2, 3, 4])\n'
                '+    with pytest.raises(NotImplementedError, match="cannot pass \'out\' argument"):\n'
                '+        shaped.take((0, 1), out=np.empty(2, dtype=int))\n'
                '+\n'
                '+\n'
                ' TEST_SHAPE = (13, 16, 4, 90)\n'
                ' \n'
                ' \n',
  'anchor_hint': 'def take',
  'problem_statement': '`NDArrayShapeMethods.take` in `astropy/utils/shapes.py` returns a '
                       '`NotImplementedError` instance instead of raising it when `out is not None` '
                       '(#19351).',
  'python_executable': None},
 {'task_id': 'astropy__astropy-20224',
  'repo_name': 'astropy',
  'fix_commit': 'c51546779a3afed0dcbd5ac14b5d7b8fc615d285',
  'base_commit': 'ec6d5966189722a2f30e8a182812059280f0cc52',
  'target_relpath': 'astropy/units/core.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/units/tests/test_units.py',
                  '-k',
                  'test_hash_correctly_different or test_hash_represents_unit or '
                  'test_array_api_strict_arrays'],
  'test_patch': 'diff --git a/astropy/units/tests/test_units.py b/astropy/units/tests/test_units.py\n'
                'index 08c9e11aa..8b3dd1e04 100644\n'
                '--- a/astropy/units/tests/test_units.py\n'
                '+++ b/astropy/units/tests/test_units.py\n'
                '@@ -1195,6 +1195,20 @@ def test_hash_represents_unit(unit, power):\n'
                '     assert hash(tu2) == hash(unit)\n'
                ' \n'
                ' \n'
                '+def test_hash_correctly_different():\n'
                '+    # Bit of a test against "don\'t do that", but still.\n'
                '+    myfoot = u.Unit("foo", 34 * u.cm)\n'
                '+    yourfoot = u.Unit("foo", 25 * u.m)\n'
                '+    assert str(myfoot) == str(yourfoot)  # cannot be helped\n'
                '+    assert myfoot != yourfoot\n'
                '+    assert hash(myfoot) != hash(yourfoot)\n'
                '+    myspeed = myfoot / u.s\n'
                '+    yourspeed = yourfoot / u.s\n'
                '+    assert str(myspeed) == str(yourspeed)  # cannot be helped\n'
                '+    assert myspeed != yourspeed\n'
                '+    assert hash(myspeed) != hash(yourspeed)\n'
                '+\n'
                '+\n'
                ' @pytest.mark.skipif(not HAS_ARRAY_API_STRICT, reason="tests array_api_strict")\n'
                ' def test_array_api_strict_arrays():\n'
                '     # Ensure strict array api arrays can be passed in/out of Unit.to()\n',
  'anchor_hint': 'def _hash',
  'problem_statement': 'Unit hash collision bug in `astropy/units/core.py` (#20224): `UnitBase._hash` hashes '
                       '`[x.name for x in self.bases]` and `map(str, self.powers)`, causing distinct custom '
                       "units with the same name but different definitions (e.g. `u.Unit('foo', 34 * u.cm)` "
                       "vs `u.Unit('foo', 25 * u.m)`) to produce identical hashes.",
  'python_executable': None},
 {'task_id': 'astropy__astropy-20174',
  'repo_name': 'astropy',
  'fix_commit': '0e8a8f6ed380585e022513b94fd288533adc5812',
  'base_commit': '3d49f43987e896d6d56fb84a0f473392956a449b',
  'target_relpath': 'astropy/units/cds.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/units/tests/test_format.py',
                  '-k',
                  'test_cds_solRad_str or test_cds_solLum_str or test_cds_solMass_str'],
  'test_patch': 'diff --git a/astropy/units/tests/test_format.py b/astropy/units/tests/test_format.py\n'
                'index eaa84725c..007d5b97d 100644\n'
                '--- a/astropy/units/tests/test_format.py\n'
                '+++ b/astropy/units/tests/test_format.py\n'
                '@@ -193,9 +193,26 @@ def test_cds_solMass_str():\n'
                '     # CDS allows writing solar mass as Msun or solMass,\n'
                '     # but cds.solMass and u.solMass should be consistent.\n'
                '     assert u.solMass.to_string("cds") == "solMass"\n'
                '+    assert u.Msun.to_string("cds") == "solMass"\n'
                '     assert u.cds.solMass.to_string("cds") == "solMass"\n'
                ' \n'
                ' \n'
                '+def test_cds_solRad_str():\n'
                '+    # CDS allows writing solar radius as Rsun or solRad,\n'
                '+    # but cds.solRad and u.solRad should be consistent.\n'
                '+    assert u.solRad.to_string("cds") == "solRad"\n'
                '+    assert u.Rsun.to_string("cds") == "solRad"\n'
                '+    assert u.cds.solRad.to_string("cds") == "solRad"\n'
                '+\n'
                '+\n'
                '+def test_cds_solLum_str():\n'
                '+    # CDS allows writing solar luminosity as Lsun or solLum,\n'
                '+    # but cds.solLum and u.solLum should be consistent.\n'
                '+    assert u.solLum.to_string("cds") == "solLum"\n'
                '+    assert u.Lsun.to_string("cds") == "solLum"\n'
                '+    assert u.cds.solLum.to_string("cds") == "solLum"\n'
                '+\n'
                '+\n'
                ' # These examples are taken from the EXAMPLES section of\n'
                ' # https://heasarc.gsfc.nasa.gov/docs/heasarc/ofwg/docs/general/ogip_93_001/\n'
                ' @pytest.mark.parametrize(\n',
  'anchor_hint': 'def _initialize_module',
  'problem_statement': 'CDS unit string formatting inconsistency in `astropy/units/cds.py` (#20174): '
                       "`u.solRad.to_string('cds')` and `u.solLum.to_string('cds')` format as `'Rsun'` and "
                       "`'Lsun'` instead of `'solRad'` and `'solLum'` because the primary/alias name order "
                       'in `_initialize_module` lists `Rsun`/`Lsun` first.',
  'python_executable': None},
 {'task_id': 'astropy__astropy-19106',
  'repo_name': 'astropy',
  'fix_commit': '8aa6bd43b66929d866e8693098f032e5c5c31b00',
  'base_commit': '9a222712589c4d9a956cbb3c3daa090b1b9c0960',
  'target_relpath': 'astropy/units/quantity_helper/function_helpers.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/units/tests/test_quantity_non_ufuncs.py',
                  'astropy/units/tests/test_structured.py',
                  '-k',
                  'test_structured_to_unstructured_success or test_unstructured_to_structured'],
  'test_patch': 'diff --git a/astropy/units/tests/test_quantity_non_ufuncs.py '
                'b/astropy/units/tests/test_quantity_non_ufuncs.py\n'
                'index e9402af91..624643b84 100644\n'
                '--- a/astropy/units/tests/test_quantity_non_ufuncs.py\n'
                '+++ b/astropy/units/tests/test_quantity_non_ufuncs.py\n'
                '@@ -2656,6 +2656,25 @@ class TestRecFunctions:\n'
                '         ):\n'
                '             rfn.merge_arrays((self.q_pv, np.array(["a", "b", "c"])), flatten=flatten)\n'
                ' \n'
                '+    def test_structured_to_unstructured_success(self):\n'
                '+        """\n'
                '+        Test that structured_to_unstructured correctly extracts\n'
                '+        the target unit for structured quantities where all fields\n'
                '+        share the same compatible unit initialized as a standard unit.\n'
                '+        """\n'
                '+        # Using a standard unit (not StructuredUnit) triggers the bug\n'
                '+        # where `unit` (a standard unit) has no `values()` method.\n'
                '+        dtype = np.dtype([("a", "f8"), ("b", "f8")])\n'
                '+        data = np.array([(100.0, 2.0), (300.0, 4.0)], dtype=dtype)\n'
                '+        unit = u.m\n'
                '+        q = u.Quantity(data, unit=unit)\n'
                '+\n'
                '+        result = rfn.structured_to_unstructured(q)\n'
                '+\n'
                '+        assert isinstance(result, u.Quantity)\n'
                '+        assert result.unit == u.m\n'
                '+        assert_array_equal(result.value, np.array([[100.0, 2.0], [300.0, 4.0]]))\n'
                '+\n'
                ' \n'
                ' all_wrapped_functions = get_wrapped_functions(\n'
                '     np, np.fft, np.linalg, np.lib.recfunctions\n'
                'diff --git a/astropy/units/tests/test_structured.py '
                'b/astropy/units/tests/test_structured.py\n'
                'index 3967e39cd..8ed24cbf2 100644\n'
                '--- a/astropy/units/tests/test_structured.py\n'
                '+++ b/astropy/units/tests/test_structured.py\n'
                '@@ -659,7 +659,7 @@ class TestStructuredQuantityFunctions(StructuredTestBaseWithUnits):\n'
                '         # ``test_quantity_non_ufuncs.TestRecFunctions.test_structured_to_unstructured``\n'
                ' \n'
                '     def test_unstructured_to_structured(self):\n'
                "-        # can't structure something that's already structured\n"
                "+        # can't structure something with incompatible shape\n"
                '         dtype = np.dtype([("f1", float), ("f2", float)])\n'
                '         with pytest.raises(ValueError, match="The length of the last dimension"):\n'
                '             rfn.unstructured_to_structured(self.q_pv, dtype=self.q_pv.dtype)\n',
  'anchor_hint': 'def structured_to_unstructured',
  'problem_statement': 'Unit extraction crash in '
                       '`astropy.units.quantity_helper.function_helpers.structured_to_unstructured` '
                       '(#19106): calling `np.lib.recfunctions.structured_to_unstructured(q)` on a '
                       'structured `Quantity` whose `q.unit` is a standard `Unit` (rather than '
                       '`StructuredUnit`) raises `AttributeError` on `arr.unit.values()` and '
                       '`arr.unit._recursively_apply(...)`.',
  'python_executable': None}]

CROSS_REPO_NATIVE_GOLD_PATCHES: dict[str, str] = {'requests__requests-7427': 'diff --git a/src/requests/utils.py b/src/requests/utils.py\n'
                            'index 838bf7b..120336d 100644\n'
                            '--- a/src/requests/utils.py\n'
                            '+++ b/src/requests/utils.py\n'
                            '@@ -851,9 +851,11 @@ def should_bypass_proxies(url: str, no_proxy: str | None) '
                            '-> bool:\n'
                            '                 host_with_port += f":{parsed.port}"\n'
                            ' \n'
                            '             for host in no_proxy_hosts:\n'
                            '+                host = host.lstrip(".")\n'
                            '+                if hostname == host or host_with_port == host:\n'
                            '+                    return True\n'
                            '+                host = "." + host\n'
                            '                 if hostname.endswith(host) or host_with_port.endswith(host):\n'
                            "-                    # The URL does match something in no_proxy, so we don't "
                            'want\n'
                            '-                    # to apply the proxies on this URL.\n'
                            '                     return True\n'
                            ' \n'
                            '     with set_environ("no_proxy", no_proxy_arg):\n',
 'requests__requests-7315': 'diff --git a/src/requests/adapters.py b/src/requests/adapters.py\n'
                            'index c5726ae..40fe8a6 100644\n'
                            '--- a/src/requests/adapters.py\n'
                            '+++ b/src/requests/adapters.py\n'
                            '@@ -590,8 +590,6 @@ class HTTPAdapter(BaseAdapter):\n'
                            '             using_socks_proxy = proxy_scheme.startswith("socks")\n'
                            ' \n'
                            '         url = request.path_url\n'
                            '-        if url.startswith("//"):  # Don\'t confuse urllib3\n'
                            '-            url = f"/{url.lstrip(\'/\')}"\n'
                            ' \n'
                            '         if is_proxied_http_request and not using_socks_proxy:\n'
                            '             url = urldefragauth(request.url)\n',
 'requests__requests-6592': 'diff --git a/src/requests/status_codes.py b/src/requests/status_codes.py\n'
                            'index 4bd072b..2358812 100644\n'
                            '--- a/src/requests/status_codes.py\n'
                            '+++ b/src/requests/status_codes.py\n'
                            '@@ -79,7 +79,7 @@ _codes = {\n'
                            '     422: ("unprocessable_entity", "unprocessable"),\n'
                            '     423: ("locked",),\n'
                            '     424: ("failed_dependency", "dependency"),\n'
                            '-    425: ("unordered_collection", "unordered"),\n'
                            '+    425: ("unordered_collection", "unordered", "too_early"),\n'
                            '     426: ("upgrade_required", "upgrade"),\n'
                            '     428: ("precondition_required", "precondition"),\n'
                            '     429: ("too_many_requests", "too_many"),\n',
 'requests__requests-7309': 'diff --git a/src/requests/utils.py b/src/requests/utils.py\n'
                            'index 54959bb..4223837 100644\n'
                            '--- a/src/requests/utils.py\n'
                            '+++ b/src/requests/utils.py\n'
                            '@@ -502,26 +502,23 @@ def get_encodings_from_content(content):\n'
                            ' \n'
                            ' \n'
                            ' def _parse_content_type_header(header):\n'
                            '-    """Returns content type and parameters from given header\n'
                            '+    """Returns content type and parameters from given header.\n'
                            ' \n'
                            '     :param header: string\n'
                            '     :return: tuple containing content type and dictionary of\n'
                            '-         parameters\n'
                            '+         parameters.\n'
                            '     """\n'
                            ' \n'
                            '     tokens = header.split(";")\n'
                            '     content_type, params = tokens[0].strip(), tokens[1:]\n'
                            '     params_dict = {}\n'
                            '-    items_to_strip = "\\"\' "\n'
                            '+    strip_chars = "\\"\' "\n'
                            ' \n'
                            '     for param in params:\n'
                            '         param = param.strip()\n'
                            '-        if param:\n'
                            '-            key, value = param, True\n'
                            '-            index_of_equals = param.find("=")\n'
                            '-            if index_of_equals != -1:\n'
                            '-                key = param[:index_of_equals].strip(items_to_strip)\n'
                            '-                value = param[index_of_equals + 1 :].strip(items_to_strip)\n'
                            '+        if param and (idx := param.find("=")) != -1:\n'
                            '+            key = param[:idx].strip(strip_chars)\n'
                            '+            value = param[idx + 1 :].strip(strip_chars)\n'
                            '             params_dict[key.lower()] = value\n'
                            '     return content_type, params_dict\n'
                            ' \n',
 'requests__requests-6628': 'diff --git a/src/requests/exceptions.py b/src/requests/exceptions.py\n'
                            'index e1cedf8..83986b4 100644\n'
                            '--- a/src/requests/exceptions.py\n'
                            '+++ b/src/requests/exceptions.py\n'
                            '@@ -41,6 +41,16 @@ class JSONDecodeError(InvalidJSONError, '
                            'CompatJSONDecodeError):\n'
                            '         CompatJSONDecodeError.__init__(self, *args)\n'
                            '         InvalidJSONError.__init__(self, *self.args, **kwargs)\n'
                            ' \n'
                            '+    def __reduce__(self):\n'
                            '+        """\n'
                            '+        The __reduce__ method called when pickling the object must\n'
                            '+        be the one from the JSONDecodeError (be it json/simplejson)\n'
                            '+        as it expects all the arguments for instantiation, not just\n'
                            '+        one like the IOError, and the MRO would by default call the\n'
                            '+        __reduce__ method from the IOError due to the inheritance order.\n'
                            '+        """\n'
                            '+        return CompatJSONDecodeError.__reduce__(self)\n'
                            '+\n'
                            ' \n'
                            ' class HTTPError(RequestException):\n'
                            '     """An HTTP error occurred."""\n',
 'sqlfluff__sqlfluff-9231': 'diff --git a/src/sqlfluff/rules/layout/LT12.py '
                            'b/src/sqlfluff/rules/layout/LT12.py\n'
                            'index d00ba7c..95741b6 100644\n'
                            '--- a/src/sqlfluff/rules/layout/LT12.py\n'
                            '+++ b/src/sqlfluff/rules/layout/LT12.py\n'
                            '@@ -139,6 +139,11 @@ class Rule_LT12(BaseRule):\n'
                            '         if _trailing_segment.is_type("placeholder"):\n'
                            '             self.logger.debug("Trailing placeholder detected.")\n'
                            '             _template_segment = cast(TemplateSegment, _trailing_segment)\n'
                            '+            if context.templated_file and not '
                            'context.templated_file.source_str:\n'
                            "+                # The file has no source at all, so there's nothing to "
                            'terminate.\n'
                            '+                # Adding a newline here would give LT13 a leading newline to '
                            'remove\n'
                            '+                # and the file would never settle.\n'
                            '+                return None\n'
                            '             _trailing_whitespace = get_trailing_whitespace_from_string(\n'
                            '                 _template_segment.source_str\n'
                            '             )\n',
 'sqlfluff__sqlfluff-9244': 'diff --git a/src/sqlfluff/core/config/fluffconfig.py '
                            'b/src/sqlfluff/core/config/fluffconfig.py\n'
                            'index 0b40165..9bf61ac 100644\n'
                            '--- a/src/sqlfluff/core/config/fluffconfig.py\n'
                            '+++ b/src/sqlfluff/core/config/fluffconfig.py\n'
                            '@@ -664,7 +664,9 @@ class FluffConfig:\n'
                            '             config_path: An iterable of strings. Each should be\n'
                            '                 a one of the elements which is colon delimited in\n'
                            '                 a standard config file.\n'
                            '-            val: The value to set at the given path.\n'
                            '+            val: The value to set at the given path. Strings are coerced as '
                            'in\n'
                            '+                an INI file. Built-in ``bool`` and ``float`` values and '
                            '``None``\n'
                            '+                are stored directly.\n'
                            ' \n'
                            '         >>> cfg = FluffConfig(overrides={"dialect": "ansi"})\n'
                            '         >>> cfg.set_value(["dialect"], "postgres")\n'
                            '@@ -678,8 +680,12 @@ class FluffConfig:\n'
                            '         """\n'
                            '         # Make the path a list so we can index on it\n'
                            '         config_path = list(config_path)\n'
                            '-        # Coerce the value into something more useful.\n'
                            '-        config_val = coerce_value(val)\n'
                            '+        value_type = type(val)\n'
                            '+        config_val = (\n'
                            '+            val\n'
                            '+            if val is None or value_type is bool or value_type is float\n'
                            '+            else coerce_value(val)\n'
                            '+        )\n'
                            '         # Sort out core if not there\n'
                            '         if len(config_path) == 1:  # pragma: no cover TODO?\n'
                            '             config_path = ["core"] + config_path\n',
 'sqlfluff__sqlfluff-9084': 'diff --git a/src/sqlfluff/core/errors.py b/src/sqlfluff/core/errors.py\n'
                            'index bb3f027..5bb2c04 100644\n'
                            '--- a/src/sqlfluff/core/errors.py\n'
                            '+++ b/src/sqlfluff/core/errors.py\n'
                            '@@ -403,6 +403,10 @@ class SQLLintError(SQLBaseError):\n'
                            '         )\n'
                            ' \n'
                            ' \n'
                            '+class _SQLRuleError(SQLLintError):\n'
                            '+    """An internal rule failure, retained even when its anchor is '
                            'templated."""\n'
                            '+\n'
                            '+\n'
                            ' class SQLUnusedNoQaWarning(SQLBaseError):\n'
                            '     """A warning about an unused noqa directive."""\n'
                            ' \n'
                            'diff --git a/src/sqlfluff/core/linter/linter.py '
                            'b/src/sqlfluff/core/linter/linter.py\n'
                            'index 059f240..e086517 100644\n'
                            '--- a/src/sqlfluff/core/linter/linter.py\n'
                            '+++ b/src/sqlfluff/core/linter/linter.py\n'
                            '@@ -19,6 +19,7 @@ from sqlfluff.core.errors import (\n'
                            '     SQLLintError,\n'
                            '     SQLParseError,\n'
                            '     SQLTemplaterError,\n'
                            '+    _SQLRuleError,\n'
                            ' )\n'
                            ' from sqlfluff.core.formatter import FormatterInterface\n'
                            ' from sqlfluff.core.helpers.file import get_encoding\n'
                            '@@ -374,7 +375,7 @@ class Linter:\n'
                            '         # Filter out any linting errors in templated sections if relevant.\n'
                            '         result: list[SQLBaseError] = []\n'
                            '         for e in linting_errors:\n'
                            '-            if isinstance(e, SQLLintError):\n'
                            '+            if isinstance(e, SQLLintError) and not isinstance(e, '
                            '_SQLRuleError):\n'
                            '                 assert e.segment.pos_marker\n'
                            '                 if (\n'
                            '                     # Is it in a literal section?\n'
                            'diff --git a/src/sqlfluff/core/rules/base.py b/src/sqlfluff/core/rules/base.py\n'
                            'index a3eae5f..dbcd32a 100644\n'
                            '--- a/src/sqlfluff/core/rules/base.py\n'
                            '+++ b/src/sqlfluff/core/rules/base.py\n'
                            '@@ -35,7 +35,7 @@ from typing import (\n'
                            ' \n'
                            ' import regex\n'
                            ' \n'
                            '-from sqlfluff.core.errors import SQLFluffUserError, SQLLintError\n'
                            '+from sqlfluff.core.errors import SQLFluffUserError, SQLLintError, '
                            '_SQLRuleError\n'
                            ' from sqlfluff.core.helpers.string import split_comma_separated_string\n'
                            ' from sqlfluff.core.parser import BaseSegment, RawSegment\n'
                            ' from sqlfluff.core.plugin.host import is_main_process, plugins_loaded\n'
                            '@@ -568,7 +568,7 @@ class BaseRule(metaclass=RuleMetaclass):\n'
                            '                 exception_line, _ = '
                            'root_context.segment.pos_marker.source_position()\n'
                            '                 self._log_critical_errors(e)\n'
                            '                 vs.append(\n'
                            '-                    SQLLintError(\n'
                            '+                    _SQLRuleError(\n'
                            '                         rule=self,\n'
                            '                         segment=root_context.segment,\n'
                            '                         fixes=[],\n'
                            '@@ -628,7 +628,7 @@ class BaseRule(metaclass=RuleMetaclass):\n'
                            '                 exception_line, _ = '
                            'context.segment.pos_marker.source_position()\n'
                            '                 self._log_critical_errors(e)\n'
                            '                 vs.append(\n'
                            '-                    SQLLintError(\n'
                            '+                    _SQLRuleError(\n'
                            '                         rule=self,\n'
                            '                         segment=context.segment,\n'
                            '                         fixes=[],\n',
 'sqlfluff__sqlfluff-9259': 'diff --git a/src/sqlfluff/utils/reflow/respace.py '
                            'b/src/sqlfluff/utils/reflow/respace.py\n'
                            'index 424fa09..9f4f40c 100644\n'
                            '--- a/src/sqlfluff/utils/reflow/respace.py\n'
                            '+++ b/src/sqlfluff/utils/reflow/respace.py\n'
                            '@@ -1054,7 +1054,9 @@ def handle_respace__inline_without_space(\n'
                            '             ],\n'
                            '             description=desc,\n'
                            '         )\n'
                            '-    else:  # pragma: no cover\n'
                            '-        NotImplementedError("Not set up to handle a missing _after_ and '
                            '_before_.")\n'
                            '+    else:\n'
                            '+        raise NotImplementedError(\n'
                            '+            "Not set up to handle a missing _after_ and _before_."\n'
                            '+        )\n'
                            ' \n'
                            '     return segment_buffer, existing_results + [new_result], True\n',
 'sqlfluff__sqlfluff-8871': 'diff --git a/src/sqlfluff/core/templaters/placeholder.py '
                            'b/src/sqlfluff/core/templaters/placeholder.py\n'
                            'index c2cd40a..e4350d9 100644\n'
                            '--- a/src/sqlfluff/core/templaters/placeholder.py\n'
                            '+++ b/src/sqlfluff/core/templaters/placeholder.py\n'
                            '@@ -99,17 +99,17 @@ class PlaceholderTemplater(RawTemplater):\n'
                            '     ) -> dict[str, Any]:\n'
                            '         """Get the templating context from the config."""\n'
                            '         live_context = super().get_context(fname, config)\n'
                            '+        # None allows a nested config to clear an inherited style or regex.\n'
                            '+        param_regex = live_context.get("param_regex")\n'
                            '+        param_style = live_context.get("param_style")\n'
                            ' \n'
                            '-        if "param_regex" in live_context and "param_style" in live_context:\n'
                            '+        if param_regex is not None and param_style is not None:\n'
                            '             raise ValueError(\n'
                            '                 "Either param_style or param_regex must be provided, not '
                            'both"\n'
                            '             )\n'
                            '-        if "param_regex" in live_context:\n'
                            '-            live_context["__bind_param_regex"] = regex.compile(\n'
                            '-                live_context["param_regex"]\n'
                            '-            )\n'
                            '-        elif "param_style" in live_context:\n'
                            '-            param_style = live_context["param_style"]\n'
                            '+        if param_regex is not None:\n'
                            '+            live_context["__bind_param_regex"] = regex.compile(param_regex)\n'
                            '+        elif param_style is not None:\n'
                            '             if param_style not in KNOWN_STYLES:\n'
                            '                 raise ValueError(\n'
                            '                     \'Unknown param_style "{}", available are: {}\'.format(\n',
 'astropy__astropy-20538': 'diff --git a/astropy/logger.py b/astropy/logger.py\n'
                           'index d10b9c30c..a92d851e0 100644\n'
                           '--- a/astropy/logger.py\n'
                           '+++ b/astropy/logger.py\n'
                           '@@ -491,11 +491,27 @@ class AstropyLogger(Logger):\n'
                           '         """\n'
                           '         Reset logger to its initial state.\n'
                           '         """\n'
                           '-        # Reset any previously installed hooks\n'
                           '+        # Reset any previously installed hooks. This runs at import time via\n'
                           '+        # ``_init_log()``, so it must not raise if another library (e.g. a\n'
                           '+        # coverage plugin such as pytest-cov) has replaced '
                           '``warnings.showwarning``\n'
                           '+        # or ``sys.excepthook`` after Astropy installed its own. In that case '
                           'we\n'
                           "+        # relinquish Astropy's hook bookkeeping without clobbering the third\n"
                           "+        # party's hook, instead of letting the ``LoggingError`` propagate and\n"
                           '+        # make ``import astropy`` fail\n'
                           '         if self.warnings_logging_enabled():\n'
                           '-            self.disable_warnings_logging()\n'
                           '+            try:\n'
                           '+                self.disable_warnings_logging()\n'
                           '+            except LoggingError:\n'
                           '+                # Another library overrode warnings.showwarning; leave it in\n'
                           '+                # place and just clear our own record of the original hook.\n'
                           '+                self._showwarning_orig = None\n'
                           '         if self.exception_logging_enabled():\n'
                           '-            self.disable_exception_logging()\n'
                           '+            try:\n'
                           '+                self.disable_exception_logging()\n'
                           '+            except LoggingError:\n'
                           '+                # Another library overrode sys.excepthook; leave it in place\n'
                           '+                # and just clear our own record of the original hook.\n'
                           '+                self._excepthook_orig = None\n'
                           ' \n'
                           '         # Remove all previous handlers\n'
                           '         for handler in self.handlers[:]:\n',
 'astropy__astropy-19351': 'diff --git a/astropy/utils/shapes.py b/astropy/utils/shapes.py\n'
                           'index 404556572..85657974d 100644\n'
                           '--- a/astropy/utils/shapes.py\n'
                           '+++ b/astropy/utils/shapes.py\n'
                           '@@ -148,7 +148,7 @@ class NDArrayShapeMethods:\n'
                           '         obviously, no output array can be given.\n'
                           '         """\n'
                           '         if out is not None:\n'
                           '-            return NotImplementedError("cannot pass \'out\' argument to '
                           '\'take.")\n'
                           '+            raise NotImplementedError("cannot pass \'out\' argument to '
                           '\'take.")\n'
                           ' \n'
                           '         return self._apply("take", indices, axis=axis, mode=mode)\n'
                           ' \n',
 'astropy__astropy-20224': 'diff --git a/astropy/units/core.py b/astropy/units/core.py\n'
                           'index 2eda8ccf1..e03703b96 100644\n'
                           '--- a/astropy/units/core.py\n'
                           '+++ b/astropy/units/core.py\n'
                           '@@ -366,7 +366,11 @@ class UnitBase:\n'
                           ' \n'
                           '     @cached_property\n'
                           '     def _hash(self) -> int:\n'
                           '-        return hash((self.scale, *[x.name for x in self.bases], *map(str, '
                           'self.powers)))\n'
                           "+        # if we're just a wrapper around another unit, let our hash be the "
                           'same\n'
                           "+        # as that unit's.\n"
                           '+        if self.scale == 1 and len(self.powers) == 1 and self.powers[0] == 1:\n'
                           '+            return hash(self.bases[0])\n'
                           '+        return hash((self.scale, *self.bases, *self.powers))\n'
                           ' \n'
                           '     def __getstate__(self) -> dict[str, object]:\n'
                           '         # If we get pickled, we should *not* store the memoized members since\n'
                           '@@ -1937,6 +1941,10 @@ class IrreducibleUnit(NamedUnit):\n'
                           '             self.__getstate__(),\n'
                           '         )\n'
                           ' \n'
                           '+    @cached_property\n'
                           '+    def _hash(self) -> int:\n'
                           '+        return hash((self.name, self.__class__.__name__))\n'
                           '+\n'
                           '     @property\n'
                           '     def represents(self) -> Self:\n'
                           '         """The unit that this named unit represents.\n',
 'astropy__astropy-20174': 'diff --git a/astropy/units/cds.py b/astropy/units/cds.py\n'
                           'index 40b7b7094..ac7547eba 100644\n'
                           '--- a/astropy/units/cds.py\n'
                           '+++ b/astropy/units/cds.py\n'
                           '@@ -114,7 +114,7 @@ def _initialize_module():\n'
                           '         (["k"], _si.k_B, "Boltzmann"),\n'
                           '         (["l"], u.l, "litre", ["a"]),\n'
                           '         (["lm"], u.lm, "lumen"),\n'
                           '-        (["Lsun", "solLum"], u.solLum, "solar luminosity"),\n'
                           '+        (["solLum", "Lsun"], u.solLum, "solar luminosity"),\n'
                           '         (["lx"], u.lx, "lux"),\n'
                           '         (["m"], u.m, "meter"),\n'
                           '         (["mag"], u.mag, "magnitude"),\n'
                           '@@ -139,7 +139,7 @@ def _initialize_module():\n'
                           '         (["rad"], u.radian, "radian"),\n'
                           '         (["Rgeo"], _si.R_earth, "Earth equatorial radius"),\n'
                           '         (["Rjup"], _si.R_jup, "Jupiter equatorial radius"),\n'
                           '-        (["Rsun", "solRad"], u.solRad, "solar radius"),\n'
                           '+        (["solRad", "Rsun"], u.solRad, "solar radius"),\n'
                           '         (["Ry"], u.Ry, "Rydberg"),\n'
                           '         (["S"], u.S, "Siemens"),\n'
                           '         (["s", "sec"], u.s, "second"),\n',
 'astropy__astropy-19106': 'diff --git a/astropy/units/quantity_helper/function_helpers.py '
                           'b/astropy/units/quantity_helper/function_helpers.py\n'
                           'index 34958309a..91a4f9733 100644\n'
                           '--- a/astropy/units/quantity_helper/function_helpers.py\n'
                           '+++ b/astropy/units/quantity_helper/function_helpers.py\n'
                           '@@ -1519,7 +1519,11 @@ def structured_to_unstructured(arr, *args, **kwargs):\n'
                           '     """\n'
                           '     from astropy.units import StructuredUnit\n'
                           ' \n'
                           '-    target_unit = arr.unit.values()[0]\n'
                           '+    if isinstance(arr.unit, StructuredUnit) and len(arr.unit) > 0:\n'
                           '+        target_unit = next(iter(arr.unit.values()))\n'
                           '+    else:\n'
                           "+        # Fallback if the unit isn't structured or is empty\n"
                           '+        target_unit = arr.unit\n'
                           ' \n'
                           '     def replace_unit(x):\n'
                           '         if isinstance(x, StructuredUnit):\n'
                           '@@ -1527,7 +1531,8 @@ def structured_to_unstructured(arr, *args, **kwargs):\n'
                           '         else:\n'
                           '             return target_unit\n'
                           ' \n'
                           '-    to_unit = arr.unit._recursively_apply(replace_unit)\n'
                           '+    to_unit = replace_unit(arr.unit)\n'
                           '+\n'
                           '     return (arr.to_value(to_unit),) + args, kwargs, target_unit, None\n'
                           ' \n'
                           ' \n'}

CROSS_REPO_NATIVE_HIST_15_IDS: list[str] = [item["task_id"] for item in CROSS_REPO_NATIVE_HIST_15_SPECS_RAW]

CROSS_REPO_NATIVE_HIST_15_TASKS: dict[str, F2PTaskSpec] = {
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
    for item in CROSS_REPO_NATIVE_HIST_15_SPECS_RAW
}

NATIVE_HIST_TRAIN_NEW_10_IDS: list[str] = ['requests__requests-7427',
 'requests__requests-7315',
 'requests__requests-6592',
 'sqlfluff__sqlfluff-9231',
 'sqlfluff__sqlfluff-9244',
 'sqlfluff__sqlfluff-9084',
 'astropy__astropy-20538',
 'astropy__astropy-19351',
 'astropy__astropy-20224',
 'astropy__astropy-20174']
NATIVE_HIST_HOLDOUT_NEW_5_IDS: list[str] = ['requests__requests-7309',
 'requests__requests-6628',
 'sqlfluff__sqlfluff-9259',
 'sqlfluff__sqlfluff-8871',
 'astropy__astropy-19106']

NATIVE_HIST_TRAIN_20_IDS: list[str] = list(SWEBENCH_HISTORICAL_10_IDS) + NATIVE_HIST_TRAIN_NEW_10_IDS
NATIVE_HIST_HOLDOUT_15_IDS: list[str] = list(SWEBENCH_HIST_HOLDOUT_10_IDS) + NATIVE_HIST_HOLDOUT_NEW_5_IDS
NATIVE_HISTORICAL_35_IDS: list[str] = NATIVE_HIST_TRAIN_20_IDS + NATIVE_HIST_HOLDOUT_15_IDS

NATIVE_HISTORICAL_35_TASKS: dict[str, F2PTaskSpec] = {
    **SWEBENCH_HISTORICAL_TASKS,
    **CROSS_REPO_NATIVE_HIST_15_TASKS,
}

NATIVE_HISTORICAL_35_GOLD_PATCHES: dict[str, str] = {
    **SWEBENCH_GOLD_PATCHES,
    **CROSS_REPO_NATIVE_GOLD_PATCHES,
}


def build_f2p_evaluator_with_native_35(
    repos_dir: str = "dataset/repos",
    timeout_sec: int = 30,
) -> F2PPatchEvaluator:
    """构造同时包含原 64 题与新增 15 道跨三仓原生历史真题（共 79 题，含完整 35 道四仓原生历史集）的评测器。"""
    all_tasks = {
        **DEFAULT_F2P_TASKS,
        **EXTENDED_STRATIFIED_24_TASKS,
        **SWEBENCH_HISTORICAL_TASKS,
        **CROSS_REPO_NATIVE_HIST_15_TASKS,
    }
    return F2PPatchEvaluator(repos_dir=repos_dir, tasks=all_tasks, timeout_sec=timeout_sec)
