#!/usr/bin/env python3
"""Unit tests for validate_real.py. Run: python3 -m unittest discover -s scripts -v"""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Union

sys.path.insert(0, str(Path(__file__).parent))
import validate_real as v  # noqa: E402

GOOD_BODY = (
    "\n".join(
        [
            "# Real",
            "real ship / real audit / where is the shit / 继承主模型 / UNKNOWN",
            "GO / CONDITIONAL / NO-GO / deny_unknown_fields / RPO/RTO",
            "cargo audit / if-else / git blame / 否决后必复审 / DONE / ISSUES / BLOCKED",
        ]
        + [f"- rule line {i}" for i in range(18)]
    )
    + "\n"
)

GOOD_DOC = (
    "---\n"
    "name: real\n"
    'description: "Strict mode. Use when invoked explicitly. Do not use for plain questions."\n'
    "---\n\n"
    + GOOD_BODY
)


def write_skill(tmp: str, content: Union[bytes, str], folder: str = "real") -> Path:
    d = Path(tmp) / folder
    d.mkdir(parents=True, exist_ok=True)
    p = d / "SKILL.md"
    if isinstance(content, bytes):
        p.write_bytes(content)
    else:
        p.write_text(content, encoding="utf-8")
    return p


class FrontmatterTests(unittest.TestCase):
    def test_crlf_and_bom_and_bare_cr(self):
        bom_crlf = "\ufeff" + GOOD_DOC.replace("\n", "\r\n")
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = v.validate_file(write_skill(tmp, bom_crlf.encode("utf-8")))
            self.assertEqual(fails, [])
        fm, body, err = v.parse_frontmatter(GOOD_DOC.replace("\n", "\r"))
        self.assertIsNone(err)
        self.assertEqual(fm["name"], "real")
        self.assertIn("real ship", body)

    def test_fake_closing_fence_rejected(self):
        _, _, err = v.parse_frontmatter("---\nname: real\n---foo\n---\nbody\n")
        self.assertIsNotNone(err)

    def test_comment_line_and_inline_comment_supported(self):
        doc = (
            "---\n"
            "# comment: not a key\n"
            "name: real # folder match\n"
            'description: "Use when asked. Do not use otherwise." # note\n'
            "---\nbody\n"
        )
        fm, _, err = v.parse_frontmatter(doc)
        self.assertIsNone(err)
        self.assertEqual(fm["name"], "real")
        self.assertEqual(fm["description"], "Use when asked. Do not use otherwise.")

    def test_single_quote_escape_supported(self):
        doc = "---\nname: real\ndescription: 'It''s ok. Use when asked. Do not use otherwise.' # trailing\n---\nbody\n"
        fm, _, err = v.parse_frontmatter(doc)
        self.assertIsNone(err)
        self.assertEqual(fm["description"], "It's ok. Use when asked. Do not use otherwise.")

    def test_block_scalars_rejected(self):
        for marker in (">-", ">", "|", "|-", "|+", ">+", "|2", ">-2"):
            doc = f"---\nname: real\nfoo: {marker}\n  text\n---\nbody\n"
            _, _, err = v.parse_frontmatter(doc)
            self.assertIn("block scalar", err or "", marker)

    def test_no_space_after_colon_rejected(self):
        _, _, err = v.parse_frontmatter("---\nname:real\n---\nbody\n")
        self.assertIsNotNone(err)

    def test_duplicate_key_rejected(self):
        _, _, err = v.parse_frontmatter("---\nname: real\nname: evil\n---\nbody\n")
        self.assertIn("duplicate key", err or "")

    def test_unclosed_and_escaped_quote_edge_cases(self):
        for raw in (
            '---\nname: real\ndescription: "unclosed\n---\nbody\n',
            '---\nname: real\ndescription: "a" and "b"\n---\nbody\n',
            '---\nname: real\ndescription: "Use when ok. Do not use x.\\"\n---\nbody\n',
            '---\nname: real\ndescription: "Use when a\\\\" Do not use b\n---\nbody\n',
        ):
            _, _, err = v.parse_frontmatter(raw)
            self.assertIsNotNone(err, raw)

    def test_double_backslash_before_escaped_quote_value(self):
        fm, _, err = v.parse_frontmatter('---\nname: real\ndescription: "a\\\\\\"b"\n---\nbody\n')
        self.assertIsNone(err)
        self.assertEqual(fm["description"], 'a\\"b')


