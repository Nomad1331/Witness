from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest

from witness.ast_extract import ExtractionError, extract_regex, extract_regex_from_file
from witness.errors import WitnessError


REPO_ROOT = Path(__file__).resolve().parents[1]


def run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "witness", *arguments],
        cwd=REPO_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


class SourceCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(prefix="witness_ast_")
        self.addCleanup(self._temporary.cleanup)
        self.directory = Path(self._temporary.name)
        self._counter = 0

    def write(self, source: str) -> Path:
        self._counter += 1
        path = self.directory / f"sample_{self._counter}.py"
        path.write_text(textwrap.dedent(source).lstrip("\n"), encoding="utf-8")
        return path

    def spec(self, path: Path, function: str) -> str:
        return f"{path}:{function}"

    def extract(self, source: str, function: str):
        return extract_regex(self.spec(self.write(source), function))

    def assertExtractionError(self, source: str, function: str, code: str) -> ExtractionError:
        path = self.write(source)
        with self.assertRaises(ExtractionError) as caught:
            extract_regex(self.spec(path, function))
        error = caught.exception
        self.assertIsInstance(error, WitnessError)
        self.assertEqual(error.code, code)
        self.assertEqual(error.function, function)
        self.assertEqual(error.path, str(path))
        self.assertTrue(error.message)
        return error


class ExtractionTests(SourceCase):
    SOURCE = """
        import re

        def old(s):
            return re.fullmatch(r"a.b", s)

        def compiled(s):
            return re.compile(r"[a-z]+").fullmatch(s)

        def adjacent(s):
            return re.compile(r"a" r"b")

        def keyword_match(s):
            return re.match(pattern=r"a+", string=s)

        async def async_full(s):
            return re.fullmatch(r"x+", s)
    """

    def test_recognises_compile_fullmatch_and_match(self):
        path = self.write(self.SOURCE)
        full = extract_regex(self.spec(path, "old"))
        self.assertEqual(full.call, "fullmatch")
        self.assertEqual(full.literal, "a.b")
        # KNOWN-BAD: passing the literal through unchanged would let '.' match newline.
        self.assertEqual(full.pattern, r"a[^\n]b")
        self.assertNotEqual(full.pattern, full.literal)
        self.assertEqual(full.flags, ())
        self.assertEqual(full.flag_value, 0)
        self.assertFalse(full.is_bytes)
        self.assertEqual(full.path, str(path))
        self.assertEqual(full.function, "old")

        compiled = extract_regex(self.spec(path, "compiled"))
        self.assertEqual(compiled.call, "compile")
        self.assertEqual(compiled.pattern, r"[a-z]+")
        adjacent = extract_regex(self.spec(path, "adjacent"))
        self.assertEqual(adjacent.pattern, "ab")
        keyword = extract_regex(self.spec(path, "keyword_match"))
        self.assertEqual(keyword.call, "match")
        self.assertEqual(keyword.pattern, r"a+")
        routine = extract_regex(self.spec(path, "async_full"))
        self.assertEqual(routine.call, "fullmatch")
        self.assertEqual(routine.pattern, "x+")

    def test_import_aliases_and_flag_aliases(self):
        source = """
            import re as rx
            from re import compile as c, fullmatch as fm, match as m
            from re import DOTALL as D, ASCII as A, ASCII as AsciiLetters
            from re import RegexFlag as RF

            def alias_compile(s):
                return c(r"\\d+", AsciiLetters)

            def alias_full(s):
                return fm(r".", s, D | A)

            def alias_match(s):
                return m(pattern=r"\\w+", string=s, flags=A)

            def module_alias(s):
                return rx.compile(r".", rx.S | rx.A)

            def regex_flag(s):
                return rx.compile(r".", rx.RegexFlag.DOTALL)

            def imported_regex_flag(s):
                return rx.compile(r".", RF.ASCII)
        """
        path = self.write(source)
        compile_result = extract_regex(self.spec(path, "alias_compile"))
        self.assertEqual(compile_result.call, "compile")
        self.assertEqual(compile_result.pattern, r"\d+")
        self.assertEqual(compile_result.flags, ("ASCII",))
        full_result = extract_regex(self.spec(path, "alias_full"))
        self.assertEqual(full_result.flags, ("DOTALL", "ASCII"))
        self.assertEqual(full_result.pattern, ".")
        match_result = extract_regex(self.spec(path, "alias_match"))
        self.assertEqual(match_result.pattern, r"\w+")
        self.assertEqual(match_result.flags, ("ASCII",))
        alias_result = extract_regex(self.spec(path, "module_alias"))
        self.assertEqual(alias_result.flags, ("DOTALL", "ASCII"))
        self.assertEqual(
            extract_regex(self.spec(path, "regex_flag")).flags, ("DOTALL",)
        )
        self.assertEqual(
            extract_regex(self.spec(path, "imported_regex_flag")).flags, ("ASCII",)
        )

    def test_only_the_target_function_is_analysed(self):
        source = """
            import re

            def target(s):
                return re.fullmatch(r"x+", s)

            def unrelated(s, flag):
                if flag:
                    return re.fullmatch(r"y" if s else r"z", s, re.IGNORECASE)
                return re.compile(dynamic_pattern)

            class Holder:
                def target(self, s):
                    return re.fullmatch(r"not this", s)
        """
        result = self.extract(source, "target")
        self.assertEqual(result.pattern, "x+")
        self.assertEqual(result.function, "target")

    def test_nested_scopes_are_not_searched(self):
        nested_only = """
            import re

            def outer(s):
                def inner(value):
                    return re.fullmatch(r"\\d+", value)
                return inner(s)
        """
        error = self.assertExtractionError(nested_only, "outer", "NO_REGEX_CALL")
        self.assertIn("outer", error.message)
        with_lambda = """
            import re

            def outer(s):
                helper = lambda value: re.match(r"\\d+", value)
                return re.fullmatch(r"[a-z]+", s)
        """
        self.assertEqual(self.extract(with_lambda, "outer").pattern, "[a-z]+")


