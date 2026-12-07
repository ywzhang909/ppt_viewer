"""AppTest 测试套件 — streamlit_app.py

依据 Streamlit 官方 AppTest API（https://docs.streamlit.io/develop/api-reference/app-testing）
编写。覆盖：
  1. 初始加载（无文件）：标题 / 提示 / 运行按钮禁用
  2. 侧边栏控件：LLM / Zotero / Prompt / 文件上传 / 滑块 存在性
  3. Zotero 配置状态：填 Key 显示成功、空显示 info
  4. Prompt 上传：file_uploader 上传后显示"已上传"
  5. 文本文件上传：内容预览 + 学生姓名推导 + 运行按钮启用
  6. 全流程 E2E（mock LLM + mock Zotero）：点击运行 → tabs / metrics / 下载按钮 / 报告内容

运行:
  .venv/bin/python -m unittest tests.test_app -v
"""

import os
import sys
import unittest

# 确保项目根目录在 sys.path，使 streamlit_app 与 src 包可导入
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from streamlit.testing.v1 import AppTest

APP_FILE = os.path.join(PROJECT_ROOT, "streamlit_app.py")

# 一份含章节（## 标题）的合法报告，满足 generate_report 的 >500 字符 + 章节 + 来源标注校验
_BODY_ZH = "本课题围绕多模态大模型的检索增强展开研究，提出面向领域的轻量化方案。研究背景充分，创新点明确，具有理论与应用价值。"
FAKE_REPORT = (
    "# 中期汇报辩论分析报告\n\n"
    "## 一、研究概述与创新点\n" + (_BODY_ZH + "围绕研究目标、方法与初步成果展开说明。") * 3 + "\n\n"
    "## 二、对标 Nature 高水平论文分析\n"
    + "对标 Nature 论文，从方法与结果两个层面展开对比，得出差距与改进方向。围绕对标文献的实验设计与指标进行对比分析。"
    * 2
    + "\n\n"
    "## 三、四维 Rubric 评分\n"
    "| 维度 | 得分 | 等级 |\n|------|------|------|\n"
    "| 新颖性 | 4 | 良好 |\n| 可行性 | 4 | 良好 |\n"
    "| 可实验性 | 3 | 合格 |\n| 影响力 | 4 | 良好 |\n\n"
    "## 附件一：文献来源标注\n"
    "以下为本课题相关文献。\n"
    "1. [学生自引] 张三 论文A\n2. [系统检索] 检索文献B\n"
)


class FakeLLMClient:
    """确定性假 LLM 客户端：health_check 返回 True，chat 返回固定报告。

    构造签名与真实 LLMClient 对齐（base_url/api_key/model/max_tokens/temperature/timeout），
    使 get_client / _cached_health 在任意缓存状态与测试顺序下都能命中假实现。
    """

    def __init__(
        self,
        config_path=None,
        base_url=None,
        api_key=None,
        model=None,
        max_tokens=None,
        temperature=None,
        timeout=None,
    ):
        self.base_url = base_url or "http://fake"
        self.api_key = api_key or ""
        self.model = model or "fake"
        self.max_tokens = max_tokens or 8192
        self.temperature = temperature if temperature is not None else 0.7
        self.timeout = timeout or 30

    def health_check(self) -> bool:
        return True

    def chat(self, **kwargs):
        return {"content": FAKE_REPORT}

    def chat_stream(self, **kwargs):
        """流式：把整个报告一次性 yield（AppTest 不消费真流式）。"""
        yield FAKE_REPORT


class FakeZoteroClient:
    """确定性假 Zotero 客户端：search_items 返回 2 条条目，避免联网。"""

    def __init__(self, api_key, timeout=30):
        self.api_key = api_key
        self.get_user_id_called = False

    def get_user_id(self):
        self.get_user_id_called = True
        return 123456

    def search_items(
        self,
        library,
        library_id,
        query="",
        qmode="everything",
        item_type="",
        limit=25,
        start=0,
        collection="",
    ):
        items = [
            {
                "data": {
                    "itemType": "journalArticle",
                    "title": "Paper X",
                    "creators": [{"creatorType": "author", "firstName": "A", "lastName": "B"}],
                    "publicationTitle": "Nature",
                    "date": "2026",
                    "DOI": "10.1/x",
                }
            },
            {
                "data": {
                    "itemType": "journalArticle",
                    "title": "Paper Y",
                    "creators": [],
                    "publicationTitle": "Science",
                    "date": "2025",
                }
            },
        ]
        return items, len(items)


def _patch_sources():
    """patch 源码模块（而非导入 streamlit_app），使 AppTest 运行时拿到确定性假实现。

    streamlit_app 在每次 .run() 时重新 import 这些模块，因此 patch 源头即可生效，
    且避免了直接 import streamlit_app 触发的顶层副作用。
    """
    import src.clients.llm_client as _llm
    import src.clients.zotero_client as _zot

    _llm.LLMClient = FakeLLMClient
    _zot.ZoteroClient = FakeZoteroClient


