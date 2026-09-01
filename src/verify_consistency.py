#!/usr/bin/env python3
"""
多报告评分一致性验证 + 与原始PPT比较审查（Report Quality Gates）

审查门（对应 skill: report-quality-gates）:
  门1: 完成度一致性 — 5.6惩罚明细"整体完成度" vs PPT slide2 自评价加权完成度 (偏差>15pp → FAIL, RF-1)
  门2: 双轨分数一致性 — 正文4.5总分 vs 5.6总分 (差>0.3 → FAIL, RF-2)
  门3: 角色分完整性 — 4.1-4.4 锚定解析, 12个角色分键必须齐全 (缺键 → FAIL, RF-3)
  门4: 文献来源标注 — 附件一必须同时含"学生自引"与"系统检索"标注与双表
  门5: 评分分布/TRL/异常 (原有)
"""

import os
import re
import sys
import glob
import json
import statistics

# 项目根目录（src/ 的上一级）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")
EXTRACTED_DATA = os.path.join(PROJECT_ROOT, "extracted_ppt_data.json")

DIMENSIONS = ["novelty", "feasibility", "experimentable", "impact"]
DIM_NAMES = ["新颖", "可行", "可实验", "影响"]
ROLES = ["m", "f", "e"]
DIM_MAP = {"新颖": "novelty", "可行": "feasibility", "可实验": "experimentable", "影响": "impact"}

PPT_EVAL_TO_PCT = {"优": 1.0, "良": 0.8, "中": 0.6, "差": 0.3}

completion_name_keywords = ("研究工作名称", "工作名称", "工作项", "实验名称")
completion_eval_keywords = ("自评价", "完成", "进度")


def parse_report_scores(md_content):
    """从校准段落解析每份报告的评分"""
    result = {
        "raw_combined": {},
        "adjusted": {},
        "penalties": {},
        "total": None,
        "trl": None,
        "confidence": None,
        "warnings": [],
    }

    calib_match = re.search(r'### 5\.6 评分校准.*?\n\n(.*?)(?=\n\n###|\n\n##|\Z)', md_content, re.DOTALL)
    if not calib_match:
        return None

    calib_text = calib_match.group(1)

    for dim, dim_name in zip(DIMENSIONS, DIM_NAMES):
        row_match = re.search(
            rf'\|\s*{dim_name}\s*\|\s*([\d.]+)\s*\|\s*([+\-—]?[\d.]*)\s*\|\s*([\d.]+)\s*\|\s*([A-Za-z+\-]+)\s*\|',
            calib_text
        )
        if row_match:
            result["raw_combined"][dim] = float(row_match.group(1))
            penalty_str = row_match.group(2)
            result["penalties"][dim] = 0.0 if penalty_str in ("—", "") else float(penalty_str)
            result["adjusted"][dim] = float(row_match.group(3))

    total_match = re.search(r'\|\s*\*\*总分\*\*\s*\|\s*—\s*\|\s*—\s*\|\s*\*\*([\d.]+)\*\*\s*\|\s*\*\*([A-Za-z+\-]+)\*\*', calib_text)
    if total_match:
        result["total"] = float(total_match.group(1))

    trl_match = re.search(r'Level\s*(\d+)', calib_text)
    if trl_match:
        result["trl"] = int(trl_match.group(1))

    conf_match = re.search(r'置信度\*\*[:：]\s*(\d+)%', calib_text)
    if conf_match:
        result["confidence"] = float(conf_match.group(1)) / 100

    warn_match = re.search(r'\*\*评分警告\*\*:\n((?:- .*\n?)+)', calib_text)
    if warn_match:
        result["warnings"] = [w.strip("- ").strip() for w in warn_match.group(1).strip().splitlines()]

    return result


def extract_overview_total(md_content):
    """门2: 从正文 4.5 综合评分总览 提取总分"""
    m = re.search(
        r'### 4\.5 综合评分总览.*?\|\s*\*\*总分\*\*\s*\|\s*\|\s*\|\s*\|\s*\*\*([\d.]+)\*\*\s*\|\s*\*\*([A-Za-z+\-]+)\*\*',
        md_content, re.DOTALL)
    return (float(m.group(1)), m.group(2)) if m else None


def extract_completion_from_penalty(md_content):
    """门1: 从 5.6 惩罚明细提取 feasibility 行的整体完成度"""
    m = re.search(r'-\s*feasibility:\s*整体完成度\S*\((\d+)%\)', md_content)
    return float(m.group(1)) / 100 if m else None


