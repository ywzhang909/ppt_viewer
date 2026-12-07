#!/usr/bin/env python3
"""
评分引擎 v2 — 公正性、稳定性、正确性增强版

改进点:
  1. 公正性: 部分完成度评分、内容复杂度归一化、跨学生基准对比
  2. 稳定性: 结构化 JSON 输出、多次采样平均、置信度评分
  3. 正确性: 多信号 TRL 推断、动态惩罚权重、LLM 评分验证
"""

import json
import re
import statistics
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from src.utils.logger import logger

# ============================================================
# 等级映射表
# ============================================================

GRADE_THRESHOLDS = [
    (9.5, "A+"),
    (9.0, "A"),
    (8.5, "A-"),
    (8.0, "B+"),
    (7.5, "B"),
    (7.0, "B-"),
    (6.5, "C+"),
    (6.0, "C"),
    (5.5, "C-"),
    (5.0, "D"),
    (0.0, "F"),
]


def score_to_grade(score: float) -> str:
    for threshold, grade in GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "F"


# ============================================================
# TRL (Technology Readiness Level) 增强推断
# ============================================================


class TRLEvidence(Enum):
    LITERATURE = "literature"
    SIMULATION = "simulation"
    PROTOTYPE = "prototype"
    EXPERIMENT = "experiment"
    SYSTEM_INTEGRATION = "system_integration"
    FIELD_TEST = "field_test"


@dataclass
class TRLEvaluation:
    level: int
    confidence: float
    evidence: List[TRLEvidence]
    reasoning: str


TRL_SIGNAL_PATTERNS = {
    TRLEvidence.LITERATURE: [r"文献", r"调研", r"综述", r"review", r"survey"],
    TRLEvidence.SIMULATION: [r"仿真", r"模拟", r"计算", r"建模", r"simulation", r"RCWA"],
    TRLEvidence.PROTOTYPE: [r"原型", r"原理验证", r"proof.{0,5}concept", r"PoC"],
    TRLEvidence.EXPERIMENT: [r"实验", r"测量", r"测试", r"数据采集", r"光路搭建", r"experiment"],
    TRLEvidence.SYSTEM_INTEGRATION: [r"系统集成", r"联调", r"整机", r"系统.{0,5}搭建"],
    TRLEvidence.FIELD_TEST: [r"外场", r"实地", r"野外", r"现场", r"field.{0,5}test"],
}

TRL_LEVEL_MAP = {
    TRLEvidence.LITERATURE: 2,
    TRLEvidence.SIMULATION: 3,
    TRLEvidence.PROTOTYPE: 3,
    TRLEvidence.EXPERIMENT: 4,
    TRLEvidence.SYSTEM_INTEGRATION: 6,
    TRLEvidence.FIELD_TEST: 7,
}


def infer_trl_advanced(sections: List[Dict], ppt_content: str = "") -> TRLEvaluation:
    """
    多信号 TRL 推断，返回置信度和证据链
    """
    evidence_scores = {e: 0 for e in TRLEvidence}
    evidence_details = {e: [] for e in TRLEvidence}

    all_text = " ".join(
        [" ".join(str(c) for row in section.get("rows", []) for c in row) for section in sections]
    )
    all_text += " " + ppt_content[:3000]

    for evidence_type, patterns in TRL_SIGNAL_PATTERNS.items():
        for pattern in patterns:
            matches = re.findall(pattern, all_text, re.IGNORECASE)
            if matches:
                evidence_scores[evidence_type] += len(matches)
                evidence_details[evidence_type].append(f"{pattern}: {len(matches)}次")

    detected_evidence = [e for e, score in evidence_scores.items() if score > 0]

    if not detected_evidence:
        return TRLEvaluation(level=1, confidence=0.3, evidence=[], reasoning="未检测到明确证据")

    max_level = max(TRL_LEVEL_MAP.get(e, 1) for e in detected_evidence)
    primary_evidence = max(detected_evidence, key=lambda e: evidence_scores[e])

    confidence = min(
        0.95, 0.5 + 0.1 * len(detected_evidence) + 0.05 * evidence_scores[primary_evidence]
    )
    reasoning_parts = [f"主要证据: {primary_evidence.value}({evidence_scores[primary_evidence]}次)"]
    if len(detected_evidence) > 1:
        reasoning_parts.append(
            f"辅助证据: {', '.join(e.value for e in detected_evidence if e != primary_evidence)}"
        )

    return TRLEvaluation(
        level=max_level,
        confidence=confidence,
        evidence=detected_evidence,
        reasoning="; ".join(reasoning_parts),
    )


