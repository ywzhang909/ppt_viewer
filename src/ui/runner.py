"""
后台分析执行 + 前端进度/日志渲染模块。

状态机：idle → running → done / error / cancelled
线程模型：UI 主线程通过 st.rerun() 周期轮询 result_holder，分析在 daemon 线程里跑。

导出三个渲染函数：
  - render_run_button(...)  → 返回 bool (用户点了「开始分析」)
  - start_analysis(...)      → 启动后台线程、初始化 analysis 状态
  - render_running(analysis) → 渲染进度 + 实时日志（流式滚动窗口）
  - get_final_state(analysis)→ 把分析结果（report/calibration/error）从 holder 拷到 analysis
"""

import threading
import time
import uuid
from typing import Any, Dict, Optional

import streamlit as st

from src.clients.llm_client import LLMClient
from src.pipeline.generate_md_reports import generate_report, ppt_to_text
from src.pipeline.scoring_engine import apply_scoring_engine_v2, slides_to_sections
from src.utils.logger import logger

STAGES = [
    "解析 PPT 内容",
    "整合文献来源",
    "调用 LLM 生成辩论分析报告",
    "应用评分引擎校准",
    "完成",
]
STAGE_SLOTS = {
    "解析 PPT 内容": 0.05,
    "整合文献来源": 0.15,
    "调用 LLM 生成辩论分析报告": 0.6,
    "应用评分引擎校准": 0.9,
    "完成": 1.0,
}


def run_analysis(
    client: LLMClient,
    student_name: str,
    ppt_data: dict,
    opts: dict,
) -> tuple:
    """同步包装：在调用方线程里执行完整的 v9.2 管道。"""
    from src.config import prompt_config  # 避免循环引用

    logger.info("run_analysis start: student={}", student_name)
    prev_temperature = client.temperature
    if opts.get("temperature") is not None:
        client.temperature = float(opts["temperature"])
    progress_cb = opts.get("progress_cb")
    log_cb = opts.get("log_cb")
    try:
        res = opts.get("prompts") or {}
        full_system = prompt_config.build_system_prompt(
            res.get("system_prompt") or prompt_config._BUILTIN_SYSTEM_PROMPT,
            res.get("scoring_prompt") or prompt_config._BUILTIN_SCORING_PROMPT,
        )
        user_template = res.get("user_template") or prompt_config._BUILTIN_USER_TEMPLATE
        logger.debug(
            "system_prompt_len={}, user_template_len={}", len(full_system), len(user_template)
        )
        report = generate_report(
            client,
            student_name,
            ppt_data,
            system_prompt=full_system,
            user_template=user_template,
            retrieved_block=opts.get("retrieved_block"),
            progress_cb=progress_cb,
            log_cb=log_cb,
        )
    finally:
        client.temperature = prev_temperature

    sections = slides_to_sections(ppt_data)
    text = ppt_to_text(ppt_data)
    if progress_cb:
        progress_cb("应用评分引擎校准（TRL/惩罚/复杂度）...", 0.9)
    calibrated_report, calibration_result = apply_scoring_engine_v2(report, sections, text)
    if progress_cb:
        progress_cb("完成", 1.0)
    logger.info("run_analysis done: report_len={}", len(calibrated_report))
    return calibrated_report, calibration_result


def _run_async(client, student_name, ppt_data, opts, holder, done_event):
    try:
        report, calibration = run_analysis(client, student_name, ppt_data, opts)
        holder["report"] = report
        holder["calibration"] = calibration
        holder["error"] = None
        logger.info("_run_async: analysis completed successfully")
    except Exception as e:
        logger.opt(exception=True).error("_run_async: analysis failed: {}", e)
        holder["error"] = f"{type(e).__name__}: {e}"
    finally:
        done_event.set()


