"""
报告渲染模块。

负责把 generate_report() 的 v9.2 Markdown 报告拆解并按以下结构展示：
  1. 🎯 评分校准摘要        （总分 / TRL / 维度表 / 警告）
  2. 4 个核心结论 tab       （对标 / 实验进展 / 支撑 / 改进）
  3. 📝 完整分析报告         （顺序渲染 + 对标文献拆分 + 附件折叠）
  4. 下载/复制              （Markdown / HTML / 复制）
"""

import re
from typing import Any, List, Tuple

import streamlit as st

from src.pipeline.scoring_engine import score_to_grade

LIT_TITLE_KEY = "对标 Nature/Science"


# ============================================================
# 章节切分辅助
# ============================================================


def split_sections(md: str) -> List[Tuple[str, str]]:
    """按 ## 一级标题切分；保留 '## 附件X' / 普通章节独立成段。"""
    lines = md.splitlines()
    sections: List[Tuple[str, str]] = []
    cur_title = ""
    cur_lines: List[str] = []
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


def split_attachments(sections_list):
    """把 ## 附件X 章节从主章节列表中剥离出来单独返回。"""
    main, atts = [], []
    for title, body in sections_list:
        if title.startswith("附件"):
            atts.append((title, body))
        else:
            main.append((title, body))
    return main, atts


def split_literature_block(body: str):
    """把对标文献章节拆为 (prelude, 学生自引, 系统检索, 其他) 四个 markdown 块。

    启发式：按行扫描，markdown 表格按行归类（不整块错放），普通段落按关键词归桶。
    """
    student_keys = ("学生自引",)
    system_keys = ("系统检索", "系统检索获得")
    lines = body.splitlines()
    prelude: List[str] = []
    student: List[str] = []
    system_: List[str] = []
    other: List[str] = []
    current = "prelude"

    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if stripped.startswith("|") and "|" in stripped[1:]:
            block = [ln]
            j = i + 1
            while j < len(lines) and (
                lines[j].strip().startswith("|")
                or (j == i + 1 and set(lines[j].strip()) <= set("-|: "))
            ):
                block.append(lines[j])
                j += 1
            joined = "\n".join(block)
            has_student = any(k in joined for k in student_keys)
            has_system = any(k in joined for k in system_keys)
            if has_student and not has_system:
                student.extend(block)
            elif has_system and not has_student:
                system_.extend(block)
            elif has_student and has_system:
                mixed_s = [
                    b
                    for b in block
                    if any(k in b for k in student_keys) and not any(k in b for k in system_keys)
                ]
                mixed_sys = [
                    b
                    for b in block
                    if any(k in b for k in system_keys) and not any(k in b for k in student_keys)
                ]
                ambiguous = [b for b in block if b not in mixed_s and b not in mixed_sys]
                if mixed_s:
                    student.extend(mixed_s)
                if mixed_sys:
                    system_.extend(mixed_sys)
                if ambiguous:
                    other.extend(ambiguous)
            else:
                other.extend(block)
            i = j
            continue
        if any(k in ln for k in system_keys):
            system_.append(ln)
            current = "system"
        elif any(k in ln for k in student_keys):
            student.append(ln)
            current = "student"
        else:
            if current == "prelude":
                prelude.append(ln)
            elif current == "student":
                student.append(ln)
            elif current == "system":
                system_.append(ln)
            else:
                other.append(ln)
        i += 1

    return (
        "\n".join(prelude).strip(),
        "\n".join(student).strip(),
        "\n".join(system_).strip(),
        "\n".join(other).strip(),
    )


def find_section(sections_list, *keywords):
    for title, body in sections_list:
        if all(k in title for k in keywords):
            return title, body
    return None, ""


# ============================================================
# 顶层：渲染入口
# ============================================================


def render_report(report: str, calibration: Any, analysis: dict, zotero_key: str) -> None:
    """渲染「已完成」视图：评分摘要 + Rubric + 核心 tab + 完整报告 + 下载。"""
    sections = split_sections(report)
    main_sections, attachments = split_attachments(sections)

    _render_score_summary(calibration)
    st.divider()
    _render_rubric_overview(main_sections)
    st.divider()
    _render_full_report(main_sections, attachments)
    _render_retrieved_block(analysis, zotero_key)
    st.divider()
    _render_downloads(report)


# ============================================================
# 板块 1：评分校准摘要
# ============================================================