# ============================================================
# 部分完成度评分（公正性增强）
# ============================================================

SELF_EVAL_TO_PCT = {
    "优": 1.0,
    "良": 0.8,
    "中": 0.6,
    "差": 0.3,
    "完成": 1.0,
    "已完成": 1.0,
    "进行中": 0.5,
    "初步": 0.3,
    "未开始": 0.0,
}


def slides_to_sections(slide_data: Dict) -> List[Dict]:
    """
    将 extracted_ppt_data.json 的 slides 结构转换为评分引擎所需的 sections

    slides[].shapes[] 中表格 shape 的 table 字段转为 section 的 headers/rows，
    并将自评价列（优/良/中/差）补充完成度百分比，供 parse_completion_items 使用。
    """
    sections = []
    for slide in slide_data.get("slides", []):
        slide_num = slide.get("slide_num", "")
        for shape in slide.get("shapes", []):
            table = shape.get("table")
            if not table or len(table) < 2:
                continue
            header = [str(c).strip() for c in table[0]]
            header_lower = " ".join(header).lower()

            if "自评价" in header_lower or "完成" in header_lower or "进度" in header_lower:
                eval_col = next(
                    (
                        i
                        for i, h in enumerate(header)
                        if "自评价" in h or "完成" in h or "进度" in h
                    ),
                    None,
                )
            else:
                eval_col = None

            mapped_rows = []
            for row in table[1:]:
                if not any(str(c).strip() for c in row):
                    continue
                mapped_row = list(row)
                if eval_col is not None and eval_col < len(mapped_row):
                    cell = str(mapped_row[eval_col]).strip()
                    pct = SELF_EVAL_TO_PCT.get(cell)
                    if pct is not None:
                        mapped_row[eval_col] = f"{cell} ({int(pct * 100)}% 完成度)"
                mapped_rows.append(mapped_row)

            if mapped_rows:
                sections.append(
                    {
                        "title": shape.get("name", f"slide{slide_num}"),
                        "headers": header,
                        "rows": mapped_rows,
                    }
                )

    return sections


@dataclass
class WorkItem:
    name: str
    completion_pct: float
    status: str
    evidence: str
    weight: float = 1.0


# 工作项表头白名单（防文献对标表污染, RF-1）
# 仅当表头同时包含"工作名称类" 与 "评估类" 关键字时,该表才是工作项表。
# 例: 序号 | 研究工作名称 | 等级 | 自评价  (PPT slide2 形态)
WORK_ITEM_NAME_KEYWORDS = ("研究工作名称", "工作名称", "工作项", "实验名称")
WORK_ITEM_EVAL_KEYWORDS = ("自评价", "完成", "进度")


def _is_work_item_section(section: Dict) -> bool:
    """白名单判定: 表头同时含工作名称类+评估类关键字才视为工作项表 (RF-1 防护)"""
    headers = [str(h).strip() for h in section.get("headers", [])]
    header_joined = " ".join(headers)
    has_name = any(k in header_joined for k in WORK_ITEM_NAME_KEYWORDS)
    has_eval = any(k in header_joined for k in WORK_ITEM_EVAL_KEYWORDS)
    return has_name and has_eval