def render_run_button(ok: bool, label: str = "🚀 开始分析") -> bool:
    """渲染「开始分析」按钮，返回是否被点击。"""
    return st.button(
        label,
        type="primary",
        width="stretch",
        disabled=not ok,
        help="需在主页面先上传文件或载入示例。",
    )


def start_analysis(
    client: LLMClient,
    student_name: str,
    ppt_data: dict,
    opts: dict,
) -> None:
    """在后台线程启动分析并初始化 st.session_state['analysis']。

    opts 由调用方填充：
      - temperature / max_tokens / prompts：来自侧边栏
      - retrieved_block：来自 Zotero 检索阶段（None / "" / markdown 字符串）
      - progress_cb / log_cb：在这里填充
    """
    result_holder: Dict[str, Any] = {}
    done_event = threading.Event()
    holder_lock = threading.Lock()

    def on_progress(label, frac):
        with holder_lock:
            result_holder["stage"] = STAGE_SLOTS.get(label, min(frac, 0.95))
            result_holder["label"] = label

    def on_log(chunk, is_reasoning):
        with holder_lock:
            buf = result_holder.setdefault("log", [])
            buf.append((bool(is_reasoning), chunk))

    opts["progress_cb"] = on_progress
    opts["log_cb"] = on_log

    thread = threading.Thread(
        target=_run_async,
        args=(client, student_name, ppt_data, opts, result_holder, done_event),
        daemon=True,
    )

    analysis = st.session_state.setdefault("analysis", {"status": "idle"})

    analysis.update(
        {
            "status": "running",
            "run_id": str(uuid.uuid4()),
            "thread": thread,
            "event": done_event,
            "holder": result_holder,
            "lock": holder_lock,
            "cancel": False,
            "opts": opts,
            "report": None,
            "calibration": None,
            "error": None,
        }
    )
    thread.start()
    st.rerun()


def _stage_text(current: Optional[str]) -> str:
    """根据当前阶段生成阶段清单的多行文本（用于 st.text_area）。"""
    lines: list = []
    for name in STAGES:
        if name == current:
            lines.append(f"⏳ 正在：{name}")
        elif current is None:
            lines.append(f"○ {name}")
        elif STAGES.index(name) < STAGES.index(current):
            lines.append(f"✅ {name}")
        else:
            lines.append(f"○ {name}")
    return "\n".join(lines)


def render_running(analysis: dict) -> None:
    """渲染运行中视图：进度条 + 阶段清单（文本框，可折叠）+ 停止按钮。

    完成后会原地更新 analysis['status'] 并 st.rerun()。
    """
    if analysis.get("cancel"):
        st.info("🛑 已请求停止，正在等待当前步骤收尾...")
    else:
        if st.button("🛑 停止分析", type="secondary", key="stop_btn"):
            analysis["cancel"] = True
            st.rerun()

    progress = st.progress(0.0, text="准备...")
    holder = analysis["holder"]
    lock = analysis["lock"]

    latest_label: Optional[str] = None
    for _ in range(6):
        with lock:
            frac = holder.get("stage", 0.0)
            label = holder.get("label", "准备...")
        progress.progress(min(frac, 0.98), text=label)
        latest_label = label if label in STAGES else latest_label

        if analysis["event"].is_set():
            break
        if analysis.get("cancel"):
            break
        time.sleep(0.4)

    # 阶段清单：外层 expander 保持稳定，内部 text_area 用稳定 key 仅更新文本。
    # 用 run-id 后缀确保新一轮分析开始时拿到新 widget 实例（避免显示陈旧内容），
    # 但同一轮内多轮 poll 复用同一 key，外层折叠框不会重渲染。
    run_id = analysis.get("run_id") or "init"
    text = _stage_text(latest_label)
    with st.expander("📋 阶段清单（点击折叠 / 展开）", expanded=True):
        st.text_area(
            "阶段清单",
            value=text,
            placeholder=text,
            height=180,
            disabled=True,
            key=f"stage_text_area::{run_id}",
        )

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
