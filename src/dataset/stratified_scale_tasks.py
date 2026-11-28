"""第七步扩充规模基准：新增 24 道跨仓库三层难度真题（requests/sqlfluff/astropy 各 +8），构建 64 题分层训练(40)与闭卷泛化(24)基准。"""
from __future__ import annotations

EXTENDED_STRATIFIED_24_SPECS_RAW: list[dict] = [{'task_id': 'requests__f2p_dotted_netmask',
  'layer': 'L1_single',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py', '-k', 'test_dotted_netmask'],
  'bug_patch': '--- a/src/requests/utils.py\n'
               '+++ b/src/requests/utils.py\n'
               '@@ -745,7 +745,7 @@\n'
               ' \n'
               '     :rtype: str\n'
               '     """\n'
               '-    bits = 0xFFFFFFFF ^ (1 << 32 - mask) - 1\n'
               '+    bits = 0xFFFFFFFF ^ (1 << 31 - mask) - 1\n'
               '     return socket.inet_ntoa(struct.pack(">I", bits))\n'
               ' \n'
               ' \n',
  'anchor_hint': 'dotted_netmask',
  'problem_statement': 'Subnet conversion regression in `requests.utils.dotted_netmask`: converting CIDR '
                       'prefix lengths such as `/8`, `/24`, and `/25` produces shifted IPv4 netmasks (e.g. '
                       '`255.128.0.0` or `255.255.255.128` off by one bit) due to an incorrect bit-shift '
                       'width.'},
 {'task_id': 'requests__f2p_guess_json_utf',
  'layer': 'L1_single',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py', '-k', 'TestGuessJSONUTF'],
  'bug_patch': '--- a/src/requests/utils.py\n'
               '+++ b/src/requests/utils.py\n'
               '@@ -1024,9 +1024,9 @@\n'
               '         return "utf-8"\n'
               '     if nullcount == 2:\n'
               '         if sample[::2] == _null2:  # 1st and 3rd are null\n'
               '+            return "utf-16-le"\n'
               '+        if sample[1::2] == _null2:  # 2nd and 4th are null\n'
               '             return "utf-16-be"\n'
               '-        if sample[1::2] == _null2:  # 2nd and 4th are null\n'
               '-            return "utf-16-le"\n'
               '         # Did not detect 2 valid UTF-16 ascii-range characters\n'
               '     if nullcount == 3:\n'
               '         if sample[:3] == _null3:\n',
  'anchor_hint': 'guess_json_utf',
  'problem_statement': 'UTF-16 endianness misdetection in `requests.utils.guess_json_utf`: BOM-less JSON '
                       'byte streams encoded in `utf-16-be` and `utf-16-le` return swapped codec names when '
                       'inspecting alternating null bytes in the 4-byte sample.'},
 {'task_id': 'requests__f2p_dispatch_hook',
  'layer': 'L1_single',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/hooks.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_hooks.py', '-k', 'test_hooks'],
  'bug_patch': '--- a/src/requests/hooks.py\n'
               '+++ b/src/requests/hooks.py\n'
               '@@ -43,6 +43,6 @@\n'
               '             hook_list = [hook_list]\n'
               '         for hook in hook_list:\n'
               '             _hook_data = hook(hook_data, **kwargs)\n'
               '-            if _hook_data is not None:\n'
               '+            if _hook_data is None:\n'
               '                 hook_data = _hook_data\n'
               '     return hook_data\n',
  'anchor_hint': 'dispatch_hook',
  'problem_statement': 'Response hook chaining bug in `requests.hooks.dispatch_hook`: when a registered hook '
                       'callable returns a transformed value, `hook_data` is not updated, whereas hooks '
                       'returning `None` clobber `hook_data`.'},
 {'task_id': 'requests__f2p_uri_requote_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py',
                  '-k',
                  'test_unquote_unreserved or test_requote_uri_with_unquoted_percents'],
  'bug_patch': '--- a/src/requests/utils.py\n'
               '+++ b/src/requests/utils.py\n'
               '@@ -693,7 +693,7 @@\n'
               '                 raise InvalidURL(f"Invalid percent-escape sequence: \'{h}\'")\n'
               ' \n'
               '             if c in UNRESERVED_SET:\n'
               '-                parts[i] = c + parts[i][2:]\n'
               '+                parts[i] = c + parts[i][1:]\n'
               '             else:\n'
               '                 parts[i] = f"%{parts[i]}"\n'
               '         else:\n'
               '@@ -720,7 +720,7 @@\n'
               "         # We couldn't unquote the given URI, so let's try quoting it, but\n"
               "         # there may be unquoted '%'s in the URI. We need to make sure they're\n"
               '         # properly quoted so they do not cause issues elsewhere.\n'
               '-        return quote(uri, safe=safe_without_percent)\n'
               '+        return quote(uri, safe=safe_with_percent)\n'
               ' \n'
               ' \n'
               ' def address_in_network(ip: str, net: str) -> bool:\n',
  'anchor_hint': 'requote_uri',
  'problem_statement': 'Coupled URI percent-encoding bugs in `src/requests/utils.py` across '
                       '`unquote_unreserved` and `requote_uri`: (1) decoding an unreserved escape such as '
                       '`%300` leaves a trailing hex character duplicated (`000` instead of `00`), and (2) '
                       'when `unquote_unreserved` raises `InvalidURL` on stray percent signs like '
                       '`%ppicture`, `requote_uri` fails to escape `%` into `%25` in its fallback `quote` '
                       'call.'},
 {'task_id': 'requests__f2p_cidr_network_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/utils.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_utils.py', '-k', 'TestIsValidCIDR or TestAddressInNetwork'],
  'bug_patch': '--- a/src/requests/utils.py\n'
               '+++ b/src/requests/utils.py\n'
               '@@ -735,7 +735,7 @@\n'
               '     netaddr, bits = net.split("/")\n'
               '     netmask = struct.unpack("=L", socket.inet_aton(dotted_netmask(int(bits))))[0]\n'
               '     network = struct.unpack("=L", socket.inet_aton(netaddr))[0] & netmask\n'
               '-    return (ipaddr & netmask) == (network & netmask)\n'
               '+    return (ipaddr | netmask) == (network | netmask)\n'
               ' \n'
               ' \n'
               ' def dotted_netmask(mask: int) -> str:\n'
               '@@ -772,7 +772,7 @@\n'
               '         except ValueError:\n'
               '             return False\n'
               ' \n'
               '-        if mask < 1 or mask > 32:\n'
               '+        if mask < 1 and mask > 32:\n'
               '             return False\n'
               ' \n'
               '         try:\n',
  'anchor_hint': 'is_ipv4_address',
  'problem_statement': 'Coupled CIDR validation and subnet membership defects in `src/requests/utils.py`: '
                       '`address_in_network` miscomputes masked IPv4 subnet comparison so out-of-subnet '
                       'addresses match, while `is_valid_cidr` fails to reject out-of-range prefix masks '
                       'such as `/128` or `/-1` due to a broken boolean range guard.'},
 {'task_id': 'requests__f2p_morsel_cookie_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/cookies.py',
  'extra_relpaths': (),
  'pytest_args': ['tests/test_requests.py', '-k', 'TestMorselToCookieExpires or TestMorselToCookieMaxAge'],
  'bug_patch': '--- a/src/requests/cookies.py\n'
               '+++ b/src/requests/cookies.py\n'
               '@@ -513,7 +513,7 @@\n'
               '         "rfc2109": False,\n'
               '     }\n'
               ' \n'
               '-    badargs = set(kwargs) - set(result)\n'
               '+    badargs = set(result) - set(kwargs)\n'
               '     if badargs:\n'
               '         raise TypeError(\n'
               '             f"create_cookie() got unexpected keyword arguments: {list(badargs)}"\n'
               '@@ -536,7 +536,7 @@\n'
               '         try:\n'
               '             expires = int(time.time() + int(morsel["max-age"]))\n'
               '         except ValueError:\n'
               '-            raise TypeError(f"max-age: {morsel[\'max-age\']} must be integer")\n'
               '+            expires = None\n'
               '     elif morsel["expires"]:\n'
               '         time_template = "%a, %d-%b-%Y %H:%M:%S GMT"\n'
               '         expires = calendar.timegm(time.strptime(morsel["expires"], time_template))\n',
  'anchor_hint': 'morsel_to_cookie',
  'problem_statement': 'Coupled cookie construction bugs in `src/requests/cookies.py` spanning '
                       '`create_cookie` and `morsel_to_cookie`: unexpected-kwarg checking in `create_cookie` '
                       'subtracts sets in the wrong direction when optional fields are omitted, and '
                       '`morsel_to_cookie` swallows non-integer `max-age` values instead of raising '
                       '`TypeError`.'},
 {'task_id': 'requests__f2p_status_lookup_chain',
  'layer': 'L3_multifile',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/status_codes.py',
  'extra_relpaths': ('src/requests/structures.py',),
  'pytest_args': ['tests/test_structures.py',
                  'tests/test_requests.py',
                  '-k',
                  'TestLookupDict or test_status_code_425'],
  'bug_patch': '--- a/src/requests/status_codes.py\n'
               '+++ b/src/requests/status_codes.py\n'
               '@@ -111,7 +111,7 @@\n'
               '         for title in titles:\n'
               '             setattr(codes, title, code)\n'
               '             if not title.startswith(("\\\\", "/")):\n'
               '-                setattr(codes, title.upper(), code)\n'
               '+                setattr(codes, title.title(), code)\n'
               ' \n'
               '     def doc(code: int) -> str:\n'
               '         names = ", ".join(f"``{n}``" for n in _codes[code])\n'
               '--- a/src/requests/structures.py\n'
               '+++ b/src/requests/structures.py\n'
               '@@ -127,4 +127,4 @@\n'
               '     def get(self, key: str, default: _D | _VT) -> _D | _VT: ...\n'
               ' \n'
               '     def get(self, key: str, default: _D | None = None) -> _VT | _D | None:\n'
               '-        return self.__dict__.get(key, default)\n'
               '+        return self.__dict__.get(key, None)\n',
  'anchor_hint': '_init',
  'problem_statement': 'Cross-module status lookup failure across `src/requests/status_codes.py` and '
                       '`src/requests/structures.py`: `status_codes._init` fails to register uppercase '
                       'status aliases (e.g. `TOO_EARLY`, `UNORDERED_COLLECTION`) on `requests.codes`, and '
                       '`LookupDict.get(key, default)` ignores the caller-supplied `default` fallback when a '
                       'key is absent.'},
 {'task_id': 'requests__f2p_prepare_url_ascii_chain',
  'layer': 'L3_multifile',
  'repo_name': 'requests',
  'target_relpath': 'src/requests/models.py',
  'extra_relpaths': ('src/requests/_internal_utils.py',),
  'pytest_args': ['tests/test_requests.py', '-k', 'test_preparing_url or test_preparing_bad_url'],
  'bug_patch': '--- a/src/requests/models.py\n'
               '+++ b/src/requests/models.py\n'
               '@@ -530,7 +530,7 @@\n'
               '                 host = self._get_idna_encoded_host(host)\n'
               '             except UnicodeError:\n'
               '                 raise InvalidURL("URL has an invalid label.")\n'
               '-        elif host.startswith(("*", ".")):\n'
               '+        elif host.startswith("."):\n'
               '             raise InvalidURL("URL has an invalid label.")\n'
               ' \n'
               '         # Carefully reconstruct the network location\n'
               '--- a/src/requests/_internal_utils.py\n'
               '+++ b/src/requests/_internal_utils.py\n'
               '@@ -46,6 +46,6 @@\n'
               '     assert isinstance(u_string, str)\n'
               '     try:\n'
               '         u_string.encode("ascii")\n'
               '+        return False\n'
               '+    except UnicodeEncodeError:\n'
               '         return True\n'
               '-    except UnicodeEncodeError:\n'
               '-        return False\n',
  'anchor_hint': 'def prepare_url',
  'problem_statement': 'Cross-module URL host validation and IDNA preparation bug spanning '
                       '`src/requests/models.py` (`PreparedRequest.prepare_url`) and '
                       '`src/requests/_internal_utils.py` (`unicode_is_ascii`): ASCII detection returns '
                       'inverted booleans for internationalized vs ASCII hostnames, and ASCII hosts starting '
                       'with a wildcard (`*`) bypass the invalid-label `InvalidURL` check.'},
 {'task_id': 'sqlfluff__f2p_split_comma_string',
  'layer': 'L1_single',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/helpers/string.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/helpers/string_test.py', '-k', 'split_comma_separated_string'],
  'bug_patch': '--- a/src/sqlfluff/core/helpers/string.py\n'
               '+++ b/src/sqlfluff/core/helpers/string.py\n'
               '@@ -85,7 +85,7 @@\n'
               ' def split_comma_separated_string(raw: Union[str, list[str]]) -> list[str]:\n'
               '     """Converts comma separated string to List, stripping whitespace."""\n'
               '     if isinstance(raw, str):\n'
               '-        return [s.strip() for s in raw.split(",") if s.strip()]\n'
               '+        return [s.strip() for s in raw.split(",")]\n'
               '     assert isinstance(raw, list)\n'
               '     return raw\n'
               ' \n',
  'anchor_hint': 'split_comma_separated_string',
  'problem_statement': 'Trailing comma bug in `sqlfluff.core.helpers.string.split_comma_separated_string`: '
                       'comma-delimited rule configuration strings with trailing commas or blank entries '
                       "(such as `'\\nAL01,\\nLT08,\\nAL07,'`) retain empty strings `''` in the returned "
                       'list.'},
 {'task_id': 'sqlfluff__f2p_nested_combine',
  'layer': 'L1_single',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/helpers/dict.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/helpers/dict_test.py', '-k', 'nested_combine'],
  'bug_patch': '--- a/src/sqlfluff/core/helpers/dict.py\n'
               '+++ b/src/sqlfluff/core/helpers/dict.py\n'
               '@@ -72,7 +72,7 @@\n'
               '                 # and dicts or lists within the value are also copied. This should\n'
               '                 # also protect in future in case more exotic objects get added to\n'
               '                 # the dict.\n'
               '-                r[k] = deepcopy(d[k])\n'
               '+                r[k] = d[k]\n'
               '     return r\n'
               ' \n'
               ' \n',
  'anchor_hint': 'nested_combine',
  'problem_statement': 'Shared mutable reference bug in `sqlfluff.core.helpers.dict.nested_combine`: '
                       'combining nested configuration dictionaries fails to deep-copy non-merged branches, '
                       'allowing subsequent mutations on inputs or outputs to leak across configurations.'},
 {'task_id': 'sqlfluff__f2p_toml_bom_error',
  'layer': 'L1_single',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/config/toml.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/config/loader_test.py',
                  '-k',
                  'load_toml_utf8_bom_hint or format_toml_parse_error'],
  'bug_patch': '--- a/src/sqlfluff/core/config/toml.py\n'
               '+++ b/src/sqlfluff/core/config/toml.py\n'
               '@@ -91,12 +91,12 @@\n'
               ' \n'
               '     location = ""\n'
               '     if line is not None and column is not None:\n'
               '-        location = f" at line {line}, column {column}"\n'
               '+        location = f" at line {line}"\n'
               '     elif line is not None:\n'
               '         location = f" at line {line}"\n'
               ' \n'
               '     hint = ""\n'
               '-    if raw_toml.startswith("\\ufeff"):\n'
               '+    if raw_toml.endswith("\\ufeff"):\n'
               '         hint = " pyproject.toml contains a UTF-8 BOM; save it as UTF-8 without BOM."\n'
               ' \n'
               '     return f"Failed to parse TOML config file {filepath}: {message}{location}.{hint}"\n',
  'anchor_hint': '_format_toml_parse_error',
  'problem_statement': 'TOML parse error formatting bug in '
                       '`sqlfluff.core.config.toml._format_toml_parse_error`: when `line` and `column` are '
                       'both known, the column number is omitted from the location string, and files '
                       'starting with a UTF-8 BOM (`\\ufeff`) miss the UTF-8 BOM remediation hint.'},
 {'task_id': 'sqlfluff__f2p_noqa_parse_filter_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/rules/noqa.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/rules/noqa_test.py',
                  '-k',
                  'test__linter__raises_malformed_noqa or test_parse_noqa or '
                  'test_linted_file_ignore_masked_violations'],
  'bug_patch': '--- a/src/sqlfluff/core/rules/noqa.py\n'
               '+++ b/src/sqlfluff/core/rules/noqa.py\n'
               '@@ -39,7 +39,7 @@\n'
               '             for v in violations\n'
               '             if (\n'
               '                 v.line_no == self.line_no\n'
               '-                and (self.rules is None or v.rule_code() in self.rules)\n'
               '+                and (self.rules is not None and v.rule_code() in self.rules)\n'
               '             )\n'
               '         ]\n'
               '         if matched_violations:\n'
               '@@ -101,12 +101,7 @@\n'
               '                         action = None\n'
               '                         rule_part = comment_remainder\n'
               '                         if rule_part in {"disable", "enable"}:\n'
               '-                            return SQLParseError(\n'
               '-                                "Malformed \'noqa\' section. "\n'
               '-                                "Expected \'noqa: enable=<rule>[,...] | all\' "\n'
               '-                                "or \'noqa: disable=<rule>[,...] | all",\n'
               '-                                line_no=line_no,\n'
               '-                            )\n'
               '+                            return None\n'
               '                     rules: Optional[tuple[str, ...]]\n'
               '                     rule_part_clean = rule_part.strip()\n'
               '                     if rule_part_clean.lower() != "all":\n',
  'anchor_hint': '_parse_noqa',
  'problem_statement': 'Coupled inline ignore defects in `src/sqlfluff/core/rules/noqa.py` across '
                       '`NoQaDirective._filter_violations_single_line` and `IgnoreMask._parse_noqa`: bare '
                       '`-- noqa` directives (`self.rules is None`) fail to suppress violations on the '
                       'target line, while malformed `-- noqa: disable` / `-- noqa: enable` directives '
                       'without `=` return `None` instead of `SQLParseError`.'},
 {'task_id': 'sqlfluff__f2p_toml_context_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/config/toml.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/config/loader_test.py',
                  '-k',
                  'test__config__load_toml or test__config__toml_nested_template_context'],
  'bug_patch': '--- a/src/sqlfluff/core/config/toml.py\n'
               '+++ b/src/sqlfluff/core/config/toml.py\n'
               '@@ -31,7 +31,7 @@\n'
               '     """Helper function to condense the rule section of a toml config."""\n'
               '     key, value = record\n'
               '     if len(key) > 2:\n'
               '-        key = (".".join(key[:-1]), key[-1])\n'
               '+        key = (".".join(key[1:-1]), key[-1])\n'
               '     return key, value\n'
               ' \n'
               ' \n'
               '@@ -62,7 +62,7 @@\n'
               '             ("templater", "python", "context"),\n'
               '             ("templater", "dbt", "context"),\n'
               '         ):\n'
               '-            return [_validate_value(item, path) for item in value]\n'
               '+            return [str(item) for item in value]\n'
               '         # Coerce ordinary list items to strings, as with ini configs.\n'
               '         return [str(item) for item in value]\n'
               '     if isinstance(value, (str, int, float, bool)) or value is None:\n',
  'anchor_hint': '_validate_value',
  'problem_statement': 'Coupled TOML normalization bugs in `src/sqlfluff/core/config/toml.py` spanning '
                       '`_condense_rule_record` and `_validate_value`: dotted rule table keys drop their '
                       'leading segment when condensed, and nested `templater.<name>.context` lists coerce '
                       'inner dicts/booleans/ints to strings instead of recursively normalizing with '
                       '`_validate_value`.'},
 {'task_id': 'sqlfluff__f2p_markers_position_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/parser/markers.py',
  'extra_relpaths': (),
  'pytest_args': ['test/core/parser/markers_test.py', '-k', 'infer_next_position or setting_position_raw'],
  'bug_patch': '--- a/src/sqlfluff/core/parser/markers.py\n'
               '+++ b/src/sqlfluff/core/parser/markers.py\n'
               '@@ -163,7 +163,7 @@\n'
               '     @property\n'
               '     def line_pos(self) -> int:\n'
               '         """Return the line position in the source."""\n'
               '-        return self.source_position()[1]\n'
               '+        return self.source_position()[0]\n'
               ' \n'
               '     def working_visual_column(self, tab_space_size: int = 4) -> int:\n'
               '         """Calculate visual column position accounting for tab expansion.\n'
               '@@ -251,7 +251,7 @@\n'
               '         split = raw.split("\\n")\n'
               '         return (\n'
               '             line_no + len(split) - 1,\n'
               '-            line_pos + len(raw) if len(split) == 1 else len(split[-1]) + 1,\n'
               '+            line_pos + len(raw) if len(split) == 1 else len(split[-1]),\n'
               '         )\n'
               ' \n'
               '     def with_working_position(self, line_no: int, line_pos: int) -> "PositionMarker":\n',
  'anchor_hint': 'to_source_string',
  'problem_statement': 'Coupled source coordinate bugs in `src/sqlfluff/core/parser/markers.py`: '
                       '`PositionMarker.line_pos` returns the line number index instead of the character '
                       'column from `source_position()`, and `PositionMarker.infer_next_position` returns a '
                       '0-indexed column instead of 1-indexed after newline splits.'},
 {'task_id': 'sqlfluff__f2p_toml_records_chain',
  'layer': 'L3_multifile',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/config/toml.py',
  'extra_relpaths': ('src/sqlfluff/core/helpers/dict.py',),
  'pytest_args': ['test/core/config/loader_test.py',
                  'test/core/helpers/dict_test.py',
                  '-k',
                  'toml_list_config or load_toml_non_table_rules or iter_records_from_nested_dict'],
  'bug_patch': '--- a/src/sqlfluff/core/config/toml.py\n'
               '+++ b/src/sqlfluff/core/config/toml.py\n'
               '@@ -119,7 +119,7 @@\n'
               '         raise SQLFluffUserError(\n'
               '             _format_toml_parse_error(filepath, raw_toml, err)\n'
               '         ) from None\n'
               '-    config_dict = _validate_structure(toml_dict.get("tool", {}).get("sqlfluff", {}))\n'
               '+    config_dict = _validate_structure(toml_dict.get("sqlfluff", {}))\n'
               ' \n'
               '     # NOTE: For the "rules" section of the sqlfluff config,\n'
               '     # rule names are often qualified with a dot ".". In the\n'
               '--- a/src/sqlfluff/core/helpers/dict.py\n'
               '+++ b/src/sqlfluff/core/helpers/dict.py\n'
               '@@ -178,7 +178,7 @@\n'
               '     for key, val in nested_dict.items():\n'
               '         if isinstance(val, dict):\n'
               '             for partial_key, sub_val in iter_records_from_nested_dict(val):\n'
               '-                yield (key,) + partial_key, sub_val\n'
               '+                yield partial_key + (key,), sub_val\n'
               '         else:\n'
               '             yield (key,), val\n'
               ' \n',
  'anchor_hint': 'load_toml_file_config',
  'problem_statement': 'Cross-module `pyproject.toml` config loading failure across '
                       '`src/sqlfluff/core/config/toml.py` (`load_toml_file_config`) and '
                       '`src/sqlfluff/core/helpers/dict.py` (`iter_records_from_nested_dict`): '
                       '`load_toml_file_config` reads top-level `sqlfluff` instead of `tool.sqlfluff`, and '
                       '`iter_records_from_nested_dict` yields reversed `(partial_key + (key,))` paths when '
                       'flattening nested dicts.'},
 {'task_id': 'sqlfluff__f2p_markers_slice_chain',
  'layer': 'L3_multifile',
  'repo_name': 'sqlfluff',
  'target_relpath': 'src/sqlfluff/core/errors.py',
  'extra_relpaths': ('src/sqlfluff/core/helpers/slice.py',),
  'pytest_args': ['test/core/errors_test.py', '-k', 'test__error_source_positions'],
  'bug_patch': '--- a/src/sqlfluff/core/errors.py\n'
               '+++ b/src/sqlfluff/core/errors.py\n'
               '@@ -29,10 +29,8 @@\n'
               ' \n'
               ' def _extract_position(segment: Optional["BaseSegment"]) -> dict[str, int]:\n'
               '     """Return the source span, including the source of templated segments."""\n'
               '-    if segment:\n'
               '-        position = segment.pos_marker\n'
               '-        assert position\n'
               '-        return position.to_source_dict()\n'
               '+    if segment is None:\n'
               '+        return {}\n'
               '     return {}\n'
               ' \n'
               ' \n'
               '--- a/src/sqlfluff/core/helpers/slice.py\n'
               '+++ b/src/sqlfluff/core/helpers/slice.py\n'
               '@@ -15,7 +15,7 @@\n'
               ' \n'
               ' def is_zero_slice(s: slice) -> bool:\n'
               '     """Return true if this is a zero slice."""\n'
               '-    is_zero: bool = s.stop == s.start\n'
               '+    is_zero: bool = s.stop != s.start\n'
               '     return is_zero\n'
               ' \n'
               ' \n',
  'anchor_hint': '_extract_position',
  'problem_statement': 'Cross-module diagnostic span serialization bug across `src/sqlfluff/core/errors.py` '
                       '(`_extract_position`) and `src/sqlfluff/core/helpers/slice.py` (`is_zero_slice`): '
                       '`_extract_position` returns `{}` even when a segment with `pos_marker` is present, '
                       'and `is_zero_slice(s)` inverts equality (`s.stop != s.start`) so point vs '
                       'multi-character source spans produce wrong `end_line_no` / `end_line_pos` '
                       'coordinates.'},
 {'task_id': 'astropy__f2p_diff_values_tol',
  'layer': 'L1_single',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/shapes.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_shapes.py',
                  '-k',
                  'test_unbroadcast'],
  'bug_patch': '--- a/astropy/utils/shapes.py\n'
               '+++ b/astropy/utils/shapes.py\n'
               '@@ -461,7 +461,7 @@\n'
               '         return array\n'
               ' \n'
               '     array = array[\n'
               '-        tuple((slice(0, 1) if stride == 0 else slice(None)) for stride in array.strides)\n'
               '+        tuple((slice(0, 1) if stride != 0 else slice(None)) for stride in array.strides)\n'
               '     ]\n'
               ' \n'
               '     # Remove leading ones, which are not needed in numpy broadcasting.\n',
  'anchor_hint': 'def unbroadcast',
  'problem_statement': 'Broadcast stride slicing bug in `astropy.utils.shapes.unbroadcast`: dimensions with '
                       '`stride == 0` are kept at full length while non-broadcast dimensions (`stride != 0`) '
                       'are truncated to `slice(0, 1)`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_unescape_all',
  'layer': 'L1_single',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/decorators.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_decorators.py',
                  '-k',
                  'test_format_doc'],
  'bug_patch': '--- a/astropy/utils/decorators.py\n'
               '+++ b/astropy/utils/decorators.py\n'
               '@@ -1239,10 +1239,8 @@\n'
               '     def set_docstring(obj):\n'
               '         if docstring is None:\n'
               '             # None means: use the objects __doc__\n'
               '+            obj.__doc__ = None\n'
               '             doc = obj.__doc__\n'
               "-            # Delete documentation in this case so we don't end up with\n"
               '-            # awkwardly self-inserted docs.\n'
               '-            obj.__doc__ = None\n'
               '         elif isinstance(docstring, str):\n'
               '             # String: use the string that was given\n'
               '             doc = docstring\n',
  'anchor_hint': 'def set_docstring',
  'problem_statement': 'Self-docstring formatting bug in `astropy.utils.decorators.format_doc`: when '
                       '`docstring is None`, `set_docstring` fails to read `obj.__doc__` before clearing it, '
                       'raising `ValueError` on `@format_doc(None, ...)`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_dtype_bytes_or_chars',
  'layer': 'L1_single',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/decorators.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_decorators.py',
                  '-k',
                  'test_sharedmethod_reuse_on_subclasses'],
  'bug_patch': '--- a/astropy/utils/decorators.py\n'
               '+++ b/astropy/utils/decorators.py\n'
               '@@ -1031,7 +1031,7 @@\n'
               ' \n'
               '             return self._make_method(func, objtype)\n'
               '         else:\n'
               '-            return self._make_method(self.__func__, obj)\n'
               '+            return self._make_method(self.__func__, objtype)\n'
               ' \n'
               '     @staticmethod\n'
               '     def _make_method(func, instance):\n',
  'anchor_hint': 'def _make_method',
  'problem_statement': 'Descriptor binding bug in `astropy.utils.decorators.sharedmethod.__get__`: accessing '
                       'a `@sharedmethod` on an instance binds the method to `objtype` instead of `obj`, '
                       'passing the class rather than the instance as `self`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_xml_check_id_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/shapes.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_shapes.py',
                  '-k',
                  'simplify_basic_index or TestSimplifyBasicIndex'],
  'bug_patch': '--- a/astropy/utils/shapes.py\n'
               '+++ b/astropy/utils/shapes.py\n'
               '@@ -526,7 +526,7 @@\n'
               '     for i, (slc, size) in enumerate(zip(new_index, shape)):\n'
               '         if isinstance(slc, slice):\n'
               '             if size is None:\n'
               '-                if slc.start is not None and slc.start < 0:\n'
               '+                if slc.start is not None and slc.start > 0:\n'
               '                     raise ValueError(\n'
               '                         f"Cannot use a negative slice start for dimension {i} "\n'
               '                         "since its size is not known"\n'
               '@@ -536,7 +536,7 @@\n'
               '                 # The following case is the only one where slice(*indices) does\n'
               "                 # not give the 'correct' answer because it will set stop to -1\n"
               '                 # which means the last element in the array.\n'
               '-                if indices[1] == -1:\n'
               '+                if indices[1] == -2:\n'
               '                     indices[1] = None\n'
               '                 new_index[i] = slice(*indices)\n'
               '         elif isinstance(slc, numbers.Integral):\n',
  'anchor_hint': 'def simplify_basic_index',
  'problem_statement': 'Coupled NumPy index normalization bugs in `astropy/utils/shapes.py` '
                       '(`simplify_basic_index`): (1) for dimensions of unknown size (`size is None`), '
                       'negative slice start indices fail to raise `ValueError`, and (2) negative-step '
                       'slices whose computed stop index is `-1` fail to normalize `indices[1]` to `None`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_where_not_allclose_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/decorators.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_decorators.py',
                  '-k',
                  'test_deprecated_argument_relaxed or test_deprecated_argument_remove'],
  'bug_patch': '--- a/astropy/utils/decorators.py\n'
               '+++ b/astropy/utils/decorators.py\n'
               '@@ -583,7 +583,7 @@\n'
               '                         if not pending[i]:\n'
               '                             # If both are given print a Warning if relax is\n'
               '                             # True or raise an Exception is relax is False.\n'
               '-                            if relax[i]:\n'
               '+                            if not relax[i]:\n'
               '                                 warnings.warn(\n'
               '                                     f\'"{old_name[i]}" and "{new_name[i]}" \'\n'
               '                                     "keywords were set. "\n'
               '@@ -603,7 +603,7 @@\n'
               '                         # If old argument has no replacement, cast it back.\n'
               '                         # https://github.com/astropy/astropy/issues/9914\n'
               '                         else:\n'
               '-                            kwargs[old_name[i]] = value\n'
               '+                            pass\n'
               ' \n'
               '                 # Deprecated keyword without replacement is given as\n'
               '                 # positional argument.\n',
  'anchor_hint': 'newarg_in_args =',
  'problem_statement': 'Coupled argument-handling bugs in `astropy/utils/decorators.py` '
                       '(`deprecated_renamed_argument`): (1) the `relax[i]` check is inverted when both old '
                       'and new arguments are passed (raising `TypeError` when `relax=True` instead of '
                       'warning), and (2) deprecated arguments without a replacement (`new_name[i] is None`) '
                       'are popped from `kwargs` without restoring `kwargs[old_name[i]] = value`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_find_current_module_coupled',
  'layer': 'L2_coupled',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/introspection.py',
  'extra_relpaths': (),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_introspection.py',
                  '-k',
                  'test_find_current_mod'],
  'bug_patch': '--- a/astropy/utils/introspection.py\n'
               '+++ b/astropy/utils/introspection.py\n'
               '@@ -255,7 +255,7 @@\n'
               '         while frm:\n'
               '             frmb = frm.f_back\n'
               '             modb = _get_module_from_frame(frmb)\n'
               '-            if modb not in diffmods:\n'
               '+            if modb in diffmods:\n'
               '                 return modb\n'
               '             frm = frmb\n'
               '     else:\n'
               '@@ -287,7 +287,7 @@\n'
               '         # looking up the module using the same means as inspect.getmodule\n'
               ' \n'
               '         if filename[-4:].lower() in (".pyc", ".pyo"):\n'
               '-            filename = filename[:-4] + ".py"\n'
               '+            filename = filename[:-3] + ".py"\n'
               '         filename = os.path.realpath(os.path.abspath(filename))\n'
               '         if filename in inspect.modulesbyfile:\n'
               '             return sys.modules.get(inspect.modulesbyfile[filename])\n',
  'anchor_hint': '_get_module_from_frame',
  'problem_statement': 'Coupled call-stack module introspection bugs in `astropy/utils/introspection.py` '
                       'spanning `find_current_module` and `_get_module_from_frame`: `finddiff` returns '
                       'early when `modb` is still inside `diffmods` instead of outside it, and '
                       '`.pyc`/`.pyo` bundle path normalization slices `[:-3]` instead of `[:-4]` before '
                       "appending `'.py'`.",
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_metadata_merge_dtype_chain',
  'layer': 'L3_multifile',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/decorators.py',
  'extra_relpaths': ('astropy/utils/codegen.py',),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_decorators.py',
                  '-k',
                  'test_deprecated_attribute or test_deprecated_class'],
  'bug_patch': '--- a/astropy/utils/decorators.py\n'
               '+++ b/astropy/utils/decorators.py\n'
               '@@ -307,7 +307,7 @@\n'
               '             def method(self):\n'
               '                 self.new_name = 24\n'
               '     """\n'
               '-    private_name = alternative or "_" + name\n'
               '+    private_name = "_" + name\n'
               ' \n'
               '     specific_deprecated = deprecated(\n'
               '         since,\n'
               '--- a/astropy/utils/codegen.py\n'
               '+++ b/astropy/utils/codegen.py\n'
               '@@ -88,7 +88,7 @@\n'
               '         default_var = f"_kwargs{idx}"\n'
               '         local_vars[default_var] = value\n'
               '         def_signature.append(f", {key}={default_var}")\n'
               '-        call_signature.append(f", {key}={key}")\n'
               '+        call_signature.append(f", {key}={default_var}")\n'
               ' \n'
               '     if varkwargs:\n'
               '         def_signature.append(f", **{varkwargs}")\n',
  'anchor_hint': 'private_name =',
  'problem_statement': 'Cross-module deprecation wrapper failure across `astropy/utils/decorators.py` '
                       '(`deprecated_attribute`) and `astropy/utils/codegen.py` '
                       '(`make_function_with_signature`): `deprecated_attribute` ignores explicit '
                       '`alternative` attribute names when computing `private_name`, while '
                       '`make_function_with_signature` binds keyword arguments in `call_signature` to '
                       '`_kwargs{idx}` defaults instead of forwarding `{key}={key}`.',
  'python_executable': '/home/eternity/miniconda3/bin/python'},
 {'task_id': 'astropy__f2p_xml_unescape_check_chain',
  'layer': 'L3_multifile',
  'repo_name': 'astropy',
  'target_relpath': 'astropy/utils/collections.py',
  'extra_relpaths': ('astropy/utils/introspection.py',),
  'pytest_args': ['-c',
                  '/dev/null',
                  '--noconftest',
                  'astropy/utils/tests/test_collections.py',
                  'astropy/utils/tests/test_introspection.py',
                  '-k',
                  'test_homogeneous_list or test_pkg_finder'],
  'bug_patch': '--- a/astropy/utils/collections.py\n'
               '+++ b/astropy/utils/collections.py\n'
               '@@ -45,7 +45,6 @@\n'
               '         return super().__setitem__(idx, value)\n'
               ' \n'
               '     def append(self, x):\n'
               '-        self._assert(x)\n'
               '         return super().append(x)\n'
               ' \n'
               '     def insert(self, i, x):\n'
               '--- a/astropy/utils/introspection.py\n'
               '+++ b/astropy/utils/introspection.py\n'
               '@@ -50,7 +50,7 @@\n'
               '     additional_parts = ".".join(additional_parts)\n'
               ' \n'
               '     if additional_parts:\n'
               '-        name = name + "." + additional_parts\n'
               '+        name = additional_parts\n'
               ' \n'
               '     parts = name.split(".")\n'
               ' \n',
  'anchor_hint': 'resolve_name',
  'problem_statement': 'Cross-module type-guard and symbol resolution defects across '
                       '`astropy/utils/collections.py` (`HomogeneousList.append`) and '
                       '`astropy/utils/introspection.py` (`resolve_name`): `HomogeneousList.append` omits '
                       '`self._assert(x)` before appending, and `resolve_name(name, *additional_parts)` '
                       'discards the leading `name` prefix when `additional_parts` are supplied.',
  'python_executable': '/home/eternity/miniconda3/bin/python'}]