def parse_completion_items(sections: List[Dict]) -> List[WorkItem]:
    """
    从 sections 中解析工作项及其完成度

    仅解析白名单工作项表（序号+研究工作名称+自评价），
    文献对标表/性能对比表/方案对比表一律排除, 防止稀释真实完成度 (RF-1)。
    """
    items = []
    status_keywords = {
        "已完成": 1.0,
        "完成": 1.0,
        "进行中": 0.5,
        "初步": 0.3,
        "概念": 0.2,
        "未开始": 0.0,
        "未启动": 0.0,
        "待完成": 0.0,
    }

    pct_pattern = re.compile(r"(\d{1,3})%")

    for section in sections:
        if not _is_work_item_section(section):
            continue
        headers = [str(h).strip() for h in section.get("headers", [])]
        name_col = next(
            (i for i, h in enumerate(headers) if "名称" in h or "工作" in h),
            0,
        )
        for row in section.get("rows", []):
            row_text = " ".join(str(c) for c in row)

            pct_match = pct_pattern.search(row_text)
            completion_pct = float(pct_match.group(1)) / 100 if pct_match else None

            if completion_pct is None:
                for keyword, pct in status_keywords.items():
                    if keyword in row_text:
                        completion_pct = pct
                        break

            if completion_pct is None:
                completion_pct = 0.5

            status = "unknown"
            for keyword in status_keywords:
                if keyword in row_text:
                    status = keyword
                    break

            name = row[name_col] if row and name_col < len(row) else (row[0] if row else "unknown")

            items.append(
                WorkItem(
                    name=str(name)[:50],
                    completion_pct=completion_pct,
                    status=status,
                    evidence=row_text[:100],
                )
            )

    return items


def calculate_completion_penalty(items: List[WorkItem]) -> Tuple[float, str]:
    """
    基于完成度计算可行性惩罚（公正性增强）
    返回: (penalty_value, explanation)
    """
    if not items:
        return 0.0, "无工作项数据"

    total_weight = sum(item.weight for item in items)
    if total_weight == 0:
        return 0.0, "权重总和为零"

    weighted_completion = sum(item.completion_pct * item.weight for item in items) / total_weight

    incomplete_items = [item for item in items if item.completion_pct < 0.5]
    incomplete_count = len(incomplete_items)

    if weighted_completion >= 0.7:
        penalty = 0.0
        explanation = f"整体完成度良好({weighted_completion:.0%})"
    elif weighted_completion >= 0.4:
        penalty = -0.2 * (1 - weighted_completion)
        explanation = f"整体完成度中等({weighted_completion:.0%}), {incomplete_count}项未完成"
    else:
        penalty = -0.5 * (1 - weighted_completion)
        explanation = f"整体完成度较低({weighted_completion:.0%}), {incomplete_count}项未完成"

    return penalty, explanation


# ============================================================
# 内容复杂度归一化（公正性增强）
# ============================================================


def calculate_content_complexity(sections: List[Dict], ppt_content: str = "") -> float:
    """
    计算内容复杂度系数，用于归一化评分
    复杂度因子:
    - 表格数量
    - 数据点数量
    - 技术术语密度
    """
    table_count = len(sections)
    row_count = sum(len(s.get("rows", [])) for s in sections)

    tech_terms = [
        "仿真",
        "实验",
        "算法",
        "网络",
        "模型",
        "优化",
        "验证",
        "超表面",
        "光场",
        "波前",
        "湍流",
        "深度学习",
        "神经网络",
    ]
    term_count = sum(ppt_content.count(term) for term in tech_terms)
    term_density = min(1.0, term_count / max(1, len(ppt_content) / 100))

    complexity = (
        0.3 * min(1.0, table_count / 5) + 0.3 * min(1.0, row_count / 20) + 0.4 * term_density
    )

    return max(0.5, min(1.5, 0.8 + complexity))


# ============================================================
# LLM 评分验证（正确性增强）
# ============================================================


@dataclass
class ScoreValidation:
    is_valid: bool
    confidence: float
    issues: List[str]
    normalized_scores: Dict[str, float]


