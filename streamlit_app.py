#!/usr/bin/env python3
"""
中期汇报辩论分析 — Streamlit Web 界面（按功能模块拆分后的入口）。

模块划分：
  src/ui_common.py    通用工具（derive_student_name / html_escape）
  src/ui_llm.py       LLM 配置侧边栏（连接参数 + 保存 + 健康检查）
  src/ui_zotero.py    Zotero 侧边栏（API Key / 扫描 / library+collection 选择）
  src/ui_prompts.py   Prompt 配置侧边栏（下载/上传覆盖）
  src/ui_runner.py    后台线程 + 进度/日志渲染 + 停止
  src/ui_report.py    评分摘要 + Rubric + 4 个核心 tab + 完整报告 + 下载

运行：
  export PATH="$HOME/bin:$PATH"
  .venv/bin/streamlit run streamlit_app.py
"""

import os
import sys

from src.utils.logger import setup_logger

logger = setup_logger()

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

logger.info("Streamlit app starting, project_root={}", PROJECT_ROOT)

import streamlit as st

from src.clients.zotero_client import ZoteroClient, ZoteroError, format_zotero_refs
from src.pipeline.generate_md_reports import ppt_to_text
from src.pipeline.ppt_extractor import extract_file as _ppt_extract_file
from src.ui.common import derive_student_name
from src.ui.llm import render_llm_panel
from src.ui.prompts import render_prompts_panel
from src.ui.report import render_report
from src.ui.runner import render_running, start_analysis
from src.ui.zotero import render_zotero_panel

DEFAULT_LLM_CONFIG = os.path.join(PROJECT_ROOT, "llm_config.json")

SAMPLE_TXT = (
    "张三 2026 中期汇报\n"
    "课题题目：面向多模态大模型的领域检索增强研究\n\n"
    "研究背景：大模型在垂直领域存在幻觉与知识更新滞后问题。\n"
    "研究目标：构建轻量级领域检索增强框架，在保证通用能力的同时提升领域准确率。\n"
    "技术路线：1) 领域知识库构建与向量化 2) 混合检索(稀疏+稠密) 3) 检索增强生成与重排序\n"
    "当前进展：已完成知识库与检索模块，初步实验在 3 个领域基准上准确率提升约 8%。\n"
    "下一步计划：完善重排序模块，开展消融实验与鲁棒性分析。\n"
    "主要创新：低成本领域适配、检索与生成联合优化。\n"
)
SAMPLE_NAME = "示例-张三中期汇报.txt"

