#!/usr/bin/env python3
"""
批量生成中期汇报辩论分析 MD 报告 — v9.2 结构化格式版

按 report_data_v9.2.json 的组织格式输出：
  一、对标 Nature/Science 级文献及参数差距
  二、实验进展与完成度评估
  三、对项目实质性支撑评估
  四、四维 Rubric 多角色辩论评分（含惩罚明细）
  五、辩论共识与分歧
  六、改进建议
  七、风险提示
  附件一~五（文献对标详情、评分详情、进展详情、支撑评估、下阶段建议）
"""

import json
import os
import re
import sys
import time

from src.clients.llm_client import LLMClient
from src.pipeline.reference_library import format_retrieved_block, select_references
from src.pipeline.scoring_engine import (
    STRUCTURED_SCORING_PROMPT,
    apply_scoring_engine_v2,
    slides_to_sections,
)
from src.utils.logger import logger

# 项目根目录（src/ 的上一级），数据/配置在此目录下
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACTED_DATA = os.path.join(PROJECT_ROOT, "extracted_ppt_data.json")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "reports")

# ============================================================
# 提示词模板
# ============================================================

SYSTEM_PROMPT = (
    """\
你是一位资深的学术评审专家，专门负责研究生中期进展汇报的多Agent辩论分析。

三个评审角色：
1. M（严谨方法论者 Methodologist）— 专挑方法与实验设计漏洞，宁低不高
2. F（前沿趋势派 Frontier）— 关注新颖性与领域影响力天花板，宁高不高
3. E（务实工程师 Engineer）— 审视可行性与实现成本，宁低不高

四维 Rubric 评分维度：
- 新颖（Novelty）: 研究方向的创新程度，1-10分
- 可行（Feasibility）: 技术路线的可实现性，1-10分
- 可实验/可编码（Experimentable）: 实验/代码的可操作性，1-10分
- 影响（Impact）: 预期学术/应用影响力，1-10分

等级对应：A+(9.5-10), A(9.0-9.4), A-(8.5-8.9), B+(8.0-8.4), B(7.5-7.9), B-(7.0-7.4), C+(6.5-6.9), C(6.0-6.4), C-(5.5-5.9), D(5.0-5.4), F(<5.0)

综合分计算：M×0.35 + F×0.30 + E×0.35
总分计算：四维加权等权平均

你的对标文献分析必须参考近3年（2023-2025）Nature/Science 及顶刊文献，必须包含：
- 每篇文献的具体出处（期刊、年份、卷期）
- 关键技术指标对比（如 RMSE、SSIM、PSNR、实时性等）
- 本工作与文献的差距/优势分析

文献来源标注（强制）：
- 输入中"【学生自引】"标记的文献来自学生 PPT，报告中必须标注为"学生自引"，并保留其等级列（国际代表1/2、国内代表1）与参数比较；不得改写为"检索获得"。
- 输入中"【系统检索获得】"标记的文献来自系统文献库检索，报告中必须标注为"系统检索获得"。
- 附件一必须包含两个独立表格：学生自引文献表（含等级+参数）、检索补充文献表（标注来源）；参考文献列表每篇标注【学生自引】或【系统检索】。

输出要求：
- 严格使用 Markdown 格式
- 每个角色的评分必须给出具体理由
- 三个角色的评分必须有明显差异（体现辩论）
- 必须给出明确的改进建议"""
    + STRUCTURED_SCORING_PROMPT
)

