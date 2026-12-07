"""
src/ui/* 重构模块的单元测试。

覆盖：
  - ui.common       : derive_student_name / html_escape
  - ui.report       : split_sections / split_attachments / split_literature_block
                      / find_section / _core_summary
  - zotero_client   : build_collection_tree / flatten_collection_tree
  - config.prompt_config : save/load_llm_config / save/load_zotero_config

运行:
  .venv/bin/python -m unittest tests.test_modules -v
"""

import json
import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.clients.zotero_client import build_collection_tree, flatten_collection_tree
from src.config import prompt_config
from src.ui.common import derive_student_name, html_escape
from src.ui.report import (
    _core_summary,
    find_section,
    split_attachments,
    split_literature_block,
    split_sections,
)


class TestDeriveStudentName(unittest.TestCase):
    def test_strips_year_and_midterm(self):
        self.assertEqual(derive_student_name("2024张三中期汇报.pptx"), "张三")

    def test_strips_parenthesized_tail(self):
        self.assertEqual(derive_student_name("2024张三中期汇报(1).pptx"), "张三")

    def test_keeps_full_name(self):
        self.assertEqual(derive_student_name("李四学生中期汇报.pptx"), "李四")

    def test_unknown_fallback(self):
        self.assertEqual(derive_student_name(".pptx"), "未知学生")

    def test_preserves_spaces(self):
        # 4-digit year 只在文件名前缀被剥离；结尾年份保留
        self.assertEqual(derive_student_name("2024 Zhang San.pptx"), "Zhang San")
        self.assertEqual(derive_student_name("Zhang San中期汇报.pptx"), "Zhang San")


class TestHtmlEscape(unittest.TestCase):
    def test_escapes_all_special(self):
        out = html_escape('<a href="x">&"\'</a>')
        self.assertIn("&lt;a", out)
        self.assertIn("&gt;", out)
        self.assertIn("&amp;", out)
        self.assertIn("&quot;x&quot;", out)
        self.assertIn("&#39;", out)

    def test_passthrough_plain(self):
        self.assertEqual(html_escape("hello world"), "hello world")


class TestSplitSections(unittest.TestCase):
    def test_splits_h2(self):
        md = "前言行\n## A\nbodyA\n## B\nbodyB\n"
        result = split_sections(md)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], ("", "前言行"))
        self.assertEqual(result[1], ("A", "bodyA"))
        self.assertEqual(result[2], ("B", "bodyB"))

    def test_no_h2_returns_single(self):
        md = "just text"
        self.assertEqual(split_sections(md), [("", "just text")])


class TestSplitAttachments(unittest.TestCase):
    def test_separates_attachments(self):
        sections = [("A", "a"), ("附件一", "x"), ("B", "b"), ("附件二", "y")]
        main, atts = split_attachments(sections)
        self.assertEqual([t for t, _ in main], ["A", "B"])
        self.assertEqual([t for t, _ in atts], ["附件一", "附件二"])


class TestSplitLiteratureBlock(unittest.TestCase):
    MD = """研究方向：xxx
| 国际/国内代表工作 | 本工作 |
|---|---|
| Nature 2024 【学生自引】 | A |
| arxiv 2025 【系统检索获得】 | B |
文字段落：学生自引综述
"""

    def test_prelude_extracted(self):
        prelude, _, _, _ = split_literature_block(self.MD)
        self.assertIn("研究方向：xxx", prelude)
        self.assertNotIn("|", prelude)

    def test_student_rows_extracted(self):
        _, student, _, _ = split_literature_block(self.MD)
        self.assertIn("学生自引", student)
        self.assertIn("Nature 2024", student)
        self.assertNotIn("arxiv 2025", student)

    def test_system_rows_extracted(self):
        _, _, system_, _ = split_literature_block(self.MD)
        self.assertIn("系统检索", system_)
        self.assertIn("arxiv 2025", system_)
        self.assertNotIn("Nature 2024", system_)

    def test_mixed_table_only_student(self):
        md = """| A | B |
|---|---|
| row 【学生自引】 | x |
"""
        _, student, system_, other = split_literature_block(md)
        self.assertIn("学生自引", student)
        self.assertEqual(system_, "")
        self.assertEqual(other, "")

    def test_empty_input(self):
        prelude, student, system_, other = split_literature_block("")
        self.assertEqual((prelude, student, system_, other), ("", "", "", ""))


class TestFindSection(unittest.TestCase):
    def test_match(self):
        sections = [("一、对标文献", "x"), ("二、实验进展", "y")]
        title, body = find_section(sections, "对标文献")
        self.assertEqual(title, "一、对标文献")
        self.assertEqual(body, "x")

    def test_no_match(self):
        title, body = find_section([("一、xx", "x")], "不存在的关键词")
        self.assertIsNone(title)
        self.assertEqual(body, "")


