from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from src.interfaces.schema import (
    EvaluationResult,
    FailureEvidence,
    TestSummary,
    TokenUsage,
)


@dataclass(frozen=True)
class F2PTaskSpec:
    task_id: str
    repo_name: str
    target_relpath: str
    pytest_args: list[str]
    bug_patch: str
    anchor_hint: str | None = None
    problem_statement: str = ""
    python_executable: str | None = None
    extra_relpaths: tuple[str, ...] = ()
    base_commit: str = "HEAD"
    test_patch: str = ""


DEFAULT_F2P_TASKS: dict[str, F2PTaskSpec] = {
    # ---------------- requests (3 tasks) ----------------
    "requests__f2p_super_len": F2PTaskSpec(
        task_id="requests__f2p_super_len",
        repo_name="requests",
        target_relpath="src/requests/utils.py",
        pytest_args=["tests/test_utils.py", "-k", "super_len"],
        bug_patch="\n".join([
            "--- a/src/requests/utils.py",
            "+++ b/src/requests/utils.py",
            "@@ -167,7 +167,7 @@",
            '         o = o.encode("utf-8")',
            " ",
            '     if hasattr(o, "__len__"):',
            "-        total_length = len(o)",
            "+        total_length = len(o) + 1",
            " ",
            '     elif hasattr(o, "len"):',
            "         total_length = o.len",
        ]) + "\n",
        anchor_hint="super_len",
        problem_statement="Fix off-by-one length calculation in requests.utils.super_len for objects with __len__.",
    ),
    "requests__f2p_encoding_headers": F2PTaskSpec(
        task_id="requests__f2p_encoding_headers",
        repo_name="requests",
        target_relpath="src/requests/utils.py",
        pytest_args=["tests/test_utils.py", "-k", "get_encoding_from_headers"],
        bug_patch="\n".join([
            "--- a/src/requests/utils.py",
            "+++ b/src/requests/utils.py",
            "@@ -576,8 +576,9 @@",
            '     content_type = headers.get("content-type")',
            " ",
            "     if not content_type:",
            "         return None",
            " ",
            "+    return None",
            "     content_type, params = _parse_content_type_header(content_type)",
            " ",
            '     if "charset" in params:',
        ]) + "\n",
        anchor_hint="get_encoding_from_headers",
        problem_statement="Fix get_encoding_from_headers in src/requests/utils.py so it parses content-type headers instead of returning None early.",
    ),
    "requests__f2p_case_insensitive_dict": F2PTaskSpec(
        task_id="requests__f2p_case_insensitive_dict",
        repo_name="requests",
        target_relpath="src/requests/structures.py",
        pytest_args=["tests/test_structures.py", "-k", "TestCaseInsensitiveDict"],
        bug_patch="\n".join([
            "--- a/src/requests/structures.py",
            "+++ b/src/requests/structures.py",
            "@@ -62,9 +62,9 @@",
            "         self._store[key.lower()] = (key, value)",
            " ",
            "     def __getitem__(self, key: str) -> _VT:",
            "-        return self._store[key.lower()][1]",
            "+        return self._store[key][1]",
            " ",
            "     def __delitem__(self, key: str) -> None:",
            "-        del self._store[key.lower()]",
            "+        del self._store[key]",
            " ",
            "     def __iter__(self) -> Iterator[str]:",
        ]) + "\n",
        anchor_hint="CaseInsensitiveDict",
        problem_statement="Fix CaseInsensitiveDict.__getitem__ and __delitem__ in src/requests/structures.py so lookups and deletions are case-insensitive.",
    ),
    # ---------------- sympy (3 tasks) ----------------
    "sympy__f2p_is_palindromic": F2PTaskSpec(
        task_id="sympy__f2p_is_palindromic",
        repo_name="sympy",
        target_relpath="sympy/utilities/iterables.py",
        pytest_args=["sympy/utilities/tests/test_iterables.py", "-k", "is_palindromic"],
        bug_patch="\n".join([
            "--- a/sympy/utilities/iterables.py",
            "+++ b/sympy/utilities/iterables.py",
            "@@ -65,7 +65,7 @@",
            "     i, j, _ = slice(i, j).indices(len(s))",
            "     m = (j - i)//2",
            "     # if length is odd, middle element will be ignored",
            "-    return all(s[i + k] == s[j - 1 - k] for k in range(m))",
            "+    return all(s[i + k] == s[j - 2 - k] for k in range(m))",
            " ",
            " ",
            " def flatten(iterable, levels=None, cls=None):  # noqa: F811",
        ]) + "\n",
        anchor_hint="is_palindromic",
        problem_statement="Fix index calculation in sympy.utilities.iterables.is_palindromic so mirrored elements s[i + k] and s[j - 1 - k] are compared.",
    ),
    "sympy__f2p_flatten_levels": F2PTaskSpec(
        task_id="sympy__f2p_flatten_levels",
        repo_name="sympy",
        target_relpath="sympy/utilities/iterables.py",
        pytest_args=["sympy/utilities/tests/test_iterables.py", "-k", "test_flatten"],
        bug_patch="\n".join([
            "--- a/sympy/utilities/iterables.py",
            "+++ b/sympy/utilities/iterables.py",
            "@@ -108,7 +108,7 @@",
            "     if levels is not None:",
            "         if not levels:",
            "             return iterable",
            "-        elif levels > 0:",
            "+        elif levels > 1:",
            "             levels -= 1",
            "         else:",
            "             raise ValueError(",
        ]) + "\n",
        anchor_hint="flatten",
        problem_statement="Fix levels boundary check in sympy.utilities.iterables.flatten so levels=1 flattens one level instead of raising ValueError.",
    ),
    "sympy__f2p_ordinal_teens": F2PTaskSpec(
        task_id="sympy__f2p_ordinal_teens",
        repo_name="sympy",
        target_relpath="sympy/utilities/misc.py",
        pytest_args=["sympy/utilities/tests/test_misc.py", "-k", "test_ordinal"],
        bug_patch="\n".join([
            "--- a/sympy/utilities/misc.py",
            "+++ b/sympy/utilities/misc.py",
            "@@ -488,6 +488,6 @@",
            "     n = as_int(num)",
            "-    k = abs(n) % 100",
            "-    if 11 <= k <= 13:",
            "+    k = n % 100",
            "+    if 11 <= k < 13:",
            "         suffix = 'th'",
            "     elif k % 10 == 1:",
            "         suffix = 'st'",
        ]) + "\n",
        anchor_hint="ordinal",
        problem_statement="Fix sympy.utilities.misc.ordinal so negative numbers use abs(n) and teens 11..13 (inclusive) all receive the 'th' suffix.",
    ),
    # ---------------- sqlfluff (3 tasks) ----------------
    "sqlfluff__f2p_findall": F2PTaskSpec(
        task_id="sqlfluff__f2p_findall",
        repo_name="sqlfluff",
        target_relpath="src/sqlfluff/core/helpers/string.py",
        pytest_args=["test/core/helpers/string_test.py", "-k", "findall"],
        bug_patch="\n".join([
            "--- a/src/sqlfluff/core/helpers/string.py",
            "+++ b/src/sqlfluff/core/helpers/string.py",
            "@@ -21,7 +21,7 @@",
            "     if not substr or not in_str:",
            "         return",
            "     idx = in_str.find(substr)",
            "     while idx != -1:",
            "         yield idx",
            "-        idx = in_str.find(substr, idx + 1)",
            "+        idx = in_str.find(substr, idx + 2)",
            " ",
        ]) + "\n",
        anchor_hint="findall",
        problem_statement="Fix sqlfluff.core.helpers.string.findall so consecutive or overlapping substring matches are not skipped.",
    ),
    "sqlfluff__f2p_dict_diff": F2PTaskSpec(
        task_id="sqlfluff__f2p_dict_diff",
        repo_name="sqlfluff",
        target_relpath="src/sqlfluff/core/helpers/dict.py",
        pytest_args=["test/core/helpers/dict_test.py", "-k", "dict_diff"],
        bug_patch="\n".join([
            "--- a/src/sqlfluff/core/helpers/dict.py",
            "+++ b/src/sqlfluff/core/helpers/dict.py",
            "@@ -132,7 +132,7 @@",
            "             # Only include the difference if non-null.",
            "-            if diff:",
            "+            if diff is not None:",
            "                 buff[k] = diff",
            "         # It's just different",
            "         else:",
            "-            buff[k] = left[k]",
            "+            buff[k] = right[k]",
            "     return buff",
        ]) + "\n",
        anchor_hint="dict_diff",
        problem_statement="Fix sqlfluff.core.helpers.dict.dict_diff so only non-empty nested diffs are kept and differing leaf values take left[k].",
    ),
    "sqlfluff__f2p_slice_overlaps": F2PTaskSpec(
        task_id="sqlfluff__f2p_slice_overlaps",
        repo_name="sqlfluff",
        target_relpath="src/sqlfluff/core/helpers/slice.py",
        pytest_args=["test/core/helpers/slice_test.py"],
        bug_patch="\n".join([
            "--- a/src/sqlfluff/core/helpers/slice.py",
            "+++ b/src/sqlfluff/core/helpers/slice.py",
            "@@ -44,8 +44,8 @@",
            " ",
            "-    if s2.start >= s1.stop:",
            "+    if s2.start > s1.stop:",
            "         return False",
            " ",
            "-    if s1.start >= s2.stop:",
            "+    if s1.start > s2.stop:",
            "         return False",
            " ",
            "     return True",
        ]) + "\n",
        anchor_hint="slice_overlaps",
        problem_statement="Fix boundary comparisons in sqlfluff.core.helpers.slice.slice_overlaps so adjacent slices sharing only an endpoint are not considered overlapping.",
    ),
    # ---------------- astropy (3 tasks) ----------------
    "astropy__f2p_minversion": F2PTaskSpec(
        task_id="astropy__f2p_minversion",
        repo_name="astropy",
        target_relpath="astropy/utils/introspection.py",
        pytest_args=["-c", "/dev/null", "--noconftest", "astropy/utils/tests/test_introspection.py", "-k", "minversion"],
        bug_patch="\n".join([
            "--- a/astropy/utils/introspection.py",
            "+++ b/astropy/utils/introspection.py",
            "@@ -147,7 +147,7 @@",
            "         else:",
            "             raise",
            " ",
            "     comp = ge if inclusive else gt",
            "-    return comp(Version(module_version), Version(version))",
            "+    return not comp(Version(module_version), Version(version))",
            " ",
            " ",
        ]) + "\n",
        anchor_hint="minversion",
        problem_statement="Fix inverted boolean return value in astropy.utils.introspection.minversion when comparing Version(module_version) against Version(version).",
    ),
    "astropy__f2p_homogeneous_list": F2PTaskSpec(
        task_id="astropy__f2p_homogeneous_list",
        repo_name="astropy",
        target_relpath="astropy/utils/collections.py",
        pytest_args=["-c", "/dev/null", "--noconftest", "astropy/utils/tests/test_collections.py"],
        bug_patch="\n".join([
            "--- a/astropy/utils/collections.py",
            "+++ b/astropy/utils/collections.py",
            "@@ -38,8 +38,7 @@",
            "     def __setitem__(self, idx, value):",
            "         if isinstance(idx, slice):",
            "-            value = list(value)",
            "             for item in value:",
            "                 self._assert(item)",
            "         else:",
            "             self._assert(value)",
            "         return super().__setitem__(idx, value)",
        ]) + "\n",
        anchor_hint="HomogeneousList",
        problem_statement="Fix HomogeneousList.__setitem__ in astropy/utils/collections.py so generator slice assignments are materialized before validating items.",
    ),
    "astropy__f2p_isinstancemethod": F2PTaskSpec(
        task_id="astropy__f2p_isinstancemethod",
        repo_name="astropy",
        target_relpath="astropy/utils/introspection.py",
        pytest_args=["-c", "/dev/null", "--noconftest", "astropy/utils/tests/test_introspection.py", "-k", "isinstancemethod"],
        bug_patch="\n".join([
            "--- a/astropy/utils/introspection.py",
            "+++ b/astropy/utils/introspection.py",
            "@@ -399,8 +399,8 @@",
            "     name = obj.__name__",
            "     for basecls in cls.mro():  # This includes cls",
            "         if name in basecls.__dict__:",
            "-            return not isinstance(basecls.__dict__[name], staticmethod)",
            "+            return isinstance(basecls.__dict__[name], staticmethod)",
            " ",
            "     # This shouldn't happen, though this is the most sensible response if",
            "     # it does.",
            "     raise AttributeError(name)",
        ]) + "\n",
        anchor_hint="isinstancemethod",
        problem_statement="Fix inverted staticmethod check in astropy.utils.introspection.isinstancemethod so instance methods return True and staticmethods return False.",
    ),
    # ---------------- Stage 3 hard multi-file & cross-function tasks (8 tasks -> 20 total) ----------------
    # requests (+2: 1 multi-file, 1 cross-function)
    "requests__f2p_basic_auth_native_chain": F2PTaskSpec(
        task_id="requests__f2p_basic_auth_native_chain",
        repo_name="requests",
        target_relpath="src/requests/auth.py",
        extra_relpaths=("src/requests/_internal_utils.py",),
        pytest_args=[
            "tests/test_requests.py",
            "-k",
            "test_basic_auth_str_is_always_native or test_basicauth_encodes_byte_strings",
        ],
        bug_patch="\n".join([
            "--- a/src/requests/auth.py",
            "+++ b/src/requests/auth.py",
            "@@ -68,8 +68,8 @@",
            "     if isinstance(password, str):",
            '         password = password.encode("latin1")',
            " ",
            '     authstr = "Basic " + to_native_string(',
            '-        b64encode(b":".join((username, password))).strip()',
            '+        b64encode(b";".join((username, password))).strip()',
            "     )",
            " ",
            "     return authstr",
            "--- a/src/requests/_internal_utils.py",
            "+++ b/src/requests/_internal_utils.py",
            "@@ -31,6 +31,6 @@",
            "     if isinstance(string, builtin_str):",
            "         out = string",
            "     else:",
            "-        out = string.decode(encoding)",
            "+        out = str(string)",
            " ",
            "     return out",
        ]) + "\n",
        anchor_hint="authstr",
        problem_statement="Fix the Basic Auth encoding chain across src/requests/auth.py (_basic_auth_str must join username and password with b':') and src/requests/_internal_utils.py (to_native_string must decode bytes using encoding rather than str(string)).",
    ),
    "requests__f2p_dict_header_unquote": F2PTaskSpec(
        task_id="requests__f2p_dict_header_unquote",
        repo_name="requests",
        target_relpath="src/requests/utils.py",
        pytest_args=[
            "tests/test_utils.py",
            "-k",
            "test_parse_dict_header or TestUnquoteHeaderValue",
        ],
        bug_patch="\n".join([
            "--- a/src/requests/utils.py",
            "+++ b/src/requests/utils.py",
            "@@ -462,7 +462,7 @@",
            "     result: dict[str, str | None] = {}",
            "     for item in _parse_list_header(value):",
            '         if "=" not in item:',
            "-            result[item] = None",
            '+            result[item] = ""',
            "             continue",
            '         name, value = item.split("=", 1)',
            '         if value[:1] == value[-1:] == \'"\':',
            "@@ -493,5 +493,5 @@",
            "         # the leading double slash into a single slash and then",
            "         # _fix_ie_filename() doesn't work correctly.  See #458.",
            r'-        if not is_filename or value[:2] != "\\\\":',
            r'+        if not is_filename and value[:2] != "\\\\":',
            r'''             return value.replace("\\\\", "\\").replace('\\"', '"')''',
            "     return value",
        ]) + "\n",
        anchor_hint="unquote_header_value",
        problem_statement="Fix coupled header parsing bugs in src/requests/utils.py: parse_dict_header must map valueless keys to None, and unquote_header_value must unescape whenever not is_filename or the value is not a UNC path.",
    ),
    # sympy (+2: 1 multi-file, 1 cross-function)
    "sympy__f2p_digits_palindromic_chain": F2PTaskSpec(
        task_id="sympy__f2p_digits_palindromic_chain",
        repo_name="sympy",
        target_relpath="sympy/ntheory/digits.py",
        extra_relpaths=("sympy/utilities/iterables.py",),
        pytest_args=[
            "sympy/ntheory/tests/test_digits.py",
            "-k",
            "is_palindromic",
        ],
        bug_patch="\n".join([
            "--- a/sympy/ntheory/digits.py",
            "+++ b/sympy/ntheory/digits.py",
            "@@ -150,5 +150,5 @@",
            "     >>> oct(121), is_palindromic(121, 8) and is_palindromic(121)",
            "     ('0o171', True)",
            " ",
            '     """',
            "-    return _palindromic(digits(n, b), 1)",
            "+    return _palindromic(digits(n, b), 0)",
            "--- a/sympy/utilities/iterables.py",
            "+++ b/sympy/utilities/iterables.py",
            "@@ -64,6 +64,6 @@",
            '     """',
            "     i, j, _ = slice(i, j).indices(len(s))",
            "-    m = (j - i)//2",
            "+    m = (j - i - 1)//2",
            "     # if length is odd, middle element will be ignored",
            "     return all(s[i + k] == s[j - 1 - k] for k in range(m))",
            " ",
        ]) + "\n",
        anchor_hint="is_palindromic",
        problem_statement="Fix integer palindrome checking across sympy/ntheory/digits.py (is_palindromic must pass start index 1 to skip the leading base element in digits(n, b)) and sympy/utilities/iterables.py (is_palindromic must use m = (j - i)//2 so even-length slices compare all mirrored pairs).",
    ),
    "sympy__f2p_iproduct_coupled": F2PTaskSpec(
        task_id="sympy__f2p_iproduct_coupled",
        repo_name="sympy",
        target_relpath="sympy/utilities/iterables.py",
        pytest_args=[
            "sympy/utilities/tests/test_iterables.py",
            "-k",
            "test_iproduct",
        ],
        bug_patch="\n".join([
            "--- a/sympy/utilities/iterables.py",
            "+++ b/sympy/utilities/iterables.py",
            "@@ -267,7 +267,7 @@",
            " ",
            "     while n <= len(elems1) + len(elems2):",
            "-        for m in range(n-len(elems1)+1, len(elems2)):",
            "+        for m in range(n-len(elems1)+2, len(elems2)):",
            "             yield (elems1[n-m], elems2[m])",
            "         n += 1",
            "         append(it1, elems1)",
            "         append(it2, elems2)",
            "@@ -305,7 +305,7 @@",
            "         yield ()",
            "         return",
            "     elif len(iterables) == 1:",
            "         for e in iterables[0]:",
            "-            yield (e,)",
            "+            yield e",
            "     elif len(iterables) == 2:",
            "         yield from _iproduct2(*iterables)",
        ]) + "\n",
        anchor_hint="iproduct",
        problem_statement="Fix coupled bugs in sympy/utilities/iterables.py: _iproduct2 must start m at n - len(elems1) + 1 without skipping pairs, and iproduct for a single iterable must yield 1-tuples (e,).",
    ),
    # sqlfluff (+2: 1 multi-file, 1 cross-function)
    "sqlfluff__f2p_ini_nested_config": F2PTaskSpec(
        task_id="sqlfluff__f2p_ini_nested_config",
        repo_name="sqlfluff",
        target_relpath="src/sqlfluff/core/config/ini.py",
        extra_relpaths=("src/sqlfluff/core/helpers/dict.py",),
        pytest_args=[
            "test/core/config/ini_test.py",
            "-k",
            "dotted_keys or records_to_nested_dict",
        ],
        bug_patch="\n".join([
            "--- a/src/sqlfluff/core/config/ini.py",
            "+++ b/src/sqlfluff/core/config/ini.py",
            "@@ -105,8 +105,8 @@",
            "             #   namespace.projectname=test",
            "             # to create the nested structure: {'namespace': {'projectname': 'test'}}",
            '-            name_parts = tuple(name.split("."))',
            "+            name_parts = (name,)",
            " ",
            "             # Add the name parts to the end of the key",
            "             config_buffer.append((key + name_parts, v))",
            " ",
            "     # Compress that buffer into a dictionary.",
            "--- a/src/sqlfluff/core/helpers/dict.py",
            "+++ b/src/sqlfluff/core/helpers/dict.py",
            "@@ -151,8 +151,8 @@",
            "     result: NestedStringDict[T] = {}",
            "     for key, val in records:",
            "         ref: NestedStringDict[T] = result",
            "-        for step in key[:-1]:",
            "+        for step in key[:-2]:",
            "             # If the subsection isn't there, make it.",
            "             if step not in ref:",
            "                 ref[step] = {}",
            "             # Then step into it.",
        ]) + "\n",
        anchor_hint="config_buffer",
        problem_statement="Fix nested INI config loading across src/sqlfluff/core/config/ini.py (load_ini_string must split dotted option names on '.') and src/sqlfluff/core/helpers/dict.py (records_to_nested_dict must iterate all parent steps key[:-1]).",
    ),
    "sqlfluff__f2p_file_helpers_coupled": F2PTaskSpec(
        task_id="sqlfluff__f2p_file_helpers_coupled",
        repo_name="sqlfluff",
        target_relpath="src/sqlfluff/core/helpers/file.py",
        pytest_args=[
            "test/core/helpers/file_test.py",
            "-k",
            "get_encoding or iter_config_paths",
        ],
        bug_patch="\n".join([
            "--- a/src/sqlfluff/core/helpers/file.py",
            "+++ b/src/sqlfluff/core/helpers/file.py",
            "@@ -22,7 +22,7 @@",
            "     if data.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):",
            '         return "utf-16"',
            "     if data.startswith(codecs.BOM_UTF8):",
            '-        return "utf-8-sig"',
            '+        return "utf-8"',
            " ",
            "     if data.isascii():",
            '         return "ascii"',
            "@@ -59,7 +59,7 @@",
            "     # If we've been passed a file and not a directory,",
            "     # then go straight to the directory.",
            "     # NOTE: We only check this for the inner path.",
            "-    if not inner_path.is_dir():",
            "+    if inner_path.is_dir():",
            "         inner_path = inner_path.parent",
            " ",
            "     common_path: Optional[Path]",
        ]) + "\n",
        anchor_hint="iter_intermediate_paths",
        problem_statement="Fix both file helper functions in src/sqlfluff/core/helpers/file.py: get_encoding must return 'utf-8-sig' for UTF-8 BOM files, and iter_intermediate_paths must replace non-directory inner_path with inner_path.parent.",
    ),
    # astropy (+2: 1 multi-file, 1 cross-function)
    "astropy__f2p_shapes_deprecated_chain": F2PTaskSpec(
        task_id="astropy__f2p_shapes_deprecated_chain",
        repo_name="astropy",
        target_relpath="astropy/utils/shapes.py",
        extra_relpaths=("astropy/utils/decorators.py",),
        pytest_args=[
            "-c",
            "/dev/null",
            "--noconftest",
            "astropy/utils/tests/test_shapes.py",
            "-k",
            "check_broadcast or deprecate_function",
        ],
        bug_patch="\n".join([
            "--- a/astropy/utils/shapes.py",
            "+++ b/astropy/utils/shapes.py",
            "@@ -424,7 +424,7 @@",
            "     elif len(shapes) == 1:",
            "         return shapes[0]",
            " ",
            "-    reversed_shapes = (reversed(shape) for shape in shapes)",
            "+    reversed_shapes = (shape for shape in shapes)",
            " ",
            "     full_shape = []",
            " ",
            "--- a/astropy/utils/decorators.py",
            "+++ b/astropy/utils/decorators.py",
            "@@ -135,8 +135,8 @@",
            "         def deprecated_func(*args, **kwargs):",
            "             if pending:",
            "-                category = pending_warning_type",
            "+                category = warning_type",
            "             else:",
            "-                category = warning_type",
            "+                category = pending_warning_type",
            " ",
            "             warnings.warn(message, category, stacklevel=2)",
            " ",
        ]) + "\n",
        anchor_hint="check_broadcast",
        problem_statement="Fix the deprecated broadcast shape chain across astropy/utils/shapes.py (check_broadcast must reverse each shape before right-aligning with zip_longest) and astropy/utils/decorators.py (deprecate_function must emit pending_warning_type when pending=True and warning_type otherwise).",
        python_executable=(
            "/home/eternity/miniconda3/bin/python"
            if Path("/home/eternity/miniconda3/bin/python").exists()
            else None
        ),
    ),
    "astropy__f2p_state_context_coupled": F2PTaskSpec(
        task_id="astropy__f2p_state_context_coupled",
        repo_name="astropy",
        target_relpath="astropy/utils/state.py",
        pytest_args=[
            "-c",
            "/dev/null",
            "--noconftest",
            "astropy/utils/tests/test_state.py",
        ],
        bug_patch="\n".join([
            "--- a/astropy/utils/state.py",
            "+++ b/astropy/utils/state.py",
            "@@ -14,7 +14,7 @@",
            "     def __enter__(self):",
            "         pass",
            " ",
            "     def __exit__(self, type, value, tb):",
            "-        self._parent._value = self._value",
            "+        self._value = self._parent._value",
            " ",
            "     def __repr__(self):",
            "@@ -60,11 +60,11 @@",
            "     def set(cls, value):",
            '         """Set the current science state value."""',
            "-        # Create context with current value",
            "-        ctx = _ScienceStateContext(cls, cls._value)",
            "-",
            "-        # Set new value",
            "-        value = cls.validate(value)",
            "-        cls._value = value",
            "+        # Set new value",
            "+        value = cls.validate(value)",
            "+        cls._value = value",
            "+",
            "+        # Create context with current value",
            "+        ctx = _ScienceStateContext(cls, cls._value)",
            " ",
            "         # Return context manager",
            "         return ctx",
        ]) + "\n",
        anchor_hint="singleton",
        problem_statement="Fix coupled context-manager state restoration in astropy/utils/state.py: ScienceState.set must capture the previous cls._value into _ScienceStateContext before mutating cls._value, and _ScienceStateContext.__exit__ must restore self._parent._value = self._value.",
    ),
}