def _new_app():
    """构建 AppTest 并 patch 源码，保证不联网、结果确定。已执行首次 run。"""
    _patch_sources()
    at = AppTest.from_file(APP_FILE, default_timeout=60)
    at.run()
    return at


# 模块级 patch：streamlit_app 每次 .run() 从 sys.modules 重新读取 LLMClient/ZoteroClient，
# 因此在模块导入时即替换为假实现，保证任何测试顺序/进程状态下都确定、不联网。
_patch_sources()


class TestAppInitial(unittest.TestCase):
    def test_boots_without_exception(self):
        at = AppTest.from_file(APP_FILE, default_timeout=60)
        at.run()
        self.assertEqual(len(at.exception), 0, msg=str(at.exception))

    def test_initial_load_no_file(self):
        at = AppTest.from_file(APP_FILE, default_timeout=60)
        at.run()
        # 主标题存在
        self.assertTrue(any("中期汇报辩论分析报告生成器" in t.value for t in at.title))
        # 无文件时显示引导 info
        self.assertTrue(any("请上传 PPT" in i.value for i in at.info))
        # 无文件时主区域尚未渲染（st.stop 触发），主区按钮不会出现
        run_btns = [b for b in at.button if "开始分析" in b.label]
        self.assertEqual(len(run_btns), 0)

    def test_start_button_visible_when_sample_loaded(self):
        at = AppTest.from_file(APP_FILE, default_timeout=60)
        # 注入示例模式以越过 st.stop()
        at.session_state["sample_loaded"] = True
        at.run()
        # 示例模式下开始分析按钮出现在主区域
        run_btns = [b for b in at.button if "开始分析" in b.label]
        self.assertEqual(len(run_btns), 1)
        # FakeLLMClient.health_check 返回 True（OK），所以按钮启用
        self.assertFalse(run_btns[0].disabled)

    def test_run_button_disabled_when_llm_unreachable(self):
        # 通过 monkey-patch 整个 _cached_health，让 ok 强制为 False
        import src.ui.llm as _ui_llm

        original = _ui_llm._cached_health

        def _down(base_url, api_key, model):
            return False

        _ui_llm._cached_health = _down
        try:
            at = AppTest.from_file(APP_FILE, default_timeout=60)
            at.session_state["sample_loaded"] = True
            at.run()
            run_btns = [b for b in at.button if "开始分析" in b.label]
            self.assertEqual(len(run_btns), 1)
            self.assertTrue(run_btns[0].disabled)
            self.assertTrue(any("LLM 不可达" in w.value for w in at.warning))
        finally:
            _ui_llm._cached_health = original


class TestSidebarWidgets(unittest.TestCase):
    def test_llm_zotero_prompt_file_widgets(self):
        at = AppTest.from_file(APP_FILE, default_timeout=60)
        at.run()

        # LLM 配置
        labels = [t.label for t in at.text_input]
        self.assertIn("Base URL", labels)
        self.assertIn("API Key", labels)
        self.assertIn("模型名称", labels)
        self.assertIn("Zotero API Key", labels)
        self.assertIn("文献库 ID", labels)
        self.assertIn("检索关键词（可选）", labels)

        # LLM number_input
        num_labels = [n.label for n in at.number_input]
        self.assertIn("超时 (秒)", num_labels)
        self.assertIn("最大 tokens", num_labels)

        # Zotero selectbox
        self.assertTrue(any(s.label == "文献库类型" for s in at.selectbox))

        # 滑块：Zotero 条数 + 温度（温度已并入 LLM 配置面板）
        slider_labels = [s.label for s in at.slider]
        self.assertIn("检索条数", slider_labels)
        self.assertIn("温度 (temperature)", slider_labels)
        # 「最大输出 tokens」已并入 LLM 配置面板（变为 number_input）
        self.assertNotIn("最大输出 tokens", slider_labels)

        # Prompt 下载按钮
        dl = [d for d in at.download_button]
        self.assertTrue(any("system_prompt.md" in d.label for d in dl))

        # Prompt file_uploader（3 个）
        up = [f for f in at.file_uploader]
        self.assertTrue(any("系统提示词" in f.label for f in up))

        # 主文件上传
        self.assertTrue(any("选择 PPT 或文本文件" in f.label for f in at.file_uploader))

        # LLM 健康状态：本地无 vLLM 时为 warning，可达时为 success；二者必居其一
        has_success = any("LLM 可达" in s.value for s in at.success)
        has_warning = any("LLM 不可达" in w.value for w in at.warning)
        self.assertTrue(has_success or has_warning)


class TestZoteroConfigState(unittest.TestCase):
    def test_zotero_key_set_shows_success(self):
        at = _new_app()
        # 通过 label 定位 Zotero API Key 输入框
        zi = next(t for t in at.text_input if t.label == "Zotero API Key")
        zi.set_value("dummy-key-123")
        at.run()
        self.assertTrue(any("Zotero 已配置" in s.value for s in at.success))

    def test_zotero_key_empty_shows_info(self):
        at = _new_app()
        # 清空之前测试可能写入的 session_state
        at.session_state["zotero_key"] = ""
        at.session_state["zotero_scan"] = {}
        at.session_state["zotero_lib_id"] = ""
        at.session_state["zotero_query"] = ""
        at.run()
        # zotero_key 输入框也会从 llm_config.json 读默认值；只要任一提示出现即可
        texts = [i.value for i in at.info] + [s.value for s in at.success]
        self.assertTrue(any(("未配置 Zotero" in t) or ("Zotero 已配置" in t) for t in texts))


