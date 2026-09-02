#!/usr/bin/env python3
"""
中期汇报辩论分析 — Streamlit Web 界面

功能:
  1. 上传 PPT(.pptx) 或其他文本文件(.txt/.md)
  2. 提取内容并调用本地 LLM（复用 generate_md_reports 的 v9.2 辩论分析管道）
  3. 应用评分引擎校准（scoring_engine），生成校准后的结构化报告
  4. 在页面内渲染分析结果并支持下载

运行:
  export PATH="$HOME/bin:$PATH"
  .venv/bin/streamlit run streamlit_app.py

依赖:
  streamlit, python-pptx, requests（其余复用项目内模块）
"""

import os
import sys
import time
import threading
from typing import Optional

# ---- 项目根目录（streamlit_app.py 所在目录）与 src 包 ----
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import streamlit as st

from src import ppt_extractor
from src import prompt_config
from src.llm_client import LLMClient
from src.generate_md_reports import (
    generate_report,
    ppt_to_text,
)
from src.scoring_engine import (
    apply_scoring_engine_v2,
    slides_to_sections,
    score_to_grade,
)
from src.zotero_client import (
    ZoteroClient,
    ZoteroError,
    format_zotero_refs,
)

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

# ============================================================
# 页面配置
# ============================================================
st.set_page_config(
    page_title="中期汇报辩论分析",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# LLM 客户端（带缓存，参数变化时自动重建）
# ============================================================
@st.cache_resource
def get_client(base_url, api_key, model, max_tokens, timeout) -> LLMClient:
    return LLMClient(
        base_url=base_url or None,
        api_key=api_key or None,
        model=model or None,
        max_tokens=max_tokens,
        temperature=0.7,
        timeout=timeout,
    )


@st.cache_data(ttl=60, show_spinner=False)
def _cached_health(base_url: str, api_key: str, model: str) -> bool:
    """缓存 LLM 健康检查结果（60s），避免每次交互都联网检测。

    连接参数变化或点击「重新检测」（清空此缓存）时自动失效。
    """
    try:
        return LLMClient(base_url=base_url or None, api_key=api_key or None,
                         model=model or None).health_check()
    except Exception:
        return False


def derive_student_name(filename: str) -> str:
    """从文件名推导学生姓名（与 generate_md_reports.main 规则一致）"""
    import re

    name = filename.rsplit(".", 1)[0]
    name = re.sub(r"^\d{4}", "", name)
    name = re.sub(r"学生中期汇报[-_]?", "", name)
    name = re.sub(r"中期汇报[-_]?", "", name)
    name = re.sub(r"\(\d+\)$", "", name)
    return name.strip() or "未知学生"


# ============================================================
# 分析执行（后台线程，保持 UI 响应）
# ============================================================
def run_analysis(client: LLMClient, student_name: str, ppt_data: dict, opts: dict):
    """
    复用既有管道：
      1. generate_md_reports.generate_report  → v9.2 Markdown 报告
      2. scoring_engine.apply_scoring_engine_v2 → 评分校准

    opts 中可传入：
      - temperature: 温度覆盖（临时写入 client）
      - prompts: resolve_prompts() 的完整结果，含 system_prompt/user_template/scoring_prompt
      - retrieved_block: 外部检索文献注入块（Zotero）；None=内置库检索，""=仅 PPT 自引
      - progress_cb: 进度回调 progress_cb(label, fraction)
    """
    prev_temperature = client.temperature
    if opts.get("temperature") is not None:
        client.temperature = float(opts["temperature"])
    progress_cb = opts.get("progress_cb")
    try:
        res = opts.get("prompts") or {}
        full_system = prompt_config.build_system_prompt(
            res.get("system_prompt") or prompt_config._BUILTIN_SYSTEM_PROMPT,
            res.get("scoring_prompt") or prompt_config._BUILTIN_SCORING_PROMPT,
        )
        user_template = res.get("user_template") or prompt_config._BUILTIN_USER_TEMPLATE
        report = generate_report(
            client,
            student_name,
            ppt_data,
            system_prompt=full_system,
            user_template=user_template,
            retrieved_block=opts.get("retrieved_block"),
            progress_cb=progress_cb,
        )
    finally:
        client.temperature = prev_temperature

    sections = slides_to_sections(ppt_data)
    text = ppt_to_text(ppt_data)

    if progress_cb:
        progress_cb("应用评分引擎校准（TRL/惩罚/复杂度）...", 0.9)
    calibrated_report, calibration_result = apply_scoring_engine_v2(
        report, sections, text
    )
    if progress_cb:
        progress_cb("完成", 1.0)

    return calibrated_report, calibration_result


def run_analysis_async(client, student_name, ppt_data, opts, result_holder, done_event):
    try:
        report, calibration = run_analysis(client, student_name, ppt_data, opts)
        result_holder["report"] = report
        result_holder["calibration"] = calibration
        result_holder["error"] = None
    except Exception as e:  # noqa: BLE001 - 前端展示所有异常
        result_holder["error"] = f"{type(e).__name__}: {e}"
    finally:
        done_event.set()


# ============================================================
# 侧边栏
# ============================================================
with st.sidebar:
    st.title("📊 中期汇报辩论分析")
    st.caption("多Agent辩论 + 四维Rubric评分引擎")

    # ---- LLM 配置（可编辑，更改即生效) ----
    st.subheader("🔌 LLM 配置")
    llama_info = prompt_config.load_llm_config(DEFAULT_LLM_CONFIG)
    with st.expander("连接参数", expanded=True):
        llm_base_url = st.text_input("Base URL", value=llama_info.get("base_url", "http://localhost:8005/v1"))
        llm_api_key = st.text_input("API Key", value=llama_info.get("api_key", ""), type="password")
        llm_model = st.text_input("模型名称", value=llama_info.get("model", "qwen"))
        llm_timeout = st.number_input("超时 (秒)", min_value=5, max_value=600,
                                      value=int(llama_info.get("timeout", 300)))
        llm_max_tokens = st.number_input("最大 tokens", min_value=1024, max_value=32768,
                                         value=int(llama_info.get("max_tokens", 8192)), step=1024)

    client = get_client(llm_base_url, llm_api_key, llm_model, llm_max_tokens, llm_timeout)

    hc1, hc2 = st.columns([3, 1])
    with hc2:
        recheck = st.button("🔄 重新检测", key="recheck_llm", use_container_width=True,
                            help="连接参数变更后手动重新检测 LLM 可达性。")
    if recheck:
        _cached_health.clear()
    ok = _cached_health(llm_base_url, llm_api_key, llm_model)
    with hc1:
        if ok:
            st.success("LLM 可达 ✅")
        else:
            st.warning("LLM 不可达 ⚠️")

    if not ok:
        st.caption(
            "无法连接 LLM，分析将失败。请核对：① Base URL（如 "
            "http://localhost:8005/v1）；② 是否已启动 vLLM 服务；③ API Key。"
            "确认后点击「🔄 重新检测」。"
        )

    st.divider()

    # ---- Zotero Cloud 配置（可选，配置后用于文献检索） ----
    st.subheader("📚 Zotero 云端配置")
    st.caption("配置后可检索/读取云端文献；留空则仅参考 PPT 内提及的文献。")
    zotero_key = st.text_input(
        "Zotero API Key", value=st.session_state.get("zotero_key", ""),
        type="password",
        help="在 Zotero → 设置 → 安全 → 开发者设置 中创建 API Key。",
    )
    zotero_lib_type = st.selectbox(
        "文献库类型", ["users", "groups"], index=0,
        help="users=个人库；groups=群组库。",
    )
    zotero_lib_id = st.text_input(
        "文献库 ID", value=st.session_state.get("zotero_lib_id", ""),
        help="个人库可留空自动解析；群组库需填写群组 ID。",
    )
    zotero_query = st.text_input(
        "检索关键词（可选）", value=st.session_state.get("zotero_query", ""),
        help="留空则读取最近文献；填写则按关键词检索标题/全文。",
    )
    zotero_limit = st.slider(
        "检索条数", 1, 50, 10, 1, key="zotero_limit",
    )
    st.session_state["zotero_key"] = zotero_key
    st.session_state["zotero_lib_id"] = zotero_lib_id
    st.session_state["zotero_query"] = zotero_query
    if zotero_key:
        st.success("Zotero 已配置 ✅（将用于检索文献）")
    else:
        st.info("未配置 Zotero（仅参考 PPT 内文献）")

    st.divider()
    st.subheader("🧩 Prompt 配置")
    st.caption("各环节 prompt 独立配置文件，可下载编辑后上传（上传仅本次会话生效）。")

    prompt_defaults = prompt_config.load_prompt_files()

    # 会话期上传覆盖
    uploaded_prompts = st.session_state.setdefault("uploaded_prompts", {})

    prompt_files_j = {
        "system_prompt": ("system_prompt.md", "系统提示词"),
        "user_template": ("user_template.md", "用户模板"),
        "scoring_prompt": ("scoring_prompt.md", "评分格式"),
    }

    with st.expander("管理 Prompt 文件", expanded=True):
        for key, (fname, label) in prompt_files_j.items():
            st.markdown(f"**{label}**")
            c1, c2 = st.columns([1, 1])
            effective = uploaded_prompts.get(key) or prompt_defaults[key]
            with c1:
                st.download_button(
                    f"⬇️ 下载 {fname}",
                    data=effective.encode("utf-8"),
                    file_name=fname,
                    mime="text/markdown",
                    key=f"dl_{key}",
                    use_container_width=True,
                )
            with c2:
                up = st.file_uploader(
                    f"上传 {label}",
                    type=["md", "txt", "json"],
                    key=f"up_{key}",
                    label_visibility="collapsed",
                )
                if up is not None:
                    uploaded_prompts[key] = up.getvalue().decode("utf-8", errors="replace")
            if key in uploaded_prompts:
                st.caption(f"✅ 已上传（临时生效，{len(uploaded_prompts[key])} 字符）")
            st.divider()

        if uploaded_prompts:
            if st.button("🔄 清除上传，恢复默认", key="clear_prompts", use_container_width=True):
                for k in list(uploaded_prompts.keys()):
                    uploaded_prompts.pop(k, None)

    st.divider()

    # ---- 文件上传 ----
    st.subheader("📤 上传文件")
    uploaded = st.file_uploader(
        "选择 PPT 或文本文件",
        type=["pptx", "txt", "md", "markdown", "text"],
        help=(
            "支持 .pptx 幻灯片，或 .txt / .md 纯文本。\n\n"
            "PPT 会提取每页的文本框与表格文本；文本文件按纯文本分析。"
        ),
    )

    if uploaded is None and not st.session_state.get("sample_loaded"):
        sample_btn = st.button(
            "🧪 载入示例（体验完整流程）", key="load_sample",
            use_container_width=True,
            help="无需准备文件，一键载入示例中期汇报，点击「开始分析」体验完整流程。",
        )
        if sample_btn:
            st.session_state["sample_loaded"] = True

    st.divider()

    # ---- 分析选项 ----
    st.subheader("⚙️ 分析选项")
    temperature = st.slider("温度 (temperature)", 0.0, 1.5, 0.7, 0.1)
    max_tokens = st.slider("最大输出 tokens", 4096, 16384, 12288, 1024)

    run_clicked = st.button(
        "🚀 开始分析",
        type="primary",
        use_container_width=True,
        disabled=not ok or (uploaded is None and not st.session_state.get("sample_loaded")),
    )

# 计算最终生效的 prompt（磁盘默认 + 会话上传覆盖）
effective_prompts = prompt_config.resolve_prompts(st.session_state.get("uploaded_prompts", {}))

# ============================================================
# 主区域
# ============================================================
st.title("中期汇报辩论分析报告生成器")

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
    st.info("👈 请在左侧上传 PPT(.pptx) 或其他文本文件，点击「开始分析」。")
    st.stop()

try:
    ppt_data = ppt_extractor.extract_file(filename, raw_bytes)
except ValueError as e:
    st.error(f"文件解析失败: {e}")
    st.stop()

student_name = derive_student_name(filename)

# ---- 内容预览 ----
with st.expander(f"📄 已提取内容预览（{ppt_data['slide_count']} 页）", expanded=False):
    text_content = ppt_to_text(ppt_data)
    st.text(text_content[:4000] if len(text_content) > 4000 else text_content)

st.write(f"**学生姓名（推断）**: {student_name}")

# ---- 启动分析（状态机：idle → running → done / error / cancelled）----
analysis = st.session_state.setdefault("analysis", {"status": "idle"})

STAGES = ["解析 PPT 内容", "整合文献来源", "调用 LLM 生成辩论分析报告", "应用评分引擎校准", "完成"]
STAGE_SLOTS = {"解析 PPT 内容": 0.05, "整合文献来源": 0.15,
               "调用 LLM 生成辩论分析报告": 0.6, "应用评分引擎校准": 0.9, "完成": 1.0}


def render_stage_checklist(current: Optional[str]):
    for name in STAGES:
        if name == current:
            st.markdown(f"### ⏳ 正在：{name}")
        elif current is None:
            st.markdown(f"- ○ {name}")
        elif STAGES.index(name) < STAGES.index(current):
            st.markdown(f"- ✅ {name}")
        else:
            st.markdown(f"- ○ {name}")


if run_clicked:
    opts = {
        "temperature": temperature,
        "max_tokens": max_tokens,
        "prompts": effective_prompts,
    }

    # ---- Zotero 检索（配置了 Key 才联网检索；否则仅用 PPT 内文献） ----
    if zotero_key:
        with st.spinner("📚 正在从 Zotero 检索文献..."):
            try:
                zc = ZoteroClient(zotero_key)
                if zotero_lib_type == "users":
                    lib_id = int(zotero_lib_id) if zotero_lib_id.strip().isdigit() else zc.get_user_id()
                else:
                    lib_id = int(zotero_lib_id)
                items, total = zc.search_items(
                    zotero_lib_type, lib_id,
                    query=zotero_query.strip(),
                    qmode="everything",
                    item_type="journalArticle",
                    limit=int(zotero_limit),
                )
                retrieved_block = format_zotero_refs(items, "Zotero 云端文献库")
                opts["retrieved_block"] = retrieved_block
                st.success(f"Zotero 检索到 {total} 条，注入 {len(items)} 条系统文献")
            except (ZoteroError, ValueError) as e:
                st.error(f"Zotero 检索失败（回退为仅 PPT 内文献）: {e}")
                opts["retrieved_block"] = ""
    else:
        opts["retrieved_block"] = ""

    result_holder: dict = {}
    done_event = threading.Event()
    holder_lock = threading.Lock()

    def on_progress(label, frac):
        with holder_lock:
            result_holder["stage"] = STAGE_SLOTS.get(label, min(frac, 0.95))
            result_holder["label"] = label

    opts["progress_cb"] = on_progress

    thread = threading.Thread(
        target=run_analysis_async,
        args=(client, student_name, ppt_data, opts, result_holder, done_event),
        daemon=True,
    )

    analysis.update({
        "status": "running",
        "thread": thread,
        "event": done_event,
        "holder": result_holder,
        "lock": holder_lock,
        "cancel": False,
        "opts": opts,
        "report": None,
        "calibration": None,
        "error": None,
    })
    thread.start()
    st.rerun()

# ---- 运行中：轮询进度 + 提供「停止」按钮 ----
if analysis["status"] == "running":
    if analysis.get("cancel"):
        st.info("🛑 已请求停止，正在等待当前步骤收尾...")
    else:
        stop = st.button("🛑 停止分析", type="secondary", key="stop_btn")
        if stop:
            analysis["cancel"] = True
            st.rerun()

    progress = st.progress(0.0, text="准备...")
    holder = analysis["holder"]
    lock = analysis["lock"]

    for _ in range(6):
        with lock:
            frac = holder.get("stage", 0.0)
            label = holder.get("label", "准备...")
        progress.progress(min(frac, 0.98), text=label)
        render_stage_checklist(label if label in STAGES else None)

        if analysis["event"].is_set():
            break
        if analysis.get("cancel"):
            break
        time.sleep(0.4)

    if analysis.get("cancel"):
        analysis["status"] = "cancelled"
        st.info("⏹ 分析已停止。可修改后重新点击「开始分析」。")
    elif not analysis["event"].is_set():
        st.rerun()
    else:
        with lock:
            err = holder.get("error")
            report = holder.get("report")
            calibration = holder.get("calibration")
        if err:
            analysis.update({"status": "error", "error": err})
        else:
            analysis.update({"status": "done", "report": report, "calibration": calibration})
        st.rerun()

# ---- 已完成：渲染结果 ----
if analysis["status"] in ("done", "error"):
    err = analysis.get("error")
    if err:
        st.error(f"分析失败: {err}")
        st.stop()
    report = analysis["report"]
    calibration = analysis["calibration"]

    # ---- 评分摘要 ----
    st.subheader("🎯 评分校准摘要")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("总分", f"{calibration.total_score:.2f}", delta=f"等级 {calibration.total_grade}")
    col2.metric("TRL 等级", f"L{calibration.trl_evaluation.level}", )
    if calibration.trl_evaluation:
        col3.metric("TRL 置信度", f"{calibration.trl_evaluation.confidence:.0%}")
    else:
        col3.metric("TRL 置信度", "-")
    col4.metric("采样评分置信度", f"{calibration.confidence:.0%}")

    if calibration.adjusted_scores:
        dim_names = {"novelty": "新颖", "feasibility": "可行", "experimentable": "可实验", "impact": "影响"}
        data = []
        for dim, score in calibration.adjusted_scores.items():
            data.append({
                "维度": dim_names.get(dim, dim),
                "评分": score,
                "等级": calibration.grades.get(dim, score_to_grade(score)),
            })
        st.dataframe(data, use_container_width=True, hide_index=True)

    if calibration.warnings:
        with st.expander("⚠️ 评分警告/说明", expanded=False):
            for w in calibration.warnings:
                st.write(w)

    st.divider()

    # ---- 报告渲染（格式化分段展示） ----
    st.subheader("📝 完整分析报告")

    def split_sections(md: str):
        lines = md.splitlines()
        sections = []
        cur_title = ""
        cur_lines = []
        for ln in lines:
            if ln.startswith("## "):
                if cur_title or cur_lines:
                    sections.append((cur_title, "\n".join(cur_lines)))
                cur_title = ln[3:].strip()
                cur_lines = []
            else:
                cur_lines.append(ln)
        if cur_title or cur_lines:
            sections.append((cur_title, "\n".join(cur_lines)))
        return sections

    sections = split_sections(report)
    if sections:
        tab_names = [t if t else "前言" for t, _ in sections]
        tabs = st.tabs(tab_names)
        for tab, (_, body) in zip(tabs, sections):
            with tab:
                st.markdown(body.strip())
    else:
        st.markdown(report)

    opts = analysis["opts"]
    if opts.get("retrieved_block") and (zotero_key and analysis["status"] == "done"):
        with st.expander("📚 本次注入的 Zotero 系统文献", expanded=False):
            st.markdown(opts["retrieved_block"])

    st.divider()

    # ---- 下载 / 复制 ----
    safe_name = student_name.replace(" ", "_") or "result"
    default_name = f"{safe_name}_辩论分析报告"
    report_name = st.text_input(
        "导出文件名（无需扩展名）", value=default_name,
        key="report_filename", help="自定义下载文件名，扩展名自动添加。",
    )
    report_name = report_name.strip() or default_name

    st.markdown(
        "<span id='report-start'></span>",
        unsafe_allow_html=True,
    )
    if analysis.get("copied"):
        st.success("✅ 报告已复制到剪贴板")
        analysis["copied"] = False

    html_report = (
        "<html><meta charset='utf-8'><body>"
        + report.replace("\n", "<br>")
        + "</body></html>"
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button(
            "⬇️ 下载 Markdown 报告",
            data=report.encode("utf-8"),
            file_name=f"{report_name}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with c2:
        st.download_button(
            "🌐 下载 HTML 报告",
            data=html_report,
            file_name=f"{report_name}.html",
            mime="text/html",
            use_container_width=True,
        )
    with c3:
        if st.button("📋 复制报告", use_container_width=True,
                     help="复制完整报告到剪贴板。",
                     type="secondary"):
            analysis["copied"] = True
            st.write(report)