def extract_role_scores(md_content):
    """门3: 按 4.1-4.4 小节编号锚定解析, 返回 {dim_role: score} 与缺失维度"""
    scores = {}
    missing = []
    for idx, (dim_name, dim) in enumerate(zip(DIM_NAMES, DIMENSIONS), start=1):
        block = re.search(
            rf'### 4\.{idx}\s*[^（\n]*（[^）]*）(.*?)(?=\n### 4\.|\n### 5\.|\n## |\Z)',
            md_content, re.DOTALL)
        if not block:
            missing.append(dim)
            continue
        text = block.group(1)
        dim_scores = {}
        for role in ROLES:
            rm = re.search(rf'\|\s*{role.upper()}\s*\|\s*([\d.]+)(?:/10)?\s*\|', text)
            if rm:
                dim_scores[role] = float(rm.group(1))
        if len(dim_scores) == 3:
            for role, val in dim_scores.items():
                scores[f"{dim}_{role}"] = val
        else:
            missing.append(dim)
    return scores, missing


def extract_body_work_items(md_content):
    """门1b: 从正文二解析工作项名称列表 (兼容两种形态: **名称**： / **工作N：名称**)"""
    m = re.search(r'## 二、实验进展与完成度评估(.*?)(?=\n## 三、|\Z)', md_content, re.DOTALL)
    if not m:
        return []
    items = re.findall(r'^\d+\.\s*\*\*(?:工作\d+[：:]\s*)?(.+?)\*\*', m.group(1), re.MULTILINE)
    return [name.strip() for name in items]


def _bigrams(text):
    """提取文本 2-gram 集合 (用于模糊语义覆盖)"""
    chars = re.sub(r'[\s\(\)（）：:，,\-—/]', '', text)
    return {chars[i:i+2] for i in range(len(chars) - 1) if chars[i:i+2].strip()}


def _topic_coverage(ppt_name, body_items):
    """PPT 工作项名 vs 正文二各项 2-gram 覆盖率 (≥3 个命中视为已覆盖)"""
    target = _bigrams(ppt_name)
    if not target:
        return True
    body_grams = set()
    for b in body_items:
        body_grams |= _bigrams(b)
    hits = sum(1 for g in target if g in body_grams)
    return hits >= 3


def extract_ppt_work_items(ppt_data):
    """门1: 从 PPT slide2 形态自评价表提取 (名称, 评价) 列表"""
    items = []
    for slide in ppt_data.get("slides", []):
        for shape in slide.get("shapes", []):
            table = shape.get("table")
            if not table or len(table) < 2:
                continue
            header = [str(c).strip() for c in table[0]]
            joined = " ".join(header)
            has_name = any(k in joined for k in completion_name_keywords)
            has_eval = any(k in joined for k in completion_eval_keywords)
            if not (has_name and has_eval):
                continue
            eval_col = next((i for i, h in enumerate(header) if any(k in h for k in completion_eval_keywords)), None)
            name_col = next((i for i, h in enumerate(header) if "名称" in h or "工作" in h), 0)
            for row in table[1:]:
                if not any(str(c).strip() for c in row):
                    continue
                name = str(row[name_col]).strip() if name_col < len(row) else str(row[0]).strip()
                eval_label = str(row[eval_col]).strip() if eval_col is not None and eval_col < len(row) else ""
                items.append((name, eval_label))
    return items


def ppt_completion_avg(ppt_items):
    """门1: PPT 自评价加权平均完成度 (等权)"""
    pcts = [PPT_EVAL_TO_PCT.get(label, 0.5) for _, label in ppt_items if label]
    if not pcts:
        return None
    return sum(pcts) / len(pcts)


def extract_citation_labels(md_content):
    """门4: 检查附件一是否同时含学生自引/系统检索标注与双表 (表头可为 ### 或 ** 标记)"""
    has_student = "学生自引" in md_content
    has_retrieved = "系统检索" in md_content
    has_student_table = bool(re.search(r'#{2,4}\s*学生自引文献表|\*\*学生自引文献表\*\*', md_content))
    has_retrieved_table = bool(re.search(r'#{2,4}\s*检索补充文献表|\*\*检索补充文献表\*\*', md_content))
    return has_student, has_retrieved, has_student_table, has_retrieved_table