def _render_score_summary(calibration) -> None:
    st.subheader("🎯 评分校准摘要")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        "总分",
        f"{calibration.total_score:.2f}",
        delta=f"等级 {calibration.total_grade}",
    )
    col2.metric("TRL 等级", f"L{calibration.trl_evaluation.level}")
    if calibration.trl_evaluation:
        col3.metric("TRL 置信度", f"{calibration.trl_evaluation.confidence:.0%}")
    else:
        col3.metric("TRL 置信度", "-")
    col4.metric("采样评分置信度", f"{calibration.confidence:.0%}")

    if calibration.adjusted_scores:
        dim_names = {
            "novelty": "新颖",
            "feasibility": "可行",
            "experimentable": "可实验",
            "impact": "影响",
        }
        data = []
        for dim, score in calibration.adjusted_scores.items():
            data.append(
                {
                    "维度": dim_names.get(dim, dim),
                    "评分": score,
                    "等级": calibration.grades.get(dim, score_to_grade(score)),
                }
            )
        st.dataframe(data, width="stretch", hide_index=True)

    if calibration.warnings:
        with st.expander("⚠️ 评分警告/说明", expanded=False):
            for w in calibration.warnings:
                st.write(w)


# ============================================================
# 板块 2：4 个核心结论 tab
# ============================================================


def _render_rubric_overview(main_sections) -> None:
    core_titles = [
        ("📚 对标 Nature/Science 级文献及参数差距", ["对标 Nature"]),
        ("🧪 实验进展与完成度评估", ["实验进展"]),
        ("🧱 对项目实质性支撑评估", ["实质性支撑"]),
        ("🚀 改进建议", ["改进建议"]),
    ]
    tab_objs = st.tabs([t for t, _ in core_titles])
    for tab, (_, keys) in zip(tab_objs, core_titles):
        with tab:
            _, body = find_section(main_sections, *keys)
            if not body:
                st.info("（该章节未在报告中出现，已跳过）")
                continue
            st.markdown(_core_summary(keys[0], body) or "（该章节正文为空）")


def _core_summary(key: str, body: str) -> str:
    """按章节类型生成精简版 Markdown。"""
    if key == "对标 Nature":
        prelude, student_md, system_md, _ = split_literature_block(body)
        md = ""
        if prelude:
            md += "**研究方向概述**：\n\n" + prelude + "\n\n"
        if student_md:
            rows = [ln for ln in student_md.splitlines() if ln.strip().startswith("|")]
            if rows:
                md += "**📚 学生自引代表工作（取末行示例）**：\n\n" + rows[-1] + "\n\n"
        if system_md:
            rows = [ln for ln in system_md.splitlines() if ln.strip().startswith("|")]
            if rows:
                md += "**🔍 系统检索代表工作（取末行示例）**：\n\n" + rows[-1] + "\n\n"
        return md.strip()

    if key == "实验进展":
        lines = body.splitlines()
        keep = []
        count = 0
        for ln in lines:
            if re.match(r"^\s*[\*\-]\s*\*\*工作项名称\*\*", ln) or re.match(r"^\d+\.\s*\*\*", ln):
                count += 1
                if count > 3:
                    break
            keep.append(ln)
        return "\n".join(keep)

    if key == "实质性支撑":
        lines = body.splitlines()
        keep = []
        count = 0
        for ln in lines:
            if re.match(r"^\s*[\*\-]\s*\*\*工作\d+", ln):
                count += 1
                if count > 2:
                    break
            keep.append(ln)
        return "\n".join(keep)

    if key == "改进建议":
        keep = []
        in_p3 = False
        for ln in body.splitlines():
            if ln.startswith("### P3"):
                in_p3 = True
                continue
            if not in_p3:
                keep.append(ln)
        return "\n".join(keep)

    return body


# ============================================================
# 板块 3：完整分析报告（顺序渲染 + 对标拆分 + 附件折叠）
# ============================================================


def _render_full_report(main_sections, attachments) -> None:
    st.subheader("📝 完整分析报告")

    if not main_sections:
        return

    # 防御性：注入 CSS 字体优先级提示（不影响 Markdown 渲染，仅防止中文字体缺失导致方框）
    st.markdown(
        "<style>"
        ".stMarkdown, .stMarkdown p, .stMarkdown li, .stMarkdown h1, "
        ".stMarkdown h2, .stMarkdown h3, .stMarkdown td, .stMarkdown th {"
        "font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', "
        "'PingFang SC', 'Microsoft YaHei', 'WenQuanYi Zen Hei', "
        "'Hiragino Sans GB', Roboto, Helvetica, Arial, sans-serif !important;}"
        "</style>",
        unsafe_allow_html=True,
    )

    for title, body in main_sections:
        if not title:
            st.markdown(body.strip())
            continue
        if LIT_TITLE_KEY in title:
            st.markdown(f"## {title}")
            _render_literature_section(body)
        else:
            st.markdown(f"## {title}")
            st.markdown(body.strip())

    if attachments:
        with st.expander(
            f"📎 附件（共 {len(attachments)} 项，默认折叠）",
            expanded=False,
        ):
            for atitle, abody in attachments:
                st.markdown(f"## {atitle}")
                st.markdown(abody.strip())