class FlagAndPatternSemanticsTests(SourceCase):
    def test_dotall_keeps_dot_and_default_excludes_newline(self):
        source = """
            import re

            def default(s):
                return re.fullmatch(r".", s)

            def dotall_positional(s):
                return re.fullmatch(r".", s, re.DOTALL)

            def dotall_keyword(s):
                return re.compile(r".", flags=re.DOTALL)

            def combined(s):
                return re.compile(r".+", re.DOTALL | re.ASCII)

            def short_names(s):
                return re.compile(r".", re.S | re.A)

            def integer_bits(s):
                return re.compile(r".+", 16 | 256)

            def zero_int(s):
                return re.compile(r"a", 0)

            def noflag(s):
                return re.compile(r"a", re.NOFLAG)
        """
        path = self.write(source)
        default = extract_regex(self.spec(path, "default"))
        self.assertEqual(default.pattern, r"[^\n]")
        self.assertEqual(default.flags, ())
        positional = extract_regex(self.spec(path, "dotall_positional"))
        self.assertEqual(positional.pattern, ".")
        self.assertEqual(positional.flags, ("DOTALL",))
        self.assertEqual(positional.flag_value, 16)
        keyword = extract_regex(self.spec(path, "dotall_keyword"))
        self.assertEqual(keyword.pattern, ".")
        self.assertEqual(keyword.flags, ("DOTALL",))
        combined = extract_regex(self.spec(path, "combined"))
        self.assertEqual(combined.pattern, ".+")
        self.assertEqual(combined.flags, ("DOTALL", "ASCII"))
        self.assertEqual(combined.flag_value, 16 | 256)
        self.assertEqual(extract_regex(self.spec(path, "short_names")).flags, ("DOTALL", "ASCII"))
        self.assertEqual(extract_regex(self.spec(path, "integer_bits")).pattern, ".+")
        self.assertEqual(extract_regex(self.spec(path, "zero_int")).flags, ())
        self.assertEqual(extract_regex(self.spec(path, "noflag")).flags, ())

    def test_dot_rewrite_respects_escapes_and_character_classes(self):
        cases = {
            "plain": (r"[.a]\.a.", r"[.a]\.a[^\n]"),
            "double_backslash": (r"\\..", r"\\[^\n][^\n]"),
            "escaped_dot": (r"a\.b", r"a\.b"),
            "negated": (r"[^.]x.", r"[^.]x[^\n]"),
            "caret_and_bracket": (r"[^].]x.", r"[^].]x[^\n]"),
            "first_bracket_literal": (r"[[]x.", r"[[]x[^\n]"),
            "bracket_first_close": (r"[]a.]", r"[]a.]"),
            "grouped": (r"(?:.|\.)+", r"(?:[^\n]|\.)+"),
            "dotall": (r"[.a].", r"[.a]."),
        }
        lines = ["import re", ""]
        for name, (literal, _expected) in cases.items():
            flags = ", re.DOTALL" if name == "dotall" else ""
            lines.append(f"def {name}(s):")
            lines.append(f"    return re.fullmatch(r'{literal}', s{flags})")
            lines.append("")
        path = self.write("\n".join(lines))
        for name, (_literal, expected) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(extract_regex(self.spec(path, name)).pattern, expected)

    def test_ascii_shorthand_semantics_and_bytes_patterns(self):
        source = """
            import re

            def ascii_all(s):
                return re.fullmatch(r"\\d\\D\\w\\W\\s\\S", s, re.ASCII)

            def bytes_default(s):
                return re.fullmatch(rb"\\w+.", s)

            def bytes_dotall(s):
                return re.fullmatch(rb"a.b", s, re.DOTALL)

            def bytes_ascii(s):
                return re.compile(rb"\\d+", re.ASCII)
        """
        path = self.write(source)
        ascii_result = extract_regex(self.spec(path, "ascii_all"))
        self.assertEqual(ascii_result.pattern, r"\d\D\w\W\s\S")
        self.assertEqual(ascii_result.flags, ("ASCII",))
        bytes_default = extract_regex(self.spec(path, "bytes_default"))
        self.assertTrue(bytes_default.is_bytes)
        self.assertEqual(bytes_default.pattern, r"\w+[^\n]")
        self.assertEqual(bytes_default.flags, ())
        bytes_dotall = extract_regex(self.spec(path, "bytes_dotall"))
        self.assertEqual(bytes_dotall.pattern, "a.b")
        self.assertEqual(bytes_dotall.flags, ("DOTALL",))
        self.assertEqual(extract_regex(self.spec(path, "bytes_ascii")).pattern, r"\d+")

    def test_inline_flags_are_tracked_without_mangling_dot_regions(self):
        source = """
            import re

            def global_s(s):
                return re.fullmatch(r"(?s)a.b", s)

            def global_is(s):
                return re.fullmatch(r"(?is)a.b", s)

            def repeated_global(s):
                return re.fullmatch(r"(?i)(?s).", s)

            def scoped_s(s):
                return re.fullmatch(r"a(?s:.)b", s)

            def scoped_s_with_dotall(s):
                return re.fullmatch(r"a(?s:.)b", s, re.DOTALL)

            def scoped_disable(s):
                return re.fullmatch(r"(?-s:.)", s, re.DOTALL)

            def nested_regions(s):
                return re.fullmatch(r"(?s:.(?-s:.))", s)

            def scoped_s_disable_i(s):
                return re.fullmatch(r"(?s-i:.)", s)

            def ordinary_group(s):
                return re.fullmatch(r"(?:a(.))", s)

            def inline_ignorecase(s):
                return re.fullmatch(r"(?i)abc.", s)
        """
        path = self.write(source)
        expected = {
            "global_s": "(?s)a.b",
            "global_is": "(?is)a.b",
            "repeated_global": "(?i)(?s).",
            "scoped_s": "a(?s:.)b",
            "scoped_s_with_dotall": "a(?s:.)b",
            "scoped_disable": r"(?-s:[^\n])",
            "nested_regions": r"(?s:.(?-s:[^\n]))",
            "scoped_s_disable_i": "(?s-i:.)",
            "ordinary_group": r"(?:a([^\n]))",
            "inline_ignorecase": r"(?i)abc[^\n]",
        }
        for name, wanted in expected.items():
            with self.subTest(function=name):
                self.assertEqual(extract_regex(self.spec(path, name)).pattern, wanted)

    def test_unicode_str_shorthands_without_ascii_fail_loudly(self):
        for shorthand in ("d", "D", "w", "W", "s", "S"):
            with self.subTest(shorthand=shorthand):
                source = f'''
                    import re
                    def f(s):
                        return re.fullmatch(r"\\{shorthand}+", s)
                '''
                error = self.assertExtractionError(source, "f", "UNSUPPORTED_UNICODE")
                self.assertIn("re.ASCII", error.message)

    def test_raw_non_ascii_and_non_string_patterns_fail_typed(self):
        for literal, code in (
            ('"é"', "UNSUPPORTED_PATTERN"),
            ('b"\\xff"', "UNSUPPORTED_PATTERN"),
            ("123", "UNSUPPORTED_PATTERN"),
        ):
            with self.subTest(literal=literal):
                source = f"""
                    import re
                    def f(s):
                        return re.compile({literal})
                """
                self.assertExtractionError(source, "f", code)