USER_TEMPLATE = """\
请根据以下学生中期汇报 PPT 内容，生成一份完整的 v9.2 结构化辩论分析报告。

## 学生信息
{student_info}

## PPT 内容
{ppt_content}

{student_citations_block}

{retrieved_block}

## 输出格式（Markdown，必须严格按此结构）

# {student_name} 中期汇报辩论分析报告

## 一、对标 Nature/Science 级文献及参数差距
- 汇报人基本信息
- 研究方向概述
- 分析方法说明

### 对标文献及参数差距
| 对标方向 | 国际/国内代表工作 | 本工作预期/现状 | 差距/优势分析 |
| :--- | :--- | :--- | :--- |
| (对标维度) | (期刊年份+指标) | (本工作指标) | (差距/优势+理由) |

## 二、实验进展与完成度评估
逐项列出工作项，使用以下格式：
1.  **工作项名称**：
    *   **状态**：已完成/进行中/未开始
    *   **细节**：具体进展描述
    *   **完成度**：XX%

**总体评价**：当前所处阶段（TRL X，概念验证/实验室验证等）与核心难点。

## 三、对项目实质性支撑评估
*   **工作1：XX（核心工作）**
    *   **支撑力度**：强/中/弱
    *   **风险**：具体风险描述
*   **工作2：XX（支撑工作）**
    *   **支撑力度**：强/中/弱
    *   **风险**：具体风险描述

## 四、四维 Rubric 多角色辩论评分

### 4.1 新颖性（Novelty）
| 角色 | 评分 | 观点 |
|------|------|------|
| M | X/10 | 观点（必须包含对标文献对比） |
| F | X/10 | 观点 |
| E | X/10 | 观点 |
**综合评分**: X.X/10 (等级)

### 4.2 可行性（Feasibility）
（同上格式，M必须指出实验设计漏洞）

### 4.3 可实验性（Experimentable）
（同上格式）

### 4.4 影响力（Impact）
（同上格式）

### 4.5 综合评分总览
| 维度 | M（方法论） | F（前沿派） | E（工程师） | 综合 | 等级 |
|------|-----------|-----------|-----------|------|------|
| 新颖 | X | X | X | X.X | X |
| 可行 | X | X | X | X.X | X |
| 可实验 | X | X | X | X.X | X |
| 影响 | X | X | X | X.X | X |
| **总分** | | | | **X.X** | **X** |

*(注：综合分 = M×0.35 + F×0.30 + E×0.35)*

## 五、辩论共识与分歧
*   **共识**：
    1.  ...
*   **分歧**：
    1.  ...

## 六、改进建议
### P1 — 优先推进（1-2个月）
### P2 — 一般推进（2-4个月）
### P3 — 后续完善

## 七、风险提示
1.  **风险名称**：
    *   **风险**：描述
    *   **应对**：策略

## 附件一：PPT文献与真实对标详情
包含：报告内容概况（总字数、表格数、实验/仿真✓）、研究工作表格、**学生自引文献表**（仅收录学生PPT中出现的文献，保留等级列如"国际代表1/2、国内代表1"及对应参数比较，标注来源="学生自引"）、**检索补充文献表**（仅收录系统检索提供的文献，标注来源="系统检索获得"）、性能指标对比表格、参考文献列表（每篇须标注【学生自引】或【系统检索】来源）。**严禁将学生自引文献与检索文献混在同一张表格，严禁把学生自引文献标注为检索所得。**

## 附件二：四维多角色辩论 Rubric 评分详情
包含：评分总览表格、各维度辩论详情（角色+观点+评分+辩论要点）、关键调整项表格（惩罚项+分值+证据）。

## 附件三：项目进展详情表（含具体工作量评估）
包含：工作内容评估（实验工作量✓得分、仿真工作量✓得分、文档质量）、已确认进展列表、待补充/待完善列表、建议完成度提升方向表格。

## 附件四：对装置实质性支撑评估详表
包含：维度、支撑力度、具体说明 表格。

## 附件五：下阶段工作建议
包含：P0紧急/ P1重要/ P2常规 建议表格、评分提升路径。"""


def extract_student_info(ppt_data):
    """从 PPT 数据中提取学生信息"""
    info_lines = []
    for slide in ppt_data["slides"][:3]:
        for shape in slide["shapes"]:
            if "text" in shape:
                for t in shape["text"]:
                    if any(
                        kw in t
                        for kw in [
                            "姓名",
                            "专业",
                            "导师",
                            "指导",
                            "毕业",
                            "入学",
                            "实验室",
                            "单位",
                        ]
                    ):
                        info_lines.append(t)
                    elif re.match(r"^[\u4e00-\u9fa5]{2,4}$", t.strip()) and "姓名" not in "\n".join(
                        info_lines
                    ):
                        info_lines.append(f"姓名：{t.strip()}")
    return "\n".join(info_lines) if info_lines else "（未能自动提取学生信息，请从PPT内容中识别）"


def ppt_to_text(ppt_data):
    """将 PPT 数据转换为可读文本"""
    lines = []
    for slide in ppt_data["slides"]:
        lines.append(f"--- 第 {slide['slide_num']} 页 ---")
        for shape in slide["shapes"]:
            if "text" in shape:
                for t in shape["text"]:
                    lines.append(t)
            if "table" in shape:
                for row in shape["table"]:
                    lines.append(" | ".join(row))
        lines.append("")
    return "\n".join(lines)


# 学生 PPT 自引文献表的识别关键词（表头命中即判定为学生自引文献）
_CITATION_HEADER_KEYWORDS = ("发表期刊", "代表性研究", "近3年", "近5年")