class TestPromptUpload(unittest.TestCase):
    def test_prompt_file_upload_shows_uploaded_caption(self):
        at = _new_app()
        up = next(f for f in at.file_uploader if "系统提示词" in f.label)
        up.upload("system_prompt.md", b"# custom system prompt", "text/markdown")
        at.run()
        # 上传后出现 "已上传" caption
        self.assertTrue(any("已上传" in c.value for c in at.caption))


class TestFileUpload(unittest.TestCase):
    def test_upload_text_file(self):
        at = _new_app()
        fu = next(f for f in at.file_uploader if "选择 PPT 或文本文件" in f.label)
        content = "张三 2026 中期汇报\n研究内容：多模态大模型检索增强。\n" * 3
        fu.upload("2026张三中期汇报.txt", content.encode("utf-8"), "text/plain")
        at.run()

        # 无异常
        self.assertEqual(len(at.exception), 0)
        # 学生姓名推导（去除 2026 前缀与 中期汇报）
        self.assertTrue(any("张三" in w.value for w in at.markdown))
        # 内容预览 expander 出现
        self.assertTrue(any("已提取内容预览" in e.label for e in at.expander))
        # 运行按钮存在；本地 LLM 可达性决定 disabled，故仅断言其存在
        self.assertTrue(any("开始分析" in b.label for b in at.button))


class TestFullAnalysisE2E(unittest.TestCase):
    def test_run_analysis_renders_report_tabs_metrics_download(self):
        at = _new_app()
        # 上传文本文件
        fu = next(f for f in at.file_uploader if "选择 PPT 或文本文件" in f.label)
        content = "张三 2026 中期汇报\n研究内容：多模态大模型检索增强。\n" * 3
        fu.upload("2026张三中期汇报.txt", content.encode("utf-8"), "text/plain")
        at.run()

        # 启用 Zotero（触发检索注入）
        zi = next(t for t in at.text_input if t.label == "Zotero API Key")
        zi.set_value("dummy-key-123")
        at.run()

        # 点击运行
        run = next(b for b in at.button if "开始分析" in b.label)
        # 若 LLM 健康检查未通过（本地无 vLLM），按钮被禁用，跳过 E2E 渲染断言
        if run.disabled:
            self.skipTest("LLM 不可达，运行按钮禁用，跳过 E2E")
        run.click()
        at.run(timeout=120)

        self.assertEqual(len(at.exception), 0, msg=str(at.exception))
        # 评分摘要 metrics（总分 / TRL 等级 等）
        metric_labels = [m.label for m in at.metric]
        self.assertIn("总分", metric_labels)
        self.assertIn("TRL 等级", metric_labels)
        # 报告分段 tabs（由 ## 章节切分）
        self.assertGreaterEqual(len(at.tabs), 2)
        # 下载按钮：Markdown + HTML
        dl_labels = [d.label for d in at.download_button]
        self.assertTrue(any("Markdown 报告" in d for d in dl_labels))
        self.assertTrue(any("HTML 报告" in d for d in dl_labels))
        # 注入文献 expander
        self.assertTrue(any("Zotero 系统文献" in e.label for e in at.expander))
        self.assertTrue(any(t.label == "导出文件名（无需扩展名）" for t in at.text_input))
        self.assertTrue(any("复制报告" in b.label for b in at.button))


class TestSampleAndUX(unittest.TestCase):
    def test_sample_loaded_renders_content(self):
        # 直接注入会话状态模拟「载入示例」，避免 AppTest 按钮+file_uploader 的组合挂起
        at = _new_app()
        at.session_state["sample_loaded"] = True
        at.run()
        # 示例模式下运行按钮启用
        run = next(b for b in at.button if "开始分析" in b.label)
        self.assertFalse(run.disabled)
        # 示例内容预览出现（学生姓名推导）
        self.assertTrue(any("张三" in w.value for w in at.markdown))
        # 退出示例按钮存在
        self.assertTrue(any("退出示例模式" in b.label for b in at.button))

    def test_recheck_button_present(self):
        at = _new_app()
        self.assertTrue(any("重新检测" in b.label for b in at.button))

    def test_temperature_slider_lives_in_llm_panel(self):
        """温度滑块应位于 LLM 配置 expander 内（已合并），不再有独立的「分析选项」段。"""
        at = _new_app()
        # 温度滑块存在
        slider_labels = [s.label for s in at.slider]
        self.assertIn("温度 (temperature)", slider_labels)
        # 「分析选项」子标题已移除
        subheaders = [sh.value for sh in at.subheader]
        self.assertNotIn("⚙️ 分析选项", subheaders)


if __name__ == "__main__":
    unittest.main(verbosity=2)