def validate_and_normalize_scores(
    raw_scores: Dict[str, float],
    role_weights: Optional[Dict[str, float]] = None,
) -> ScoreValidation:
    """
    验证 LLM 评分的合理性并归一化
    """
    if role_weights is None:
        role_weights = {"m": 0.35, "f": 0.30, "e": 0.35}

    issues = []
    dimensions = ["novelty", "feasibility", "experimentable", "impact"]
    roles = ["m", "f", "e"]

    normalized = {}

    for dim in dimensions:
        dim_scores = []
        for role in roles:
            key = f"{dim}_{role}"
            score = raw_scores.get(key)

            if score is None:
                issues.append(f"缺失: {key}")
                score = 5.0
            elif not (0 <= score <= 10):
                issues.append(f"异常值: {key}={score}")
                score = max(0, min(10, score))

            dim_scores.append((role, score))

        weighted = sum(s * role_weights[r] for r, s in dim_scores)
        normalized[f"{dim}_combined"] = round(weighted, 2)

        role_scores = [s for _, s in dim_scores]
        spread = max(role_scores) - min(role_scores)
        if spread < 0.5:
            issues.append(f"{dim}: 角色分差过小({spread:.1f}), 缺乏辩论")
        elif spread > 4.0:
            issues.append(f"{dim}: 角色分差过大({spread:.1f}), 可能评分异常")

    avg_score = statistics.mean(normalized.values()) if normalized else 5.0
    if avg_score > 9.0:
        issues.append(f"总分偏高({avg_score:.1f}), 可能存在评分膨胀")
    elif avg_score < 3.0:
        issues.append(f"总分偏低({avg_score:.1f}), 可能评分过严")

    confidence = max(0.5, 1.0 - 0.1 * len(issues))

    return ScoreValidation(
        is_valid=len(issues) == 0,
        confidence=confidence,
        issues=issues,
        normalized_scores=normalized,
    )


# ============================================================
# 动态惩罚配置
# ============================================================


@dataclass
class DynamicPenaltyConfig:
    novelty_overlap: float = 0.0
    novelty_cross_premium: float = 1.0
    feasibility_gap: float = 0.0
    feasibility_gap_explanation: str = ""
    experimentable_sim: float = 0.0
    experimentable_sim_explanation: str = ""
    impact_trl_level: int = 3
    impact_trl_coefficient: float = 0.85
    impact_trl_explanation: str = ""
    content_complexity: float = 1.0


def calculate_dynamic_penalties(
    sections: List[Dict],
    ppt_content: str = "",
) -> DynamicPenaltyConfig:
    """
    动态计算惩罚系数（公正性 + 正确性增强）
    """
    config = DynamicPenaltyConfig()

    trl_eval = infer_trl_advanced(sections, ppt_content)
    config.impact_trl_level = trl_eval.level
    config.impact_trl_coefficient = {
        1: 0.70,
        2: 0.75,
        3: 0.85,
        4: 0.90,
        5: 0.95,
        6: 1.00,
        7: 1.00,
        8: 1.00,
        9: 1.00,
    }.get(trl_eval.level, 0.85)
    config.impact_trl_explanation = (
        f"TRL {trl_eval.level} (置信度{trl_eval.confidence:.0%}): {trl_eval.reasoning}"
    )

    work_items = parse_completion_items(sections)
    config.feasibility_gap, config.feasibility_gap_explanation = calculate_completion_penalty(
        work_items
    )

    has_experiment = any(
        "实验" in item.name or "测量" in item.name or "测试" in item.name for item in work_items
    )
    has_simulation_only = (
        any("仿真" in item.name or "模拟" in item.name for item in work_items)
        and not has_experiment
    )

    if has_simulation_only:
        config.experimentable_sim = -0.5
        config.experimentable_sim_explanation = "仅有仿真数据，无实验验证"
    elif any(0 < item.completion_pct < 0.5 for item in work_items):
        config.experimentable_sim = -0.2
        config.experimentable_sim_explanation = "部分实验数据不完整"

    reference_count = 0
    for section in sections:
        if "对标" in section.get("title", "") or "文献" in section.get("title", ""):
            reference_count += len(section.get("rows", []))

    if reference_count >= 5:
        config.novelty_overlap = -0.2
    elif reference_count >= 3:
        config.novelty_overlap = -0.1

    config.content_complexity = calculate_content_complexity(sections, ppt_content)

    return config