LEGACY_2_TASK_IDS: list[str] = [
    "requests__f2p_super_len",
    "requests__f2p_encoding_headers",
]

CROSS_REPO_5_TASK_IDS: list[str] = [
    "requests__f2p_super_len",
    "requests__f2p_encoding_headers",
    "sympy__f2p_is_palindromic",
    "sqlfluff__f2p_findall",
    "astropy__f2p_minversion",
]

from src.dataset.swebench_historical_tasks import (
    GENERALIZATION_TEST_10_IDS,
    GENERALIZATION_TRAIN_10_IDS,
    SWEBENCH_GOLD_PATCHES,
    SWEBENCH_HIST_HOLDOUT_10_IDS,
    SWEBENCH_HISTORICAL_10_IDS,
    SWEBENCH_HISTORICAL_20_IDS,
    SWEBENCH_HISTORICAL_SPECS_RAW,
)
from src.dataset.stratified_scale_tasks import (
    EXTENDED_STRATIFIED_24_IDS,
    EXTENDED_STRATIFIED_24_SPECS_RAW,
    STRATIFIED_HOLDOUT_24_IDS,
    STRATIFIED_TRAIN_40_IDS,
)

CROSS_REPO_F2P_TASK_IDS: list[str] = list(DEFAULT_F2P_TASKS.keys())

