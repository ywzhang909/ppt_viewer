#!/usr/bin/env python3
"""
离线重算全部报告 5.6 评分校准段（不调用 LLM）

从报告正文提取原始分，用 slides_to_sections 适配器 + 修复后的
有界加法校准公式重算惩罚与调整分，替换旧校准段。
"""

import glob
import json
import os
import re

from src.pipeline.generate_md_reports import ppt_to_text
from src.pipeline.scoring_engine import (
    _generate_calibration_section_v2,
    calculate_dynamic_penalties,
    calibrate_scores_v2,
    extract_scores_from_json_or_markdown,
    slides_to_sections,
)

# 项目根目录（src/ 的上一级）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACTED_DATA = os.path.join(PROJECT_ROOT, "extracted_ppt_data.json")
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")


def extract_student_name(fname):
    name = fname.replace(".pptx", "")
    name = re.sub(r"^\d{4}", "", name)
    name = re.sub(r"学生中期汇报[-_]?", "", name)
    name = re.sub(r"中期汇报[-_]?", "", name)
    name = re.sub(r"\(\d+\)$", "", name)
    return name.strip()


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="离线重算报告 5.6 评分校准段（不调用 LLM）"
    )
    parser.add_argument(
        "--students", "-s", nargs="*", help="指定学生姓名（部分匹配），不指定则处理全部"
    )
    args = parser.parse_args()

    with open(EXTRACTED_DATA, encoding="utf-8") as f:
        all_data = json.load(f)

    md_files = {
        os.path.basename(p): p
        for p in glob.glob(os.path.join(REPORTS_DIR, "*_辩论分析报告.md"))
    }

    updated = 0
    skipped = []
    for fname, data in all_data.items():
        name = extract_student_name(fname)
        if args.students and not any(s in name for s in args.students):
            continue
        safe_name = re.sub(r"[^\w\u4e00-\u9fa5]", "_", name)
        report_basename = f"{safe_name}_辩论分析报告.md"
        report_path = md_files.get(report_basename)

        if not report_path:
            skipped.append((name, "报告文件不存在"))
            continue

        with open(report_path, encoding="utf-8") as f:
            md_content = f.read()

        raw_scores = extract_scores_from_json_or_markdown(md_content)
        if len(raw_scores) < 12:
            skipped.append((name, f"仅提取到{len(raw_scores)}个原始分"))
            continue

        sections = slides_to_sections(data)
        ppt_text = ppt_to_text(data)
        penalty_config = calculate_dynamic_penalties(sections, ppt_text)
        result = calibrate_scores_v2(raw_scores, penalty_config)

        new_calib = _generate_calibration_section_v2(result)

        marker = "### 5.6 评分校准"
        idx = md_content.find(marker)
        if idx == -1:
            skipped.append((name, "未找到5.6校准段"))
            continue

        head = md_content[:idx].rstrip()
        new_md = head + "\n\n" + new_calib + "\n"

        with open(report_path, "w", encoding="utf-8") as f:
            f.write(new_md)

        penalties_str = ", ".join(
            f"{d}:{result.penalties.get(d, 0):+.1f}"
            for d in ["novelty", "feasibility", "experimentable", "impact"]
        )
        print(
            f"✅ {name:<8} 总分{result.total_score:>5.2f}({result.total_grade}) "
            f"TRL{result.trl_evaluation.level if result.trl_evaluation else '?'} "
            f"惩罚[{penalties_str}]"
        )
        updated += 1

    print(f"\n更新: {updated} 份，跳过: {len(skipped)} 份")
    for name, reason in skipped:
        print(f"  ⚠️ {name}: {reason}")


if __name__ == "__main__":
    main()