# ============================================================
# 核心校准器
# ============================================================


@dataclass
class CalibrationResult:
    raw_scores: Dict[str, float] = field(default_factory=dict)
    penalties: Dict[str, float] = field(default_factory=dict)
    penalty_explanations: Dict[str, str] = field(default_factory=dict)
    adjusted_scores: Dict[str, float] = field(default_factory=dict)
    grades: Dict[str, str] = field(default_factory=dict)
    total_score: float = 0.0
    total_grade: str = ""
    warnings: List[str] = field(default_factory=list)
    confidence: float = 1.0
    trl_evaluation: Optional[TRLEvaluation] = None
    validation: Optional[ScoreValidation] = None


def calibrate_scores_v2(
    raw_scores: Dict[str, float],
    penalty_config: DynamicPenaltyConfig,
    role_weights: Optional[Dict[str, float]] = None,
) -> CalibrationResult:
    """
    v2 校准器：集成公正性、稳定性、正确性增强
    """
    if role_weights is None:
        role_weights = {"m": 0.35, "f": 0.30, "e": 0.35}

    result = CalibrationResult()
    result.raw_scores = raw_scores.copy()

    validation = validate_and_normalize_scores(raw_scores, role_weights)
    result.validation = validation
    result.confidence = validation.confidence

    if validation.issues:
        result.warnings.extend([f"⚠️ {issue}" for issue in validation.issues])

    dimensions = ["novelty", "feasibility", "experimentable", "impact"]

    penalties = {
        "novelty": penalty_config.novelty_overlap + (penalty_config.novelty_cross_premium - 1.0),
        "feasibility": penalty_config.feasibility_gap,
        "experimentable": penalty_config.experimentable_sim,
        "impact": (penalty_config.impact_trl_coefficient - 1.0),
    }
    result.penalties = penalties

    penalty_explanations = {
        "novelty": f"重叠{penalty_config.novelty_overlap:+.1f}, 跨学科{penalty_config.novelty_cross_premium:.1f}x",
        "feasibility": penalty_config.feasibility_gap_explanation,
        "experimentable": penalty_config.experimentable_sim_explanation,
        "impact": penalty_config.impact_trl_explanation,
    }
    result.penalty_explanations = penalty_explanations

    result.trl_evaluation = TRLEvaluation(
        level=penalty_config.impact_trl_level,
        confidence=0.85,
        evidence=[],
        reasoning=penalty_config.impact_trl_explanation,
    )

    adjusted = {}
    for dim in dimensions:
        raw_combined = validation.normalized_scores.get(f"{dim}_combined", 5.0)
        penalty = penalties[dim]

        # 内容复杂度改为有界加法补偿，避免乘法抬分
        # factor∈[0.5,1.5] → 补偿∈[-0.25,+0.25]
        complexity_adjust = (penalty_config.content_complexity - 1.0) * 0.5
        adjusted[dim] = max(0, min(10, raw_combined + penalty + complexity_adjust))

        result.adjusted_scores[dim] = round(adjusted[dim], 2)
        result.grades[dim] = score_to_grade(adjusted[dim])

    total = sum(adjusted.values()) / len(adjusted) if adjusted else 5.0
    result.total_score = round(total, 2)
    result.total_grade = score_to_grade(total)

    if result.total_score > 8.0:
        result.warnings.append("⚠️ 总分偏高，建议人工复核")
    elif result.total_score < 4.0:
        result.warnings.append("⚠️ 总分偏低，建议人工复核")

    return result