EXTENDED_STRATIFIED_24_IDS: list[str] = ['requests__f2p_dotted_netmask',
 'requests__f2p_guess_json_utf',
 'requests__f2p_dispatch_hook',
 'requests__f2p_uri_requote_coupled',
 'requests__f2p_cidr_network_coupled',
 'requests__f2p_morsel_cookie_coupled',
 'requests__f2p_status_lookup_chain',
 'requests__f2p_prepare_url_ascii_chain',
 'sqlfluff__f2p_split_comma_string',
 'sqlfluff__f2p_nested_combine',
 'sqlfluff__f2p_toml_bom_error',
 'sqlfluff__f2p_noqa_parse_filter_coupled',
 'sqlfluff__f2p_toml_context_coupled',
 'sqlfluff__f2p_markers_position_coupled',
 'sqlfluff__f2p_toml_records_chain',
 'sqlfluff__f2p_markers_slice_chain',
 'astropy__f2p_diff_values_tol',
 'astropy__f2p_unescape_all',
 'astropy__f2p_dtype_bytes_or_chars',
 'astropy__f2p_xml_check_id_coupled',
 'astropy__f2p_where_not_allclose_coupled',
 'astropy__f2p_find_current_module_coupled',
 'astropy__f2p_metadata_merge_dtype_chain',
 'astropy__f2p_xml_unescape_check_chain']