def main():
    with open(EXTRACTED_DATA, "r", encoding="utf-8") as f:
        all_ppt = json.load(f)

    md_files = sorted(glob.glob(os.path.join(REPORTS_DIR, "*_辩论分析报告.md")))
    if not md_files:
        print("❌ 未找到报告文件")
        sys.exit(1)

    print(f"共找到 {len(md_files)} 份报告\n")
    print("=" * 90)

    all_data = {}
    parse_failures = []

    for path in md_files:
        name = os.path.basename(path).replace("_辩论分析报告.md", "")
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        data = parse_report_scores(content)
        if data is None:
            parse_failures.append(name)
            continue

        data["overview_total"] = extract_overview_total(content)
        data["completion_report"] = extract_completion_from_penalty(content)
        data["role_scores"], data["role_missing"] = extract_role_scores(content)
        data["body_items"] = extract_body_work_items(content)
        data["citation_labels"] = extract_citation_labels(content)

        ppt_key = next((k for k in all_ppt if name in k.replace(".pptx", "").replace(".ppt", "")), None)
        data["ppt_items"] = extract_ppt_work_items(all_ppt[ppt_key]) if ppt_key else []
        data["ppt_key"] = ppt_key

        all_data[name] = data

    if parse_failures:
        print(f"⚠️ 解析失败 ({len(parse_failures)}): {', '.join(parse_failures)}\n")

    if not all_data:
        print("❌ 没有可解析的报告")
        sys.exit(1)

    print(f"{'学生':<12} {'总分6':<7} {'总分4.5':<7} {'完成度P':<7} {'完成度R':<7} {'角色分':<6} {'引标':<5} {'警告'}")
    print("-" * 90)

    totals = []
    dim_adjusted = {d: [] for d in DIMENSIONS}
    gate_failures = []

    comp_diffs = []
    dual_diffs = []

    for name, data in sorted(all_data.items()):
        total = data["total"] or 0
        totals.append(total)
        for d in DIMENSIONS:
            if d in data["adjusted"]:
                dim_adjusted[d].append(data["adjusted"][d])

        ov = data["overview_total"]
        ov_str = f"{ov[0]:.2f}" if ov else "-"

        ppt_comp = ppt_completion_avg(data["ppt_items"])
        comp_p = f"{ppt_comp:.0%}" if ppt_comp is not None else "-"
        comp_r_str = f"{data['completion_report']:.0%}" if data["completion_report"] is not None else "-"

        role_str = f"{len(data['role_scores'])}/12" if data["role_scores"] else "-"
        cit = data["citation_labels"]
        cit_str = "✓" if cit[0] and cit[1] else "✗"

        warn_str = f"{len(data['warnings'])}" if data["warnings"] else "0"

        print(f"{name:<12} {total:<7.2f} {ov_str:<7} {comp_p:<7} {comp_r_str:<7} {role_str:<6} {cit_str:<5} {warn_str}")

        # 门1: 完成度一致性
        if ppt_comp is not None and data["completion_report"] is not None:
            diff = abs(ppt_comp - data["completion_report"])
            comp_diffs.append(diff)
            if diff > 0.15:
                gate_failures.append(f"{name}: 门1完成度偏差 {diff:.0%} (PPT自评价 {ppt_comp:.0%} vs 5.6 {data['completion_report']:.0%}) — 疑似文献表污染(RF-1)")

        # 门1b: 工作项覆盖 (PPT 工作项应出现在正文二, 2-gram 模糊匹配容忍 LLM 改写)
        if data["ppt_items"]:
            uncovered = [n for n, _ in data["ppt_items"] if n and not _topic_coverage(n, data["body_items"])]
            if len(uncovered) >= 2 or (len(uncovered) == 1 and len(data["ppt_items"]) >= 3):
                gate_failures.append(f"{name}: 门1b正文二未覆盖PPT工作项 {len(uncovered)}/{len(data['ppt_items'])} 个: {uncovered[0][:20]}...")

        # 门2: 双轨分数
        if ov is not None and data["total"] is not None:
            diff = abs(ov[0] - data["total"])
            dual_diffs.append(diff)
            if diff > 0.3:
                gate_failures.append(f"{name}: 门2双轨分数差 {diff:.2f} (4.5总分 {ov[0]} vs 5.6总分 {data['total']}) — 正文与校准不一致(RF-2)")

        # 门3: 角色分完整性
        if data["role_missing"]:
            gate_failures.append(f"{name}: 门3缺失角色分维度 {data['role_missing']} — 提取器顺序脆弱(RF-3)")

        # 门4: 文献来源标注
        if not (cit[0] and cit[1] and cit[2] and cit[3]):
            gate_failures.append(f"{name}: 门4文献来源标注缺失 (自引{int(cit[0])}/检索{int(cit[1])}/自引表{int(cit[2])}/检索表{int(cit[3])})")

    print("=" * 90)

    print("\n📊 总体统计:")
    print(f"  总分: mean={statistics.mean(totals):.2f}, median={statistics.median(totals):.2f}, "
          f"min={min(totals):.2f}, max={max(totals):.2f}, std={statistics.stdev(totals):.2f}")

    for d, name in zip(DIMENSIONS, DIM_NAMES):
        vals = dim_adjusted[d]
        if vals:
            print(f"  {name}: mean={statistics.mean(vals):.2f}, "
                  f"min={min(vals):.2f}, max={max(vals):.2f}, std={statistics.stdev(vals):.2f}")

    if comp_diffs:
        print(f"  门1完成度偏差: mean={statistics.mean(comp_diffs):.1%}, max={max(comp_diffs):.1%}")
    if dual_diffs:
        print(f"  门2双轨分数差: mean={statistics.mean(dual_diffs):.2f}, max={max(dual_diffs):.2f}")

    print("\n🔍 一致性检查:")

    issues = []

    if statistics.stdev(totals) > 1.5 and len(totals) > 5:
        issues.append(f"总分标准差 {statistics.stdev(totals):.2f} 过大，评分可能不稳定")
    elif statistics.stdev(totals) < 0.3 and len(totals) > 5:
        issues.append(f"总分标准差 {statistics.stdev(totals):.2f} 过小，可能缺乏区分度")

    if statistics.mean(totals) > 8.0:
        issues.append(f"平均总分 {statistics.mean(totals):.2f} 偏高，存在评分膨胀风险")
    elif statistics.mean(totals) < 4.0:
        issues.append(f"平均总分 {statistics.mean(totals):.2f} 偏低，存在评分过严风险")

    for d, name in zip(DIMENSIONS, DIM_NAMES):
        vals = dim_adjusted[d]
        if vals:
            dim_std = statistics.stdev(vals)
            if dim_std < 0.5 and len(vals) > 5:
                issues.append(f"{name}维度标准差 {dim_std:.2f} 过小，维度间区分度不足")

    trls = [d["trl"] for d in all_data.values() if d["trl"]]
    if trls:
        trl_dist = {t: trls.count(t) for t in sorted(set(trls))}
        print(f"  TRL 分布: {trl_dist}")
        if len(set(trls)) <= 1:
            issues.append(f"所有报告 TRL 均为 {trls[0]}，缺乏区分度")
    else:
        issues.append("未能从任何报告中提取 TRL 等级")

    print("\n📄 报告完整性:")
    for name, data in sorted(all_data.items()):
        incomplete = []
        for d in DIMENSIONS:
            if d not in data["adjusted"] or d not in data["raw_combined"]:
                incomplete.append(d)
        if data["total"] is None:
            incomplete.append("总分")
        if data["role_missing"]:
            incomplete.append(f"角色分缺{data['role_missing']}")
        if incomplete:
            print(f"  ⚠️ {name}: 缺失 {', '.join(incomplete)}")

    print("\n⚠️ 异常检测:")
    for name, data in sorted(all_data.items()):
        for d, dim_name in zip(DIMENSIONS, DIM_NAMES):
            adj = data["adjusted"].get(d)
            raw = data["raw_combined"].get(d)
            if adj is None or raw is None:
                continue
            diff = adj - raw
            if diff > 1.0:
                print(f"  {name}: {dim_name} 调整后({adj:.1f})远超原始分({raw:.1f})，检查惩罚逻辑")

    if gate_failures:
        print("\n❌ 质量门失败:")
        for gf in gate_failures:
            print(f"  - {gf}")
    else:
        print("\n✅ 全部质量门通过")

    if issues:
        print("\n❌ 发现潜在问题:")
        for issue in issues:
            print(f"  - {issue}")
    else:
        print("\n✅ 未发现明显一致性问题")

    print(f"\n{'='*90}")
    print(f"总计: {len(all_data)} 份报告通过解析 | 质量门失败: {len(gate_failures)} 项")


if __name__ == "__main__":
    main()