class ExtractionErrorTests(SourceCase):
    def test_unsupported_static_flags_are_typed_and_loud(self):
        names = [
            "IGNORECASE", "I", "LOCALE", "L", "MULTILINE", "M",
            "UNICODE", "U", "VERBOSE", "X", "TEMPLATE", "T", "DEBUG",
        ]
        lines = ["import re", ""]
        for name in names:
            lines += [f"def flag_{name}(s):", f"    return re.compile(r'a', re.{name})", ""]
        path = self.write("\n".join(lines))
        for name in names:
            with self.subTest(flag=name):
                with self.assertRaises(ExtractionError) as caught:
                    extract_regex(self.spec(path, f"flag_{name}"))
                self.assertEqual(caught.exception.code, "UNSUPPORTED_FLAG")
                self.assertIn(f"re.{name}", caught.exception.message)
                self.assertIn("only re.DOTALL and re.ASCII", caught.exception.message)

    def test_unsupported_imported_combined_and_numeric_flags(self):
        source = """
            import re
            from re import IGNORECASE as bad

            def combined(s):
                return re.compile(r"a", re.DOTALL | re.MULTILINE)

            def imported(s):
                return re.compile(r"a", bad)

            def numeric(s):
                return re.compile(r"a", 2)

            def boolean(s):
                return re.compile(r"a", flags=True)
        """
        path = self.write(source)
        for name in ("combined", "imported", "numeric", "boolean"):
            with self.subTest(function=name):
                with self.assertRaises(ExtractionError) as caught:
                    extract_regex(self.spec(path, name))
                self.assertEqual(caught.exception.code, "UNSUPPORTED_FLAG")
        self.assertIn("re.MULTILINE", str(self._error(path, "combined")))
        self.assertIn("unsupported regex flag bits 2", str(self._error(path, "numeric")))

    def _error(self, path: Path, function: str) -> ExtractionError:
        with self.assertRaises(ExtractionError) as caught:
            extract_regex(self.spec(path, function))
        return caught.exception

    def test_dynamic_flag_expressions_are_dynamic_branching(self):
        source = """
            import re
            MODE = re.DOTALL

            def variable(s):
                return re.compile(r"a", MODE)

            def conditional(s, flag):
                return re.compile(r"a", re.DOTALL if flag else 0)

            def called(s):
                return re.compile(r"a", getattr(re, "DOTALL"))

            def constructor(s):
                return re.compile(r"a", re.RegexFlag(16))
        """
        path = self.write(source)
        for name in ("variable", "conditional", "called", "constructor"):
            with self.subTest(function=name):
                error = self._error(path, name)
                self.assertEqual(error.code, "DYNAMIC_BRANCHING")
                self.assertIn("dynamic", error.message)

    def test_dynamic_or_branching_pattern_selection_is_rejected(self):
        source = """
            import re
            SUFFIX = "b"

            def variable(s):
                pattern = r"a"
                return re.fullmatch(pattern, s)

            def conditional(s, flag):
                return re.compile(r"a" if flag else r"b")

            def interpolated(s):
                return re.compile(f"{SUFFIX}+")

            def concatenated(s):
                return re.compile(r"a" + SUFFIX)

            def branches(s, flag):
                if flag:
                    return re.fullmatch(r"a", s)
                return re.fullmatch(r"b", s)

            def same_literal_twice(s, flag):
                if flag:
                    return re.fullmatch(r"a", s)
                return re.fullmatch(r"a", s)

            def starred(s, args):
                return re.compile(*args)

            def double_starred(s, options):
                return re.compile(**options)
        """
        path = self.write(source)
        for name in (
            "variable", "conditional", "interpolated", "concatenated",
            "branches", "same_literal_twice", "starred", "double_starred",
        ):
            with self.subTest(function=name):
                error = self._error(path, name)
                self.assertEqual(error.code, "DYNAMIC_BRANCHING")
                self.assertTrue("dynamic" in error.message or "branching" in error.message)
        branches = self._error(path, "branches")
        self.assertIn("2 regex calls", branches.message)
        self.assertIn("branching", branches.message)

    def test_missing_or_unrecognised_calls_are_not_guessed(self):
        source = """
            import re

            def empty(s):
                return s

            def search_only(s):
                return re.search(r"a", s)

            def not_regex_module(s):
                return other.compile(r"a")

            def helper_only(s):
                return helper(s)
        """
        path = self.write(source)
        for name in ("empty", "search_only", "not_regex_module", "helper_only"):
            with self.subTest(function=name):
                error = self._error(path, name)
                self.assertEqual(error.code, "NO_REGEX_CALL")

    def test_source_level_errors(self):
        with self.assertRaises(ExtractionError) as missing_file:
            extract_regex(str(self.directory / "absent.py") + ":f")
        self.assertEqual(missing_file.exception.code, "SOURCE_UNREADABLE")

        syntax = self.write("def broken(:\n    pass\n")
        with self.assertRaises(ExtractionError) as syntax_error:
            extract_regex(self.spec(syntax, "broken"))
        self.assertEqual(syntax_error.exception.code, "SOURCE_SYNTAX")

        duplicate = self.write("import re\ndef f(s): return re.fullmatch(r'a', s)\ndef f(s): return re.fullmatch(r'b', s)\n")
        with self.assertRaises(ExtractionError) as duplicate_error:
            extract_regex(self.spec(duplicate, "f"))
        self.assertEqual(duplicate_error.exception.code, "AMBIGUOUS_FUNCTION")

        method = self.write("import re\nclass C:\n    def f(self, s): return re.fullmatch(r'a', s)\n")
        with self.assertRaises(ExtractionError) as missing_function:
            extract_regex(self.spec(method, "f"))
        self.assertEqual(missing_function.exception.code, "FUNCTION_NOT_FOUND")
        self.assertIn("no top-level function", missing_function.exception.message)

        for spec in ("no_colon", ":f", "a.py:", "a.py:not-an-identifier"):
            with self.subTest(spec=spec):
                with self.assertRaises(ExtractionError) as bad_spec:
                    extract_regex(spec)
                self.assertEqual(bad_spec.exception.code, "INVALID_SPEC")

    def test_windows_drive_letter_is_not_treated_as_separator(self):
        # The last colon separates PATH and FUNCTION, so drive letters survive.
        path = self.write("import re\ndef f(s): return re.compile(r'a+')\n")
        if len(str(path)) > 2 and str(path)[1] == ":":
            result = extract_regex(f"{path}:f")
            self.assertEqual(result.function, "f")
            self.assertEqual(result.pattern, "a+")

    def test_read_only_extraction_never_executes_the_source(self):
        marker = self.directory / "must_not_exist.txt"
        literal_marker = marker.as_posix()
        source = f'''
            import pathlib
            import re

            pathlib.Path(r"{literal_marker}").write_text("executed", encoding="utf-8")
            raise SystemExit(99)

            def f(s):
                return re.fullmatch(r"a+", s)
        '''
        path = self.write(source)
        before = path.read_bytes()
        result = extract_regex(self.spec(path, "f"))
        self.assertEqual(result.pattern, "a+")
        self.assertFalse(marker.exists())
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.directory / "__pycache__").exists())