STRATIFIED_TRAIN_40_IDS: list[str] = ['requests__f2p_dotted_netmask',
 'requests__f2p_uri_requote_coupled',
 'sqlfluff__f2p_split_comma_string',
 'sqlfluff__f2p_noqa_parse_filter_coupled',
 'astropy__f2p_diff_values_tol',
 'astropy__f2p_xml_check_id_coupled',
 'sympy__sympy-24909',
 'sympy__sympy-21847',
 'requests__f2p_super_len',
 'requests__f2p_dict_header_unquote',
 'requests__f2p_basic_auth_native_chain',
 'requests__f2p_guess_json_utf',
 'requests__f2p_dispatch_hook',
 'requests__f2p_cidr_network_coupled',
 'requests__f2p_status_lookup_chain',
 'sqlfluff__f2p_findall',
 'sqlfluff__f2p_file_helpers_coupled',
 'sqlfluff__f2p_ini_nested_config',
 'sqlfluff__f2p_nested_combine',
 'sqlfluff__f2p_toml_bom_error',
 'sqlfluff__f2p_toml_context_coupled',
 'sqlfluff__f2p_toml_records_chain',
 'astropy__f2p_minversion',
 'astropy__f2p_homogeneous_list',
 'astropy__f2p_state_context_coupled',
 'astropy__f2p_shapes_deprecated_chain',
 'astropy__f2p_where_not_allclose_coupled',
 'astropy__f2p_metadata_merge_dtype_chain',
 'sympy__f2p_is_palindromic',
 'sympy__f2p_flatten_levels',
 'sympy__f2p_iproduct_coupled',
 'sympy__f2p_digits_palindromic_chain',
 'sympy__sympy-24213',
 'sympy__sympy-24152',
 'sympy__sympy-24066',
 'sympy__sympy-23262',
 'sympy__sympy-22714',
 'sympy__sympy-22005',
 'sympy__sympy-21614',
 'sympy__sympy-21612']

STRATIFIED_HOLDOUT_24_IDS: list[str] = ['requests__f2p_encoding_headers',
 'requests__f2p_case_insensitive_dict',
 'requests__f2p_morsel_cookie_coupled',
 'requests__f2p_prepare_url_ascii_chain',
 'sqlfluff__f2p_dict_diff',
 'sqlfluff__f2p_slice_overlaps',
 'sqlfluff__f2p_markers_position_coupled',
 'sqlfluff__f2p_markers_slice_chain',
 'astropy__f2p_isinstancemethod',
 'astropy__f2p_unescape_all',
 'astropy__f2p_dtype_bytes_or_chars',
 'astropy__f2p_find_current_module_coupled',
 'astropy__f2p_xml_unescape_check_chain',
 'sympy__f2p_ordinal_teens',
 'sympy__sympy-24443',
 'sympy__sympy-23534',
 'sympy__sympy-23413',
 'sympy__sympy-23191',
 'sympy__sympy-23117',
 'sympy__sympy-22914',
 'sympy__sympy-22840',
 'sympy__sympy-21379',
 'sympy__sympy-21171',
 'sympy__sympy-20801']