st.set_page_config(
    page_title="中期汇报辩论分析",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 强制页面级 UTF-8 声明（Streamlit 默认已添加，但某些代理/部署会 stripping charset）
st.markdown(
    "<meta charset='utf-8'><meta http-equiv='Content-Type' content='text/html; charset=utf-8'>",
    unsafe_allow_html=True,
)


def _fetch_zotero_block(zotero_state: dict, llm_timeout: int):
    """调用 Zotero 检索，返回 markdown 注入块（失败时返回空串）。"""
    if not zotero_state["zotero_key"]:
        logger.debug("_fetch_zotero_block: skipped, no api key")
        return ""
    try:
        logger.debug("_fetch_zotero_block: query={}", zotero_state["zotero_query"])
        zc = ZoteroClient(zotero_state["zotero_key"], timeout=int(llm_timeout))
        eff_lib_type = zotero_state["zotero_lib_type_effective"]
        eff_lib_id_str = zotero_state["zotero_lib_id_effective"]
        eff_collection = zotero_state["zotero_collection"]
        if eff_lib_type == "users":
            lib_id = (
                int(eff_lib_id_str) if str(eff_lib_id_str).strip().isdigit() else zc.get_user_id()
            )
        else:
            lib_id = int(eff_lib_id_str)
        items, total = zc.search_items(
            eff_lib_type,
            lib_id,
            query=zotero_state["zotero_query"].strip(),
            qmode="everything",
            item_type="journalArticle",
            limit=int(zotero_state["zotero_limit"]),
            collection=eff_collection,
        )
        src_label = "Zotero 云端文献库"
        if eff_collection:
            src_label += f" · collection={eff_collection[:8]}"
        logger.info("_fetch_zotero_block: items={}, total={}", len(items), total)
        return format_zotero_refs(items, src_label)
    except (ZoteroError, ValueError) as e:
        logger.error("_fetch_zotero_block failed: {}", e)
        st.error(f"Zotero 检索失败（回退为仅 PPT 内文献）: {e}")
        return ""


# ============================================================
# 侧边栏
# ============================================================
with st.sidebar:
    st.title("📊 中期汇报辩论分析")
    st.caption("多Agent辩论 + 四维Rubric评分引擎")

    client, ok, temperature = render_llm_panel(DEFAULT_LLM_CONFIG)
    llm_timeout = client.timeout

    st.divider()
    zotero_state = render_zotero_panel(DEFAULT_LLM_CONFIG, llm_timeout)

    st.divider()
    effective_prompts = render_prompts_panel()

    st.divider()
    # 把分析选项持久化到 session_state，供主区域按钮读取
    st.session_state["ui_zotero_state"] = zotero_state
    st.session_state["ui_llm_timeout"] = llm_timeout
    st.session_state["ui_effective_prompts"] = effective_prompts
    st.session_state["ui_temperature"] = temperature  # 由 render_llm_panel 返回

# ============================================================
# 主区域
# ============================================================
st.title("中期汇报辩论分析报告生成器")

st.subheader("📤 上传文件")
uploaded = st.file_uploader(
    "选择 PPT 或文本文件",
    type=["pptx", "txt", "md", "markdown", "text"],
    help=(
        "支持 .pptx 幻灯片，或 .txt / .md 纯文本。\n\n"
        "PPT 会提取每页的文本框与表格文本；文本文件按纯文本分析。"
    ),
)
if (
    uploaded is None
    and not st.session_state.get("sample_loaded")
    and st.button(
        "🧪 载入示例（体验完整流程）",
        key="load_sample",
        help="无需准备文件，一键载入示例中期汇报，点击「开始分析」体验完整流程。",
    )
):
    st.session_state["sample_loaded"] = True
    st.rerun()

if uploaded is not None:
    filename = uploaded.name
    raw_bytes = uploaded.getvalue()
elif st.session_state.get("sample_loaded"):
    filename = SAMPLE_NAME
    raw_bytes = SAMPLE_TXT.encode("utf-8")
    if st.button("✖️ 退出示例模式", key="clear_sample"):
        st.session_state["sample_loaded"] = False
        st.rerun()
else:
    st.info("👈 请上传 PPT(.pptx) 或其他文本文件，点击「开始分析」。")
    st.stop()

try:
    ppt_data = _ppt_extract_file(filename, raw_bytes)
except ValueError as e:
    st.error(f"文件解析失败: {e}")
    st.stop()

student_name = derive_student_name(filename)
st.session_state["student_name"] = student_name

with st.expander(f"📄 已提取内容预览（{ppt_data['slide_count']} 页）", expanded=False):
    st.text(ppt_to_text(ppt_data)[:4000])

st.write(f"**学生姓名（推断）**: {student_name}")

analysis_state = st.session_state.setdefault("analysis", {"status": "idle"})

# ---- 开始分析按钮（与「停止分析」互斥）----
# 「停止分析」由 render_running() 在 running 状态渲染
is_running = analysis_state.get("status") == "running"
if not is_running and st.button(
    "🚀 开始分析",
    type="primary",
    width="stretch",
    key="start_analysis_btn",
    disabled=not ok,
    help="需在左侧配置好 LLM；运行期间此按钮隐藏，由「停止分析」接管。",
):
    opts = {
        "temperature": st.session_state.get("ui_temperature", 0.7),
        "max_tokens": st.session_state.get("ui_max_tokens", 12288),
        "prompts": st.session_state.get("ui_effective_prompts") or {},
    }
    zotero_st = st.session_state.get("ui_zotero_state") or {}
    if zotero_st.get("zotero_key"):
        with st.spinner("📚 正在从 Zotero 检索文献..."):
            opts["retrieved_block"] = _fetch_zotero_block(
                zotero_st, st.session_state.get("ui_llm_timeout", 300)
            )
            if opts["retrieved_block"]:
                st.success("Zotero 文献已注入系统检索块")
    else:
        opts["retrieved_block"] = ""
    logger.info(
        "starting analysis: student={}, zotero_key_present={}",
        student_name,
        bool(zotero_st.get("zotero_key")),
    )
    start_analysis(client, student_name, ppt_data, opts)

if is_running:
    render_running(analysis_state)

if analysis_state["status"] in ("done", "error"):
    err = analysis_state.get("error")
    if err:
        st.error(f"分析失败: {err}")
        st.stop()
    render_report(
        analysis_state["report"],
        analysis_state["calibration"],
        analysis_state,
        zotero_state["zotero_key"],
    )