class CliFromPythonTests(SourceCase):
    SOURCE = """
        import re

        def eq_old(s):
            return re.fullmatch(r"a+", s)

        def eq_new(s):
            return re.match(r"a+", s)

        def diff_old(s):
            return re.fullmatch(r"a+", s)

        def diff_new(s):
            return re.match(r"aa+", s)

        def dot_old(s):
            return re.fullmatch(r"a.b", s)

        def dot_new(s):
            return re.fullmatch(r"a[^\\n]b", s)

        def dotall_old(s):
            return re.fullmatch(r"a.b", s, re.DOTALL)

        def ascii_old(s):
            return re.fullmatch(r"\\w+", s, re.ASCII)

        def ascii_new(s):
            return re.fullmatch(r"[A-Za-z0-9_]+", s)

        def unicode_old(s):
            return re.fullmatch(r"\\w+", s)

        def narrowing_old(s):
            return re.fullmatch(r"[a-z]+", s)

        def narrowing_new(s):
            return re.fullmatch(r"[a-z]{2,}", s)

        def widening_old(s):
            return re.fullmatch(r"[a-z]{2,}", s)

        def widening_new(s):
            return re.fullmatch(r"[a-z]+", s)

        def newline_old(s):
            return re.fullmatch(r"\\n+", s)

        def newline_new(s):
            return re.fullmatch(r"\\n{2,}", s)

        def bad_flag_old(s):
            return re.fullmatch(r"abc", s, re.IGNORECASE)

        def branch_old(s, flag):
            if flag:
                return re.fullmatch(r"a", s)
            return re.fullmatch(r"b", s)

        def missing_regex(s):
            return s

        def inline_s_old(s):
            return re.fullmatch(r"a(?s:.)b", s)

        def inline_s_new(s):
            return re.fullmatch(r"a.b", s, re.DOTALL)

        def inline_i_old(s):
            return re.fullmatch(r"(?i)abc", s)

        def inline_i_new(s):
            return re.fullmatch(r"[aA][bB][cC]", s)

        def inline_disable_old(s):
            return re.fullmatch(r"(?-s:.)", s, re.DOTALL)

        def inline_disable_new(s):
            return re.fullmatch(r"[^\\n]", s)

        def inline_global_old(s):
            return re.fullmatch(r"(?s)a.b", s)

        def inline_global_new(s):
            return re.fullmatch(r"a.b", s, re.DOTALL)
    """

    def setUp(self) -> None:
        super().setUp()
        self.source = self.write(self.SOURCE)

    def spec(self, function: str) -> str:
        return f"{self.source}:{function}"

    def from_python(self, old: str, new: str, *options: str):
        return run_cli("--from-python", self.spec(old), self.spec(new), *options)

    def test_equivalent_and_different_exit_codes_match_plain_cli(self):
        equivalent = self.from_python("eq_old", "eq_new")
        self.assertEqual(equivalent.returncode, 0)
        self.assertEqual(equivalent.stderr, "")
        self.assertIn("EQUIVALENT", equivalent.stdout)
        self.assertIn("exactly the same byte strings", equivalent.stdout)

        different = self.from_python("diff_old", "diff_new")
        self.assertEqual(different.returncode, 1)
        self.assertEqual(different.stderr, "")
        self.assertIn("DIFFERENT", different.stdout)
        self.assertIn("Shortest witness: b'a' (1 byte)", different.stdout)
        self.assertIn("Hex: 61", different.stdout)
        self.assertIn("Accepted by: pattern 1 only", different.stdout)

    def test_options_may_appear_before_or_after_from_python(self):
        after = self.from_python("diff_old", "diff_new", "--json")
        before = run_cli("--json", "--from-python", self.spec("diff_old"), self.spec("diff_new"))
        self.assertEqual(after.returncode, 1)
        self.assertEqual(before.returncode, 1)
        self.assertEqual(json.loads(after.stdout), json.loads(before.stdout))
        self.assertEqual(json.loads(after.stdout)["status"], "DIFFERENT")
        self.assertEqual(json.loads(after.stdout)["witness"]["repr"], "b'a'")

    def test_dotall_and_ascii_flags_change_the_compared_language(self):
        # Without DOTALL, '.' excludes newline, so old is EQUIVALENT to the written [^\n].
        default = self.from_python("dot_old", "dot_new")
        self.assertEqual(default.returncode, 0)
        self.assertIn("EQUIVALENT", default.stdout)

        with_dotall = self.from_python("dotall_old", "dot_new", "--json")
        self.assertEqual(with_dotall.returncode, 1)
        payload = json.loads(with_dotall.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["witness"]["repr"], "b'a\\nb'")
        self.assertEqual(payload["witness"]["length"], 3)
        self.assertEqual(payload["witness"]["accepted_by"], "first")

        ascii_result = self.from_python("ascii_old", "ascii_new")
        self.assertEqual(ascii_result.returncode, 0)
        self.assertIn("EQUIVALENT", ascii_result.stdout)

    def test_extracted_inline_groups_reach_the_inline_flag_parser(self):
        cases = (
            ("inline_s_old", "inline_s_new"),
            ("inline_i_old", "inline_i_new"),
            ("inline_disable_old", "inline_disable_new"),
            ("inline_global_old", "inline_global_new"),
        )
        for old, new in cases:
            with self.subTest(old=old, new=new):
                result = self.from_python(old, new, "--json")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)["status"], "EQUIVALENT")

    def test_printable_and_within_scopes_reach_extracted_comparison(self):
        printable = self.from_python("dotall_old", "dot_new", "--printable", "--json")
        self.assertEqual(printable.returncode, 1)
        payload = json.loads(printable.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["witness"]["repr"], "b'a\\nb'")
        self.assertEqual(payload["scope"]["kind"], "printable")
        self.assertEqual(payload["scope"]["status"], "NONE")

        within = self.from_python("dotall_old", "dot_new", "--within", "a.b", "--json")
        self.assertEqual(within.returncode, 1)
        payload = json.loads(within.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["scope"]["kind"], "within")
        self.assertEqual(payload["scope"]["pattern"], "a.b")
        self.assertEqual(payload["scope"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["witness"]["repr"], "b'a\\nb'")
        self.assertEqual(payload["scope"]["witness"]["accepted_by"], "first")

        plain = self.from_python("dotall_old", "dot_new", "--printable")
        self.assertEqual(plain.returncode, 1)
        self.assertIn("Scope: printable ASCII 0x20-0x7E", plain.stdout)
        self.assertIn("No distinguishing input exists inside this scope", plain.stdout)

    def test_extraction_errors_exit_two_on_stderr_or_typed_json(self):
        cases = (
            ("bad_flag_old", "eq_old", "UNSUPPORTED_FLAG", "re.IGNORECASE"),
            ("branch_old", "eq_old", "DYNAMIC_BRANCHING", "branching"),
            ("missing_regex", "eq_old", "NO_REGEX_CALL", "re.compile"),
            ("unicode_old", "ascii_new", "UNSUPPORTED_UNICODE", "re.ASCII"),
        )
        for old, new, code, needle in cases:
            with self.subTest(code=code):
                plain = self.from_python(old, new)
                self.assertEqual(plain.returncode, 2)
                self.assertEqual(plain.stdout, "")
                self.assertIn(code, plain.stderr)
                self.assertIn("from --from-python", plain.stderr)
                self.assertIn(needle, plain.stderr)
                machine = self.from_python(old, new, "--json")
                self.assertEqual(machine.returncode, 2)
                self.assertEqual(machine.stderr, "")
                payload = json.loads(machine.stdout)
                self.assertEqual(payload["status"], code)
                self.assertEqual(payload["side"], "first")
                self.assertEqual(payload["source"], self.spec(old))
                self.assertEqual(payload["function"], old)
                self.assertTrue(payload["message"])

    def test_error_on_new_side_is_reported_as_second(self):
        result = self.from_python("eq_old", "bad_flag_old", "--json")
        self.assertEqual(result.returncode, 2)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "UNSUPPORTED_FLAG")
        self.assertEqual(payload["side"], "second")
        self.assertEqual(payload["function"], "bad_flag_old")

    def test_move_contract_flags_use_existing_contract_decisions(self):
        narrowing = self.from_python("narrowing_old", "narrowing_new", "--allow-narrowing", "--json")
        self.assertEqual(narrowing.returncode, 0)
        payload = json.loads(narrowing.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["old"], "[a-z]+")
        self.assertEqual(payload["new"], "[a-z]{2,}")
        self.assertEqual(
            payload["policy"], {"allow_narrowing": True, "allow_widening": False}
        )
        self.assertEqual(payload["violations"], [])
        self.assertEqual(payload["directions"]["first_only"]["status"], "FOUND")
        self.assertEqual(payload["directions"]["first_only"]["witness"]["repr"], "b'a'")
        self.assertEqual(payload["directions"]["second_only"]["status"], "NONE")

        blocked = self.from_python("narrowing_old", "narrowing_new", "--allow-widening")
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("Decision: BLOCKED", blocked.stdout)
        self.assertIn("OLD_ONLY: b'a' (1 byte) NOT ALLOWED", blocked.stdout)
        self.assertIn("Violation: UNEXPECTED_NARROWING", blocked.stdout)
        self.assertEqual(blocked.stderr, "")

        widening = self.from_python("widening_old", "widening_new", "--allow-widening", "--json")
        self.assertEqual(widening.returncode, 0)
        payload = json.loads(widening.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["directions"]["second_only"]["witness"]["repr"], "b'a'")
        wrong_policy = self.from_python("widening_old", "widening_new", "--allow-narrowing", "--json")
        self.assertEqual(wrong_policy.returncode, 1)
        payload = json.loads(wrong_policy.stdout)
        self.assertEqual(payload["decision"], "BLOCKED")
        self.assertEqual(payload["violations"], ["UNEXPECTED_WIDENING"])

    def test_contract_domain_comes_from_within_or_printable(self):
        outside = self.from_python("narrowing_old", "narrowing_new", "--allow-widening", "--json")
        self.assertEqual(outside.returncode, 1)
        self.assertEqual(json.loads(outside.stdout)["decision"], "BLOCKED")

        inside = self.from_python(
            "narrowing_old", "narrowing_new", "--allow-widening", "--within", "aa+", "--json"
        )
        self.assertEqual(inside.returncode, 0)
        payload = json.loads(inside.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["domain"], "aa+")
        self.assertEqual(payload["directions"]["first_only"]["status"], "NONE")
        self.assertEqual(payload["directions"]["second_only"]["status"], "NONE")
        self.assertEqual(payload["violations"], [])

        newline = self.from_python(
            "newline_old", "newline_new", "--allow-narrowing", "--printable", "--json"
        )
        self.assertEqual(newline.returncode, 0)
        payload = json.loads(newline.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["domain"], "[\\x20-\\x7e]*")
        self.assertEqual(payload["directions"]["first_only"]["status"], "NONE")

        scoped_out = self.from_python(
            "newline_old", "newline_new", "--allow-narrowing", "--within", "[\\n]+", "--json"
        )
        self.assertEqual(scoped_out.returncode, 0)
        payload = json.loads(scoped_out.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["directions"]["first_only"]["witness"]["repr"], "b'\\n'")