def extract_student_citations(ppt_data):
    """从 PPT 表格中提取学生自引文献（含等级列与参数列），返回结构化块"""
    blocks = []
    for slide in ppt_data.get("slides", []):
        for shape in slide.get("shapes", []):
            table = shape.get("table")
            if not table or len(table) < 2:
                continue
            header = [str(c).strip() for c in table[0]]
            joined = " ".join(header)
            # 仅识别文献对标类表格：表头含期刊/代表性研究等关键词，或任一单元格含期刊发表形态
            is_citation = any(kw in joined for kw in _CITATION_HEADER_KEYWORDS)
            if not is_citation:
                for row in table[1:]:
                    if any(
                        re.search(
                            r"(Nature|Science|Optica|Photon|Light|Laser|IEEE|ACS|PhotoniX|Advanced)",
                            str(c),
                        )
                        for c in row
                    ):
                        is_citation = True
                        break
            if not is_citation:
                continue
            rows = []
            for row in table[1:]:
                cells = [str(c).strip() for c in row]
                if any(cells):
                    rows.append(cells)
            if rows:
                blocks.append({"slide": slide.get("slide_num"), "header": header, "rows": rows})
    return blocks


def format_student_citations_block(blocks, student_name):
    """将学生自引文献块格式化为提示词注入块（明确标注来源为学生PPT）"""
    if not blocks:
        return "（学生 PPT 中未检测到自引文献表）"
    lines = [
        f"## 【学生自引】文献（以下文献来自 **{student_name}** 的 PPT 表格，"
        "报告中必须标注为'学生自引'，且保留对应等级列与参数比较，不得归为检索所得）",
        "",
    ]
    for b in blocks:
        lines.append(f"### 学生PPT第 {b['slide']} 页文献表")
        lines.append("| " + " | ".join(b["header"]) + " |")
        lines.append("|" + "---|" * len(b["header"]))
        for row in b["rows"]:
            cells = row + [""] * (len(b["header"]) - len(row))
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)


def generate_report(
    client,
    student_name,
    ppt_data,
    system_prompt=None,
    user_template=None,
    retrieved_block=None,
    progress_cb=None,
    log_cb=None,
):
    """
    为单个学生生成 v9.2 结构化辩论分析报告。

    Args:
        client: LLM 客户端实例
        student_name: 学生姓名
        ppt_data: 幻灯片 JSON 结构
        system_prompt: 完整系统提示词（含评分段）；默认使用模块级 SYSTEM_PROMPT
        user_template: 用户模板（含 {student_name} 等占位符）；默认使用模块级 USER_TEMPLATE
        retrieved_block: 外部检索文献注入块。None=使用内置文献库检索（CLI 默认）;
            显式字符串（含空串）则原样注入（空串=不注入系统检索文献，仅用 PPT 自引）。
        progress_cb: 可选回调 progress_cb(stage: str, fraction: float)，用于前端进度提示。
        log_cb: 可选回调 log_cb(chunk: str, is_reasoning: bool)，用于把 LLM 实时输出
            推送到前端滚动日志框。None=保持原有非流式行为。

    Returns:
        v9.2 结构化 Markdown 报告字符串
    """
    logger.info(
        "generate_report start: student={}, slides={}",
        student_name,
        len(ppt_data.get("slides", [])),
    )
    if system_prompt is None:
        system_prompt = SYSTEM_PROMPT
    if user_template is None:
        user_template = USER_TEMPLATE

    student_info = extract_student_info(ppt_data)
    ppt_text = ppt_to_text(ppt_data)
    logger.debug("ppt_text length={}", len(ppt_text))

    if len(ppt_text) > 8000:
        ppt_text = ppt_text[:8000] + "\n\n[... 内容已截断，保留核心信息 ...]"
        logger.warning("ppt_text truncated to 8000 chars")

    if progress_cb:
        progress_cb("解析 PPT 内容...", 0.05)

    if retrieved_block is None:
        selected_refs = select_references(ppt_text)
        logger.debug("selected_refs count={}", len(selected_refs))
        retrieved_block = format_retrieved_block(selected_refs)
    student_citations = extract_student_citations(ppt_data)
    student_citations_block = format_student_citations_block(student_citations, student_name)
    logger.debug("student_citations count={}", len(student_citations))

    if progress_cb:
        progress_cb("整合文献来源...", 0.15)

    user_msg = user_template.format(
        student_name=student_name,
        student_info=student_info,
        ppt_content=ppt_text,
        student_citations_block=student_citations_block,
        retrieved_block=retrieved_block,
    )

    for attempt in range(3):
        max_t = 12288 if attempt == 0 else 16384
        if progress_cb:
            progress_cb("调用 LLM 生成辩论分析报告...", 0.2 + 0.4 * attempt / 3)
        if log_cb is not None:
            if progress_cb:
                progress_cb("调用 LLM 生成辩论分析报告（流式日志）...", 0.2 + 0.4 * attempt / 3)
            try:
                content_parts: list = []
                for chunk, is_reasoning in client.chat_stream_with_role(
                    user_message=user_msg,
                    system=system_prompt,
                    max_tokens=max_t,
                    temperature=0.7,
                ):
                    if is_reasoning:
                        if log_cb:
                            log_cb(chunk, True)
                        continue
                    content_parts.append(chunk)
                    log_cb(chunk, False)
                content = "".join(content_parts).strip()
            except Exception as e:
                logger.error("LLM stream error attempt={}: {}", attempt + 1, e)
                continue
        else:
            try:
                result = client.chat(
                    user_message=user_msg,
                    system=system_prompt,
                    max_tokens=max_t,
                    temperature=0.7,
                    enable_thinking=False,
                )
                content = (result["content"] or "").strip()
            except Exception as e:
                logger.error("LLM chat error attempt={}: {}", attempt + 1, e)
                continue
        if content and len(content) > 500:
            stripped = content.lstrip()
            is_json_only = stripped.startswith(("{", "```json"))
            has_main_sections = (
                "## 一、" in content
                or "## 二、" in content
                or "对标 Nature" in content
                or "Rubric" in content
            )
            if is_json_only and not has_main_sections:
                logger.warning("LLM 仅返回评分 JSON，缺少报告主体，重试 attempt={}", attempt + 1)
                continue
            has_student_citations = "学生自引" in content
            has_system_refs = "系统检索" in content or "系统检索获得" in content
            if not has_student_citations and not has_system_refs and attempt < 2:
                logger.warning("附件一缺少文献来源标注，重试 attempt={}", attempt + 1)
                continue
            if progress_cb:
                progress_cb("报告生成完成...", 0.85)
            logger.info("generate_report done: content_len={}", len(content))
            return content
        print(f"  [retry {attempt + 1}] content={len(content)} chars", file=sys.stderr)

    return "# 分析失败\n\nLLM 未能生成有效内容，请检查模型配置。"