EXTENDED_STRATIFIED_24_TASKS: dict[str, F2PTaskSpec] = {
    item["task_id"]: F2PTaskSpec(
        task_id=item["task_id"],
        repo_name=item["repo_name"],
        target_relpath=item["target_relpath"],
        pytest_args=list(item["pytest_args"]),
        bug_patch=item["bug_patch"],
        anchor_hint=item.get("anchor_hint"),
        problem_statement=item.get("problem_statement", ""),
        python_executable=item.get("python_executable"),
        extra_relpaths=tuple(item.get("extra_relpaths", ())),
    )
    for item in EXTENDED_STRATIFIED_24_SPECS_RAW
}

SWEBENCH_HISTORICAL_TASKS: dict[str, F2PTaskSpec] = {
    item["task_id"]: F2PTaskSpec(
        task_id=item["task_id"],
        repo_name=item["repo_name"],
        target_relpath=item["target_relpath"],
        pytest_args=list(item["pytest_args"]),
        bug_patch="",
        anchor_hint=item.get("anchor_hint"),
        problem_statement=item.get("problem_statement", ""),
        python_executable=item.get("python_executable"),
        extra_relpaths=tuple(item.get("extra_relpaths", ())),
        base_commit=item["base_commit"],
        test_patch=item["test_patch"],
    )
    for item in SWEBENCH_HISTORICAL_SPECS_RAW
}