class CliContractCompatibilityTests(SourceCase):
    def test_plain_positional_cli_is_unchanged(self):
        equivalent = run_cli("a|b", "[ab]")
        self.assertEqual(equivalent.returncode, 0)
        self.assertIn("EQUIVALENT", equivalent.stdout)
        different = run_cli("ab|cd", "a(b|c)d")
        self.assertEqual(different.returncode, 1)
        self.assertIn("Shortest witness: b'ab' (2 bytes)", different.stdout)
        json_result = run_cli("a+", "a*", "--json")
        self.assertEqual(json_result.returncode, 1)
        self.assertEqual(json.loads(json_result.stdout)["status"], "DIFFERENT")
        unsupported = run_cli("a*?", "a*")
        self.assertEqual(unsupported.returncode, 2)
        self.assertIn("UNSUPPORTED in pattern 1", unsupported.stderr)

    def test_usage_errors_and_conflicting_operands_exit_two(self):
        for arguments in (
            (),
            ("a",),
            ("--from-python",),
            ("--from-python", "old.py:f"),
            ("--from-python", "old.py:f", "new.py:g", "a"),
            ("--from-python", "old.py:f", "new.py:g", "a", "b"),
        ):
            with self.subTest(arguments=arguments):
                result = run_cli(*arguments)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage:", result.stderr)

    def test_help_documents_the_new_surface(self):
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        for text in ("--from-python", "re.DOTALL", "re.ASCII", "--allow-narrowing", "--allow-widening"):
            self.assertIn(text, result.stdout)

    def test_positional_contract_policy_mode(self):
        pass_result = run_cli("aa+", "a+", "--allow-widening", "--json")
        self.assertEqual(pass_result.returncode, 0)
        payload = json.loads(pass_result.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["old"], "aa+")
        self.assertEqual(payload["new"], "a+")
        self.assertEqual(payload["directions"]["second_only"]["witness"]["repr"], "b'a'")
        blocked = run_cli("aa+", "a+", "--allow-narrowing")
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("Decision: BLOCKED", blocked.stdout)
        self.assertIn("Violation: UNEXPECTED_WIDENING", blocked.stdout)

        equivalent = run_cli("a|b", "[ab]", "--allow-narrowing", "--json")
        self.assertEqual(equivalent.returncode, 0)
        payload = json.loads(equivalent.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["directions"]["first_only"]["status"], "NONE")
        self.assertEqual(payload["directions"]["second_only"]["status"], "NONE")

    def test_contract_policy_invalid_undecided_and_scope_errors(self):
        invalid_pattern = run_cli("a{", "a", "--allow-narrowing", "--json")
        self.assertEqual(invalid_pattern.returncode, 2)
        payload = json.loads(invalid_pattern.stdout)
        self.assertEqual(payload["decision"], "INVALID")
        self.assertIn("old pattern INVALID", payload["error"])

        invalid_scope = run_cli("a", "a", "--allow-narrowing", "--within", "a{", "--json")
        self.assertEqual(invalid_scope.returncode, 2)
        payload = json.loads(invalid_scope.stdout)
        self.assertEqual(payload["decision"], "INVALID")
        self.assertIn("domain pattern INVALID", payload["error"])

        plain_invalid = run_cli("a{", "a", "--allow-narrowing")
        self.assertEqual(plain_invalid.returncode, 2)
        self.assertEqual(plain_invalid.stdout, "")
        self.assertIn("CONTRACT ERROR:", plain_invalid.stderr)

        limits = (
            "(a|b)*a[ab]{4}", "(a|b)*a[ab]{5}", "--allow-narrowing",
            "--max-product-states", "5", "--max-dfa-states", "5", "--json",
        )
        undecided = run_cli(*limits)
        self.assertEqual(undecided.returncode, 3)
        payload = json.loads(undecided.stdout)
        self.assertEqual(payload["decision"], "UNDECIDED")


if __name__ == "__main__":
    unittest.main()