def main():
    import argparse

    parser = argparse.ArgumentParser(description="批量生成 v9.2 结构化中期汇报辩论分析 MD 报告")
    parser.add_argument("--config", "-c", help="LLM 配置文件路径")
    parser.add_argument(
        "--students", "-s", nargs="*", help="指定学生姓名（部分匹配），不指定则处理全部"
    )
    parser.add_argument("--output-dir", "-o", default=OUTPUT_DIR, help="输出目录")
    parser.add_argument("--dry-run", action="store_true", help="仅显示将处理的学生，不实际调用 LLM")
    parser.add_argument(
        "--samples",
        type=int,
        default=1,
        help="每位学生采样次数（>1 取平均，增强稳定性）",
    )
    args = parser.parse_args()

    with open(EXTRACTED_DATA, encoding="utf-8") as f:
        all_data = json.load(f)

    client = LLMClient(config_path=args.config or os.path.join(PROJECT_ROOT, "llm_config.json"))
    if not client.health_check():
        print("❌ LLM 不可达，请检查配置", file=sys.stderr)
        sys.exit(1)

    print(f"✅ LLM 就绪: {client.model} @ {client.base_url}")

    students = {}
    for fname, data in all_data.items():
        name = fname.replace(".pptx", "")
        name = re.sub(r"^\d{4}", "", name)
        name = re.sub(r"学生中期汇报[-_]?", "", name)
        name = re.sub(r"中期汇报[-_]?", "", name)
        name = re.sub(r"\(\d+\)$", "", name)
        name = name.strip()

        if args.students:
            if any(s in name for s in args.students):
                students[name] = data
        else:
            students[name] = data

    print(f"\n将处理 {len(students)} 位学生:")
    for name in students:
        print(f"  - {name}")

    if args.dry_run:
        return

    os.makedirs(args.output_dir, exist_ok=True)

    success_count = 0
    for i, (name, data) in enumerate(students.items(), 1):
        print(f"\n[{i}/{len(students)}] 正在生成 {name} 的报告...")
        try:
            report = generate_report(client, name, data)
            samples = [report]
            if args.samples > 1:
                for s in range(args.samples - 1):
                    samples.append(generate_report(client, name, data))
                report = max(samples, key=len)

            calibrated_report, calibration_result = apply_scoring_engine_v2(
                report,
                slides_to_sections(data),
                ppt_to_text(data),
                multiple_samples=samples if len(samples) > 1 else None,
            )

            safe_name = re.sub(r"[^\w\u4e00-\u9fa5]", "_", name)
            output_path = os.path.join(args.output_dir, f"{safe_name}_辩论分析报告.md")
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(calibrated_report)

            print(
                f"  ✅ 已保存: {output_path} (校准后总分: {calibration_result.total_score}, 置信度: {calibration_result.confidence:.0%}, 采样数: {len(samples)})"
            )
            success_count += 1

            if calibration_result.warnings:
                for w in calibration_result.warnings:
                    print(f"  ⚠️ {w}")

            if i < len(students):
                time.sleep(1)

        except Exception as e:
            print(f"  ❌ 失败: {e}", file=sys.stderr)

    print(f"\n{'=' * 50}")
    print(f"完成: {success_count}/{len(students)} 份报告已生成")
    print(f"输出目录: {args.output_dir}")


if __name__ == "__main__":
    main()