class ValidationTests(unittest.TestCase):
    def test_real_skill_and_manifests_pass(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = v.main([])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertTrue(buf.getvalue().startswith("PASS  real ("), buf.getvalue())

    def test_manifest_version_mismatch_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in v.MANIFEST_FILES:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                ver = "9.9.9" if rel.endswith(".cursor-plugin/plugin.json") else "0.1.0"
                p.write_text(json.dumps({"name": "real", "version": ver}), encoding="utf-8")
            for rel in v.MARKETPLACE_FILES:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"name": "real", "plugins": [{"name": "real"}]}), encoding="utf-8")
            fails = v.check_manifests(root)
            self.assertTrue(any("versions differ" in f for f in fails))

    def test_cli_help_returns_zero(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = v.main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("Usage:", buf.getvalue())

    def test_symlink_dir_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = write_skill(tmp, GOOD_DOC, folder="real")
            evil_dir = Path(tmp) / "evil"
            evil_dir.mkdir()
            link = evil_dir / "SKILL.md"
            os.symlink(target, link)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = v.main([str(link)])
            self.assertEqual(code, 1)
            self.assertIn("!= folder 'evil'", buf.getvalue())

    def test_missing_file_invalid_utf8_and_nul_byte(self):
        fails, _, _ = v.validate_file(Path("/nonexistent/real/SKILL.md"))
        self.assertTrue(any("cannot read file" in f for f in fails))
        with tempfile.TemporaryDirectory() as tmp:
            p = write_skill(tmp, b"\xff\xfe\x00invalid")
            fails, _, _ = v.validate_file(p)
            self.assertTrue(any("cannot decode UTF-8" in f for f in fails))
            p2 = write_skill(tmp, GOOD_DOC + "\x00", folder="real2")
            fails, _, _ = v.validate_file(p2, expected_name="real")
            self.assertTrue(any("NUL" in f for f in fails))

    def test_oversized_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write_skill(tmp, "x" * (v.MAX_FILE_BYTES + 1))
            fails, _, _ = v.validate_file(p)
            self.assertTrue(any("exceeds limit" in f for f in fails))

    def test_description_boundaries(self):
        reject_cases = [
            ("Do not use when trivial.", "Use when"),
            ("Use when asked.", "Do not use"),
            ("Use when x # Do not use y", "Do not use"),
            ("Abuse when broken. Do not use otherwise.", "Use when"),
            ("Do not use for editing SKILL.md, or use when unsure.", "Use when"),
            ("Use when invoked. Do not use", "Do not use"),
            ("", "missing"),
            ("Use when x. Do not use y. " + "a" * v.MAX_DESC, "1024"),
        ]
        for desc, expect in reject_cases:
            doc = f"---\nname: real\ndescription: {desc}\n---\n\n{GOOD_BODY}"
            with tempfile.TemporaryDirectory() as tmp:
                fails, _, _ = v.validate_file(write_skill(tmp, doc))
                self.assertTrue(any(expect in f for f in fails), f"desc={desc!r} fails={fails}")

        allow_cases = [
            '"Strict. Do not use for typos. Use when explicitly invoked."',
            '"Do not use for typos，use when invoked."',
            '"Do not use for typos, use when invoked."',
            '"Do not use（仅简单问答），use when invoked."',
        ]
        for desc in allow_cases:
            doc = f"---\nname: real\ndescription: {desc}\n---\n\n{GOOD_BODY}"
            with tempfile.TemporaryDirectory() as tmp:
                fails, _, _ = v.validate_file(write_skill(tmp, doc))
                self.assertEqual(fails, [], f"desc={desc!r} fails={fails}")

    def test_comments_and_fences_strict_linear_and_commonmark_safe(self):
        base_fm = '---\nname: real\ndescription: "Use when asked. Do not use otherwise."\n---\n\n'
        with tempfile.TemporaryDirectory() as tmp:
            # Repeated unclosed comments must stay fast.
            t0 = time.monotonic()
            fails, _, _ = v.validate_file(write_skill(tmp, base_fm + ("<!--" * 4000) + "\n" + GOOD_BODY))
            self.assertLess(time.monotonic() - t0, 0.2)
            self.assertTrue(any("unclosed HTML comment" in f for f in fails))

            # Distinct-length unclosed backtick runs (1400..1) must stay linear (< 1s, previously 46.8s).
            desc_runs = " ".join("`" * k for k in range(1400, 0, -1))
            t0 = time.monotonic()
            cleaned, in_comment = v._strip_comments_inline_linear(desc_runs, False)
            elapsed = time.monotonic() - t0
            self.assertFalse(in_comment)
            self.assertEqual(cleaned, desc_runs)
            self.assertLess(elapsed, 1.0, f"backtick scan regressed: {elapsed:.3f}s")

            # Trailing comment on fence closer must NOT close the fence.
            for marker in ("```", "~~~"):
                doc = f"{base_fm}{marker}text\ncode\n{marker}<!-- spoof -->\n{GOOD_BODY}"
                fails, _, _ = v.validate_file(write_skill(tmp, doc))
                self.assertTrue(any("unclosed fenced code block" in f for f in fails), marker)

            # 4-space or tab indented fence must NOT close an open fence.
            for indent in ("    ", "\t"):
                doc = f"{base_fm}```text\ncode\n{indent}```\n{GOOD_BODY}"
                fails, _, _ = v.validate_file(write_skill(tmp, doc))
                self.assertTrue(any("unclosed fenced code block" in f for f in fails), repr(indent))

            valid_docs = [
                base_fm + "```html\n<!-- example unclosed\n```\n" + GOOD_BODY,
                base_fm + "Never write `<!--` without closing it.\n" + GOOD_BODY,
                base_fm + "<!-- note -->```text\n" + GOOD_BODY,
                base_fm + "<!-->\n" + GOOD_BODY,
                base_fm + "```\n<!--\n```\n-->\n" + GOOD_BODY,
                base_fm + "```foo`bar\n" + GOOD_BODY,
                base_fm + "    ```text\n" + GOOD_BODY,
                base_fm + "\t```text\n" + GOOD_BODY,
            ]
            for doc in valid_docs:
                fails, _, _ = v.validate_file(write_skill(tmp, doc))
                self.assertEqual(fails, [], f"unexpected fail for {doc[:80]!r}: {fails}")

    def test_banned_phrases_and_false_positives(self):
        base_fm = '---\nname: real\ndescription: "Use when asked. Do not use otherwise."\n---\n\n'
        with tempfile.TemporaryDirectory() as tmp:
            for sneaky in (
                "好<!-- x -->棒",
                'Model: <!-- -->"helium"',
                "prompt <!-- -->like xqc",
                'Model: \\"helium\\"',
                "Model: \\'helium\\'",
                "Model: helium",
                "Model: `helium`",
                "<!-- 好棒 -->",
                "好\u200b棒",
            ):
                fails, _, _ = v.validate_file(write_skill(tmp, GOOD_DOC + "\n" + sneaky + "\n"))
                self.assertTrue(any("banned phrase" in f for f in fails), f"missed {sneaky!r}: {fails}")

            for benign in ("偏好棒图展示趋势", "model: helium-based"):
                fails, _, _ = v.validate_file(write_skill(tmp, base_fm + benign + "\n" + GOOD_BODY))
                self.assertEqual(fails, [], f"false positive for {benign!r}: {fails}")

            fm_ban = (
                "---\nname: real\n"
                'description: "Use when ok. Do not use otherwise. Model: \\"helium\\""\n---\n\n'
                + GOOD_BODY
            )
            fails, _, _ = v.validate_file(write_skill(tmp, fm_ban))
            self.assertTrue(any("banned phrase" in f for f in fails))
            cross = (
                "---\nname: real\n"
                'description: "Use when x. Do not use y. <!--"\n---\n'
                'Model: "helium"\n-->\n' + GOOD_BODY
            )
            fails, _, _ = v.validate_file(write_skill(tmp, cross))
            self.assertTrue(any("banned phrase" in f for f in fails))

    def test_line_limits_and_padding_attacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_lines = GOOD_DOC.rstrip("\n").splitlines()
            exact_100 = "\n".join(base_lines + [""] * (100 - len(base_lines))) + "\n"
            fails, _, total = v.validate_file(write_skill(tmp, exact_100))
            self.assertEqual((fails, total), ([], 100))
            plus_blank_101 = exact_100 + "\n"
            fails, _, total = v.validate_file(write_skill(tmp, plus_blank_101))
            self.assertEqual(total, 101)
            self.assertTrue(any("exceeds hard limit" in f for f in fails))

            one_line = GOOD_BODY.replace("\n", "\u2028")
            doc_u2028 = (
                '---\nname: real\ndescription: "Use when asked. Do not use otherwise."\n---\n' + one_line
            )
            fails, _, _ = v.validate_file(write_skill(tmp, doc_u2028))
            self.assertTrue(any("below minimum" in f for f in fails))
            padded = (
                "---\nname: real\n"
                'description: "Use when asked. Do not use otherwise."\n'
                + "# pad\n" * 20
                + "---\n"
                "real ship real audit where is the shit 继承主模型 UNKNOWN GO / CONDITIONAL / NO-GO "
                "deny_unknown_fields RPO/RTO cargo audit if-else git blame 否决后必复审 DONE / ISSUES / BLOCKED\n"
            )
            fails, _, _ = v.validate_file(write_skill(tmp, padded))
            self.assertTrue(any("below minimum" in f for f in fails))

    def test_folder_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = v.validate_file(write_skill(tmp, GOOD_DOC, folder="other"))
            self.assertTrue(any("!= folder" in f for f in fails))


if __name__ == "__main__":
    unittest.main()