def _render_literature_section(body: str) -> None:
    """对标文献章节：前导 + 学生自引/系统检索两个并排折叠 + 其他。"""
    prelude, student_md, system_md, other_md = split_literature_block(body)
    if prelude:
        st.markdown(prelude)
    c1, c2 = st.columns(2)
    with c1, st.expander(
        f"📚 学生自引文献（{student_md.count(chr(10)) + 1 if student_md else 0} 行）",
        expanded=True,
    ):
        if student_md:
            st.markdown(student_md)
        else:
            st.caption("（未提取到学生自引文献）")
    with c2, st.expander(
        f"🔍 系统检索文献（{system_md.count(chr(10)) + 1 if system_md else 0} 行）",
        expanded=True,
    ):
        if system_md:
            st.markdown(system_md)
        else:
            st.caption("（未注入系统检索文献）")
    if other_md:
        with st.expander("📎 其他对标材料", expanded=False):
            st.markdown(other_md)


# ============================================================
# 板块 4：注入文献 + 下载/复制
# ============================================================


def _render_retrieved_block(analysis: dict, zotero_key: str) -> None:
    opts = analysis.get("opts") or {}
    block = opts.get("retrieved_block")
    if block and zotero_key and analysis.get("status") == "done":
        with st.expander("📚 本次注入的 Zotero 系统文献", expanded=False):
            st.markdown(block)


def _render_downloads(report: str) -> None:

    student_name = (st.session_state.get("student_name") or "").strip() or "result"
    default_name = f"{student_name}_辩论分析报告"
    report_name = st.text_input(
        "导出文件名（无需扩展名）",
        value=default_name,
        key="report_filename",
        help="自定义下载文件名，扩展名自动添加。",
    )
    report_name = report_name.strip() or default_name

    st.markdown("<span id='report-start'></span>", unsafe_allow_html=True)
    if st.session_state.get("analysis", {}).get("copied"):
        st.success("✅ 报告已复制到剪贴板")
        st.session_state["analysis"]["copied"] = False

    html_report = (
        "<!DOCTYPE html>\n"
        "<html lang='zh-CN'>\n<head>\n"
        "<meta charset='utf-8'>\n"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>\n"
        "<title>辩论分析报告</title>\n"
        "</head>\n<body>\n"
        "<pre style='font-family:ui-monospace,monospace;white-space:pre-wrap;'>"
        + report.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        + "</pre>\n</body>\n</html>\n"
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button(
            "⬇️ 下载 Markdown 报告",
            data=report.encode("utf-8"),
            file_name=f"{report_name}.md",
            mime="text/markdown",
            width="stretch",
        )
    with c2:
        st.download_button(
            "🌐 下载 HTML 报告",
            data=html_report.encode("utf-8"),
            file_name=f"{report_name}.html",
            mime="text/html",
            width="stretch",
        )
    with c3:
        if st.button(
            "📋 复制报告",
            width="stretch",
            help="复制完整报告到剪贴板（点击后请在弹窗中授权）。",
            type="secondary",
            key="copy_report_btn",
        ):
            # 使用浏览器 Clipboard API；将报告内容以 JSON 注入到隐藏 <textarea>，
            # 借助 st.components.v1.html 触发 navigator.clipboard.writeText。
            import json

            import streamlit.components.v1 as components

            payload = json.dumps(report, ensure_ascii=False)
            components.html(
                f"""
                <!DOCTYPE html>
                <html lang='zh-CN'>
                <head><meta charset='utf-8'></head>
                <body>
                <script>
                (async () => {{
                    const text = {payload};
                    try {{
                        await navigator.clipboard.writeText(text);
                        const msg = document.createElement('div');
                        msg.textContent = '✅ 已复制 ' + text.length + ' 字符到剪贴板';
                        msg.style.cssText = 'color:#16a34a;font-size:14px;margin-top:6px;';
                        document.body.appendChild(msg);
                    }} catch (e) {{
                        const ta = document.createElement('textarea');
                        ta.value = text;
                        ta.style.cssText = 'position:fixed;top:-1000px;left:0;width:80%;height:200px;';
                        document.body.appendChild(ta);
                        ta.select();
                        try {{
                            document.execCommand('copy');
                            const msg = document.createElement('div');
                            msg.textContent = '✅ 已复制（降级方案） ' + text.length + ' 字符';
                            msg.style.cssText = 'color:#16a34a;font-size:14px;margin-top:6px;';
                            document.body.appendChild(msg);
                        }} catch (e2) {{
                            const msg = document.createElement('div');
                            msg.textContent = '❌ 复制失败：' + (e2.message || e2);
                            msg.style.cssText = 'color:#dc2626;font-size:14px;margin-top:6px;';
                            document.body.appendChild(msg);
                        }}
                        ta.remove();
                    }}
                }})();
                </script>
                </body>
                </html>
                """,
                height=60,
            )
            analysis = st.session_state.setdefault("analysis", {})
            analysis["copied"] = True