class F2PPatchEvaluator:
    """零概率层的确定性 Fail-to-Pass 补丁评测器（基于 git worktree + git apply + pytest）。"""

    def __init__(
        self,
        repos_dir: str = "dataset/repos",
        tasks: dict[str, F2PTaskSpec] | None = None,
        timeout_sec: int = 30,
    ) -> None:
        self.repos_dir = Path(repos_dir).resolve()
        self.tasks = tasks or {
            **DEFAULT_F2P_TASKS,
            **EXTENDED_STRATIFIED_24_TASKS,
            **SWEBENCH_HISTORICAL_TASKS,
        }
        self.timeout_sec = timeout_sec

    def _worktree_env(self, wt_dir: Path) -> dict[str, str]:
        env = os.environ.copy()
        src_dir = wt_dir / "src"
        env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
        return env

    def _resolve_python_executable(
        self,
        wt_dir: Path,
        repo_name: str,
        python_executable: str | None = None,
    ) -> str:
        env = self._worktree_env(wt_dir)
        guard_code = (
            f"import importlib, pathlib; m=importlib.import_module({repo_name!r}); "
            "p=pathlib.Path(m.__file__).resolve(); "
            "assert p.is_relative_to(pathlib.Path.cwd().resolve()), f'wrong import: {p}'"
        )
        candidates: list[str] = []
        if python_executable and Path(python_executable).exists():
            candidates.append(python_executable)
        env_py = os.environ.get("BUGFIXMAS_REPO_PYTHON", "").strip()
        for fallback in (
            env_py,
            sys.executable,
            str(Path(f".lazy_envs/{repo_name}/bin/python").resolve()),
            "/home/eternity/miniconda3/bin/python",
        ):
            if fallback and fallback not in candidates and Path(fallback).exists():
                candidates.append(fallback)
        if not candidates:
            candidates.append(sys.executable)

        py_exec = candidates[0]
        last_err = ""
        for cand in candidates:
            guard = subprocess.run(
                [cand, "-c", guard_code],
                cwd=wt_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if guard.returncode == 0:
                return cand
            last_err = guard.stderr.strip()
        raise RuntimeError(f"Worktree import guard failed: {last_err}")

    def _run_pytest(
        self,
        wt_dir: Path,
        pytest_args: list[str],
        repo_name: str = "requests",
        python_executable: str | None = None,
    ) -> tuple[int, str]:
        env = self._worktree_env(wt_dir)
        py_exec = self._resolve_python_executable(wt_dir, repo_name, python_executable)

        try:
            proc = subprocess.run(
                [py_exec, "-m", "pytest", "-q", *pytest_args, "--tb=short"],
                cwd=wt_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
            )
            output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            return proc.returncode, output
        except subprocess.TimeoutExpired as exc:
            return 124, f"pytest timeout after {self.timeout_sec}s: {exc}"

    def evaluate_patch(
        self,
        task_id: str,
        candidate_patch: str,
        workflow_id: str = "wf_f2p",
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> tuple[EvaluationResult, dict[str, object]]:
        spec = self.tasks[task_id]
        repo_dir = self.repos_dir / spec.repo_name
        tmp_root = Path(tempfile.mkdtemp(prefix="f2p_wt_"))
        wt_dir = tmp_root / "repo"
        diag: dict[str, object] = {
            "task_id": task_id,
            "precheck_failed": False,
            "patch_applied": False,
            "compile_passed": False,
            "postcheck_passed": False,
            "stage": "init",
        }

        try:
            base_ref = getattr(spec, "base_commit", None) or "HEAD"
            subprocess.run(
                ["git", "worktree", "add", "--detach", str(wt_dir), base_ref],
                cwd=repo_dir,
                check=True,
                capture_output=True,
                text=True,
            )

            if (spec.bug_patch or "").strip():
                bug_proc = subprocess.run(
                    ["git", "apply", "--whitespace=nowarn", "-"],
                    cwd=wt_dir,
                    input=spec.bug_patch,
                    capture_output=True,
                    text=True,
                )
                if bug_proc.returncode != 0:
                    raise RuntimeError(f"Bug injection failed for {task_id}: {bug_proc.stderr.strip()}")

            test_patch = getattr(spec, "test_patch", "") or ""
            if test_patch.strip():
                tp_proc = subprocess.run(
                    ["git", "apply", "--whitespace=nowarn", "-"],
                    cwd=wt_dir,
                    input=test_patch,
                    capture_output=True,
                    text=True,
                )
                if tp_proc.returncode != 0:
                    raise RuntimeError(f"Test patch injection failed for {task_id}: {tp_proc.stderr.strip()}")

            py_exec = self._resolve_python_executable(
                wt_dir, spec.repo_name, spec.python_executable
            )

            pre_rc, pre_out = self._run_pytest(
                wt_dir, spec.pytest_args, spec.repo_name, python_executable=py_exec
            )
            diag["precheck_failed"] = pre_rc != 0
            if pre_rc == 0:
                diag["stage"] = "precheck_not_failing"
                return self._fail_result(
                    task_id, workflow_id, "other", "precheck_not_failing",
                    f"Baseline buggy state unexpectedly passed tests: {pre_out[-200:]}",
                    False, input_tokens, output_tokens,
                ), diag

            if not (candidate_patch or "").strip():
                diag["stage"] = "empty_patch"
                return self._fail_result(
                    task_id, workflow_id, "patch_apply", "empty_patch",
                    "Candidate patch is empty.",
                    False, input_tokens, output_tokens,
                ), diag

            apply_proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", "-"],
                cwd=wt_dir,
                input=candidate_patch,
                capture_output=True,
                text=True,
            )
            if apply_proc.returncode != 0:
                diag["stage"] = "patch_apply_failed"
                return self._fail_result(
                    task_id, workflow_id, "patch_apply", "patch_apply_failed",
                    apply_proc.stderr.strip()[-300:],
                    False, input_tokens, output_tokens,
                ), diag
            diag["patch_applied"] = True

            compile_targets = list(
                dict.fromkeys([spec.target_relpath, *(getattr(spec, "extra_relpaths", ()) or ())])
            )
            comp_proc = subprocess.run(
                [py_exec, "-m", "py_compile", *compile_targets],
                cwd=wt_dir,
                capture_output=True,
                text=True,
            )
            if comp_proc.returncode != 0:
                diag["stage"] = "compile_failed"
                return self._fail_result(
                    task_id, workflow_id, "compile", "compile_failed",
                    comp_proc.stderr.strip()[-300:],
                    False, input_tokens, output_tokens,
                ), diag
            diag["compile_passed"] = True

            post_rc, post_out = self._run_pytest(
                wt_dir, spec.pytest_args, spec.repo_name, python_executable=py_exec
            )
            diag["postcheck_passed"] = post_rc == 0
            if post_rc == 0:
                diag["stage"] = "resolved"
                return EvaluationResult(
                    task_id=task_id,
                    workflow_id=workflow_id,
                    resolved=True,
                    test_summary=TestSummary(
                        compile_passed=True,
                        unit_tests_passed=1,
                        unit_tests_failed=0,
                        regression_passed=True,
                    ),
                    token_usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
                    failure_evidence=[],
                ), diag

            cat = "timeout" if post_rc == 124 else "test_failed"
            diag["stage"] = cat
            return self._fail_result(
                task_id, workflow_id, "unit_test", cat,
                post_out[-300:],
                True, input_tokens, output_tokens,
            ), diag
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(wt_dir)],
                cwd=repo_dir,
                capture_output=True,
                text=True,
            )
            shutil.rmtree(tmp_root, ignore_errors=True)

    @staticmethod
    def _fail_result(
        task_id: str,
        workflow_id: str,
        stage: str,
        category: str,
        message: str,
        compile_passed: bool,
        input_tokens: int,
        output_tokens: int,
    ) -> EvaluationResult:
        return EvaluationResult(
            task_id=task_id,
            workflow_id=workflow_id,
            resolved=False,
            test_summary=TestSummary(
                compile_passed=compile_passed,
                unit_tests_passed=0,
                unit_tests_failed=1,
                regression_passed=False,
            ),
            token_usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
            failure_evidence=[
                FailureEvidence(
                    evidence_id=f"ev_{task_id}_{category}",
                    stage=stage,
                    category=category,
                    message=message,
                )
            ],
        )