# ============================================================
# 结构化 JSON 输出（稳定性增强）
# ============================================================

STRUCTURED_SCORING_PROMPT = """
## 输出格式要求（必须严格遵守）

请以 JSON 格式输出评分数据，格式如下：

```json
{
  "scores": {
    "novelty": {"m": 7.5, "f": 8.5, "e": 7.0},
    "feasibility": {"m": 6.5, "f": 7.5, "e": 6.0},
    "experimentable": {"m": 6.0, "f": 7.0, "e": 5.5},
    "impact": {"m": 7.0, "f": 8.0, "e": 6.5}
  },
  "reasoning": {
    "novelty": "M: ... F: ... E: ...",
    "feasibility": "M: ... F: ... E: ...",
    "experimentable": "M: ... F: ... E: ...",
    "impact": "M: ... F: ... E: ..."
  },
  "trl_estimate": 3,
  "completion_summary": {
    "completed": ["文献调研", "理论设计"],
    "in_progress": ["实验验证"],
    "pending": ["系统集成"]
  }
}
```

评分规则:
- M（严谨方法论者）: 宁低不高，专挑漏洞
- F（前沿趋势派）: 关注天花板，允许偏高
- E（务实工程师）: 审视成本，宁低不高
- 每个角色评分 1-10，必须给出理由
- M 和 F 的评分差应 ≥ 1.0
"""


# ============================================================
# Markdown 解析（稳定性增强）
# ============================================================


def extract_scores_from_markdown_v2(md_content: str) -> Dict[str, float]:
    """
    v2 解析：更健壮的 Markdown 评分提取
    """
    scores = {}

    patterns = [
        r"\|\s*([MFE])\s*\|\s*(\d+\.?\d*)\s*/\s*10\s*\|",
        r"\|\s*([MFE])\s*\|\s*(\d+\.?\d*)\s*\|",
        r"([MFE])\s*[:：]\s*(\d+\.?\d*)",
    ]

    all_matches = []
    for pattern in patterns:
        matches = re.findall(pattern, md_content)
        all_matches.extend(matches)

    dimensions = ["novelty", "feasibility", "experimentable", "impact"]
    dim_idx = 0

    for role, score_str in all_matches:
        role_lower = role.lower()
        try:
            score = float(score_str)
            if not (0 <= score <= 10):
                continue
        except ValueError:
            continue

        key = f"{dimensions[dim_idx]}_{role_lower}"
        scores[key] = score

        if role == "E":
            dim_idx = min(dim_idx + 1, len(dimensions) - 1)

    return scores


def extract_scores_from_json_or_markdown(content: str) -> Dict[str, float]:
    """
    优先尝试 JSON 解析，回退到 Markdown 解析
    """
    json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", content, re.DOTALL)
    if json_match:
        try:
            data = json.loads(json_match.group(1))
            if "scores" in data:
                scores = {}
                for dim, role_scores in data["scores"].items():
                    for role, score in role_scores.items():
                        scores[f"{dim}_{role}"] = float(score)
                logger.debug(
                    "extract_scores_from_json_or_markdown: parsed JSON scores, count={}",
                    len(scores),
                )
                return scores
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning(
                "extract_scores_from_json_or_markdown: JSON parse failed, fallback to markdown: {}",
                e,
            )

    scores = extract_scores_from_markdown_v2(content)
    logger.debug(
        "extract_scores_from_json_or_markdown: parsed markdown scores, count={}", len(scores)
    )
    return scores


# ============================================================
# 多次采样平均（稳定性增强）
# ============================================================