class TestCoreSummary(unittest.TestCase):
    def test_literature_key(self):
        body = "研究方向\n| A | B |\n|---|---|\n| paper1 【学生自引】 | x |\n"
        out = _core_summary("对标 Nature", body)
        self.assertIn("研究方向概述", out)
        self.assertIn("学生自引", out)

    def test_progress_truncates_at_3_items(self):
        body = "\n".join([f"{i}. **work{i}**" for i in range(1, 6)])
        out = _core_summary("实验进展", body)
        # first 3 work items kept, items 4+ truncated
        self.assertIn("work3", out)
        self.assertNotIn("work4", out)

    def test_support_truncates_at_2_items(self):
        body = "\n".join([f"* **工作{i}** 支撑力度：中" for i in range(1, 5)])
        out = _core_summary("实质性支撑", body)
        self.assertIn("工作2", out)
        self.assertNotIn("工作3", out)

    def test_advice_drops_p3(self):
        body = "## 改进建议\n### P1\n1. 一\n### P2\n1. 二\n### P3\n1. 三\n"
        out = _core_summary("改进建议", body)
        self.assertIn("P1", out)
        self.assertIn("P2", out)
        self.assertNotIn("P3", out)


class TestCollectionTree(unittest.TestCase):
    def test_builds_nested_tree(self):
        cols = [
            {"key": "AA", "data": {"key": "AA", "name": "Root", "parentCollection": False}},
            {"key": "BB", "data": {"key": "BB", "name": "Child1", "parentCollection": "AA"}},
            {"key": "CC", "data": {"key": "CC", "name": "SubChild", "parentCollection": "BB"}},
            {"key": "DD", "data": {"key": "DD", "name": "Root2", "parentCollection": False}},
        ]
        roots = build_collection_tree(cols)
        self.assertEqual(len(roots), 2)
        root1 = next(r for r in roots if r["key"] == "AA")
        self.assertEqual(len(root1["children"]), 1)
        self.assertEqual(root1["children"][0]["key"], "BB")
        self.assertEqual(root1["children"][0]["children"][0]["key"], "CC")

    def test_flatten_indents_children(self):
        cols = [
            {"key": "AA", "data": {"key": "AA", "name": "Root", "parentCollection": False}},
            {"key": "BB", "data": {"key": "BB", "name": "Child", "parentCollection": "AA"}},
        ]
        flat = flatten_collection_tree(build_collection_tree(cols))
        labels = [label for label, _ in flat]
        self.assertEqual(len(labels), 2)
        self.assertFalse(labels[0].startswith(" "))
        self.assertTrue(labels[1].startswith("  "))  # 2-space indent

    def test_handles_dangling_parent(self):
        # parent key 不在列表中时，归为根
        cols = [
            {"key": "BB", "data": {"key": "BB", "name": "Orphan", "parentCollection": "ZZZ"}},
        ]
        roots = build_collection_tree(cols)
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["key"], "BB")

    def test_empty_input(self):
        self.assertEqual(build_collection_tree([]), [])
        self.assertEqual(flatten_collection_tree([]), [])


class TestConfigSaveLoad(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmpdir, "llm_config.json")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_roundtrip_llm(self):
        path = prompt_config.save_llm_config(
            {
                "base_url": "http://x",
                "api_key": "k",
                "model": "m",
                "timeout": 60,
                "max_tokens": 4096,
            },
            self.cfg,
        )
        self.assertTrue(os.path.exists(path))
        with open(self.cfg, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["llm"]["base_url"], "http://x")
        loaded = prompt_config.load_llm_config(self.cfg)
        self.assertEqual(loaded["api_key"], "k")

    def test_roundtrip_zotero(self):
        prompt_config.save_zotero_config(
            {
                "api_key": "k",
                "lib_type": "users",
                "lib_id": "1",
                "query": "RAG",
                "limit": 5,
                "collection_key": "ABC",
            },
            self.cfg,
        )
        with open(self.cfg, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["zotero"]["query"], "RAG")
        loaded = prompt_config.load_zotero_config(self.cfg)
        self.assertEqual(loaded["collection_key"], "ABC")

    def test_save_preserves_other_sections(self):
        # 先存 llm，再存 zotero，二者都在
        prompt_config.save_llm_config({"base_url": "u1"}, self.cfg)
        prompt_config.save_zotero_config({"api_key": "k1"}, self.cfg)
        with open(self.cfg, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["llm"]["base_url"], "u1")
        self.assertEqual(data["zotero"]["api_key"], "k1")

    def test_load_missing_returns_empty(self):
        self.assertEqual(prompt_config.load_llm_config(self.cfg), {})
        self.assertEqual(prompt_config.load_zotero_config(self.cfg), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