def average_multiple_samples(
    samples: List[Dict[str, float]],
    method: str = "trimmed_mean",
) -> Dict[str, float]:
    """
    多次采样平均，去除异常值
    method:
    - "mean": 简单平均
    - "median": 中位数
    - "trimmed_mean": 去除最高最低后的平均
    """
    if not samples:
        return {}
    if len(samples) == 1:
        return samples[0]

    all_keys = set().union(*[s.keys() for s in samples])
    averaged = {}

    for key in all_keys:
        values = [s[key] for s in samples if key in s]
        if not values:
            continue

        if method == "median":
            averaged[key] = statistics.median(values)
        elif method == "trimmed_mean" and len(values) >= 3:
            sorted_vals = sorted(values)
            trimmed = sorted_vals[1:-1]
            averaged[key] = statistics.mean(trimmed) if trimmed else statistics.mean(values)
        else:
            averaged[key] = statistics.mean(values)

    return averaged


# ============================================================
# 主入口
# ============================================================


def _overwrite_overview_section_v2(md_content: str, result: CalibrationResult) -> str:
    """覆写正文 4.5 综合评分总览表 (RF-2 防护: 单一事实源=引擎校准值)

    将 LLM 单样本自算的 M/F/E 综合列替换为引擎 trim-mean 校准值,
    使正文 4.5 与 5.6 校准段完全一致。
    """
    marker = "### 4.5 综合评分总览"
    idx = md_content.find(marker)
    if idx == -1:
        return md_content

    dims = ["novelty", "feasibility", "experimentable", "impact"]
    names = ["新颖", "可行", "可实验", "影响"]
    roles = ["m", "f", "e"]
    role_weights = {"m": 0.35, "f": 0.30, "e": 0.35}

    lines = [
        marker,
        "",
        "| 维度 | M（方法论） | F（前沿派） | E（工程师） | 综合 | 等级 |",
        "|------|-----------|-----------|-----------|------|------|",
    ]
    for dim, name in zip(dims, names):
        role_cells = []
        raw_combined = 0
        for role in roles:
            val = result.raw_scores.get(f"{dim}_{role}", 5.0)
            raw_combined += val * role_weights[role]
            role_cells.append(f"{val:.1f}")
        adjusted = result.adjusted_scores.get(dim, raw_combined)
        grade = result.grades.get(dim, score_to_grade(adjusted))
        lines.append(f"| {name} | {' | '.join(role_cells)} | {adjusted:.1f} | {grade} |")

    lines.append(f"| **总分** | | | | **{result.total_score:.2f}** | **{result.total_grade}** |")
    lines.append("")
    lines.append(
        "*(注：综合分 = M×0.35 + F×0.30 + E×0.35；综合列为引擎校准后得分（含惩罚/复杂度补偿），校准细节见 5.6)*"
    )

    section_end = re.search(r"\n(?:## |### 4\.6)", md_content[idx + len(marker) :])
    end = (
        idx
        + len(marker)
        + (section_end.start() if section_end else len(md_content) - idx - len(marker))
    )
    return md_content[:idx] + "\n".join(lines) + md_content[end:]


def apply_scoring_engine_v2(
    md_content: str,
    sections: List[Dict],
    ppt_content: str = "",
    multiple_samples: Optional[List[str]] = None,
) -> Tuple[str, CalibrationResult]:
    """
    v2 评分引擎主入口
    """
    logger.info(
        "apply_scoring_engine_v2 start: sections={}, content_len={}", len(sections), len(md_content)
    )
    if multiple_samples and len(multiple_samples) > 1:
        all_scores = [extract_scores_from_json_or_markdown(s) for s in multiple_samples]
        raw_scores = average_multiple_samples(all_scores, method="trimmed_mean")
        logger.debug("averaged {} samples", len(all_scores))
    else:
        raw_scores = extract_scores_from_json_or_markdown(md_content)
    logger.debug("raw_scores: {}", raw_scores)

    penalty_config = calculate_dynamic_penalties(sections, ppt_content)
    result = calibrate_scores_v2(raw_scores, penalty_config)
    logger.info(
        "calibration done: total_score={}, total_grade={}, warnings={}",
        result.total_score,
        result.total_grade,
        result.warnings,
    )

    calibrated_md = _generate_calibration_section_v2(result)
    calibrated_md_content = _overwrite_overview_section_v2(md_content, result)

    insert_marker = "### 5.5 综合评分总览"
    if insert_marker in calibrated_md_content:
        parts = calibrated_md_content.split(insert_marker, 1)
        calibrated_md_content = parts[0] + calibrated_md + "\n\n" + parts[1]
    else:
        calibrated_md_content = calibrated_md_content.rstrip() + "\n\n" + calibrated_md + "\n"

    return calibrated_md_content, result


def _generate_calibration_section_v2(result: CalibrationResult) -> str:
    """
    生成 v2 校准信息段落
    """
    lines = [
        "### 5.6 评分校准（v2 增强版）",
        "",
        "| 维度 | 原始分 | 惩罚项 | 调整后分 | 等级 |",
        "|------|--------|--------|----------|------|",
    ]

    dimensions = ["novelty", "feasibility", "experimentable", "impact"]
    dim_names = ["新颖", "可行", "可实验", "影响"]
    roles = ["m", "f", "e"]
    role_weights = {"m": 0.35, "f": 0.30, "e": 0.35}

    for dim, name in zip(dimensions, dim_names):
        raw_combined = 0
        for role in roles:
            key = f"{dim}_{role}"
            raw_combined += result.raw_scores.get(key, 5.0) * role_weights[role]

        penalty = result.penalties.get(dim, 0)
        adjusted = result.adjusted_scores.get(dim, 0)
        grade = result.grades.get(dim, "")

        penalty_str = f"{penalty:+.1f}" if penalty != 0 else "—"
        lines.append(f"| {name} | {raw_combined:.1f} | {penalty_str} | {adjusted:.1f} | {grade} |")

    lines.append(f"| **总分** | — | — | **{result.total_score:.2f}** | **{result.total_grade}** |")
    lines.append("")

    if result.trl_evaluation:
        lines.append(
            f"**TRL 评估**: Level {result.trl_evaluation.level} "
            f"(置信度 {result.trl_evaluation.confidence:.0%})"
        )
        lines.append(f"  - {result.trl_evaluation.reasoning}")
        lines.append("")

    if result.penalty_explanations:
        lines.append("**惩罚明细**:")
        for dim, explanation in result.penalty_explanations.items():
            if explanation:
                lines.append(f"- {dim}: {explanation}")
        lines.append("")

    if result.warnings:
        lines.append("**评分警告**:")
        for w in result.warnings:
            lines.append(f"- {w}")
        lines.append("")

    lines.append(f"**置信度**: {result.confidence:.0%}")

    return "\n".join(lines)


# ============================================================
# 测试入口
# ============================================================

if __name__ == "__main__":
    test_scores = {
        "novelty_m": 7.5,
        "novelty_f": 8.5,
        "novelty_e": 7.0,
        "feasibility_m": 6.5,
        "feasibility_f": 7.5,
        "feasibility_e": 6.0,
        "experimentable_m": 6.0,
        "experimentable_f": 7.0,
        "experimentable_e": 5.5,
        "impact_m": 7.0,
        "impact_f": 8.0,
        "impact_e": 6.5,
    }

    test_sections = [
        {
            "title": "实验进展",
            "rows": [
                ["仿真", "80%", "已完成"],
                ["实验", "30%", "进行中"],
                ["系统集成", "0%", "未开始"],
            ],
        },
    ]

    penalty_config = calculate_dynamic_penalties(test_sections, "超表面 仿真 实验 光路搭建")
    result = calibrate_scores_v2(test_scores, penalty_config)

    print("=== v2 评分引擎测试 ===")
    print(f"TRL: {result.trl_evaluation.level if result.trl_evaluation else 'N/A'}")
    print(f"惩罚: {result.penalties}")
    print(f"调整后: {result.adjusted_scores}")
    print(f"总分: {result.total_score} ({result.total_grade})")
    print(f"置信度: {result.confidence:.0%}")
    print(f"警告: {result.warnings}")
