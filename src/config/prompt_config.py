#!/usr/bin/env python3
"""
环节 Prompt 配置管理

将辩论分析管道各阶段的 prompt 外置为 prompts/ 目录下的独立配置文件：
  - prompts/system_prompt.md     — 系统提示词（角色/Rubric/文献标注规则）
  - prompts/user_template.md     — 用户模板（含 {placeholder} 占位符）
  - prompts/scoring_prompt.md    — 结构化评分 JSON 输出格式

本模块负责：
  1. 从磁盘读取默认 prompt（文件缺失/损坏时回退到代码内建常量）
  2. 组装完整 system prompt（= 基础 system + scoring 段）
  3. 计算"最终生效"的 prompt（磁盘默认 叠加 会话期上传覆盖）

说明：
  - 上传的 prompt 仅临时生效（存于 st.session_state），不会写回磁盘，
    除非显式调用 save_prompt_files()。
  - LLM 连接配置仍由 llm_config.json 管理，见 llm_client.LLMClient。
"""

import os
from typing import Dict, Optional

# 项目根目录（src/ 的上一级），prompts/ 与 llm_config.json 位于此目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_DIR = os.path.join(PROJECT_ROOT, "prompts")

# 各环节 prompt 的（文件名, 会话 state key, 说明）
PROMPT_FILES = {
    "system_prompt": (
        "system_prompt.md",
        "system_prompt",
        "系统提示词（角色 / Rubric / 文献标注规则）",
    ),
    "user_template": (
        "user_template.md",
        "user_template",
        "用户模板（含 {student_info} 等占位符）",
    ),
    "scoring_prompt": (
        "scoring_prompt.md",
        "scoring_prompt",
        "结构化评分 JSON 输出格式",
    ),
}


def _builtin_defaults() -> Dict[str, str]:
    """代码内建兜底：若磁盘配置缺失，返回与管道当前逻辑一致的默认 prompt。"""
    return {
        "system_prompt": _BUILTIN_SYSTEM_PROMPT,
        "user_template": _BUILTIN_USER_TEMPLATE,
        "scoring_prompt": _BUILTIN_SCORING_PROMPT,
    }


def load_prompt_files(prompts_dir: Optional[str] = None) -> Dict[str, str]:
    """
    从磁盘读取各环节默认 prompt。

    Returns:
        {"system_prompt": str, "user_template": str, "scoring_prompt": str}
        文件缺失/不可读时回退到内建常量，保证始终可运行。
    """
    d = prompts_dir or PROMPTS_DIR
    result = {}
    defaults = _builtin_defaults()
    for key, (fname, _, _) in PROMPT_FILES.items():
        path = os.path.join(d, fname)
        try:
            with open(path, encoding="utf-8") as f:
                result[key] = f.read()
        except OSError:
            result[key] = defaults[key]
    return result


def build_system_prompt(system_prompt: str, scoring_prompt: str) -> str:
    """组装完整 system prompt = 基础系统提示词 + 结构化评分段。

    与现有管道（generate_md_reports.SYSTEM_PROMPT =
    SYSTEM_PROMPT + STRUCTURED_SCORING_PROMPT）保持一致的拼接方式：
    基础段末尾一个换行后接评分段。
    """
    if not scoring_prompt:
        return system_prompt
    if scoring_prompt in system_prompt:
        return system_prompt
    return system_prompt.rstrip("\n") + "\n" + scoring_prompt.strip()


def resolve_prompts(upload_override: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """
    计算最终生效的 prompt：磁盘默认基础上，用会话期上传覆盖替换。

    Args:
        upload_override: 形如 {"system_prompt": str, ...} 的会话期覆盖，
                         只有非 None 的键会被覆盖。

    Returns:
        完整 prompt 字典（含系统、用户模板、评分段），并附 build_system_prompt 结果。
    """
    prompts = load_prompt_files()
    if upload_override:
        for key in ("system_prompt", "user_template", "scoring_prompt"):
            if upload_override.get(key):
                prompts[key] = upload_override[key]
    prompts["system_prompt_full"] = build_system_prompt(
        prompts["system_prompt"], prompts["scoring_prompt"]
    )
    return prompts


def save_prompt_files(
    overrides: Dict[str, str], prompts_dir: Optional[str] = None
) -> Dict[str, str]:
    """
    将 prompt 写回磁盘（默认不调用；仅供需要持久化的场景）。

    Args:
        overrides: 要写回的各环节 prompt（可部分提供）
        prompts_dir: 目标目录，默认 prompts/

    Returns:
        写入后的文件路径字典
    """
    d = prompts_dir or PROMPTS_DIR
    os.makedirs(d, exist_ok=True)
    written = {}
    for key, (fname, _, _) in PROMPT_FILES.items():
        if overrides.get(key):
            path = os.path.join(d, fname)
            with open(path, "w", encoding="utf-8") as f:
                f.write(overrides[key])
            written[key] = path
    return written


def load_llm_config(config_path: Optional[str] = None) -> Dict:
    """读取 llm_config.json 的 llm 段（供侧边栏显示/编辑默认值）。"""
    import json

    path = config_path or os.path.join(PROJECT_ROOT, "llm_config.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("llm", data)


def save_llm_config(updates: Dict, config_path: Optional[str] = None) -> str:
    """将 LLM 连接参数写回 llm_config.json（持久化）。

    Args:
        updates: 要写入的字段（如 {"base_url": ..., "api_key": ..., ...}）
        config_path: 目标路径，默认项目根 llm_config.json

    Returns:
        写入的文件绝对路径

    说明：
        - 仅替换 llm 段，其它顶层字段（如 zotero、prompts 等）保留不变
        - 文件不存在时自动以 {"llm": updates} 初始化
    """
    return _save_section("llm", updates, config_path)


def load_zotero_config(config_path: Optional[str] = None) -> Dict:
    """读取 llm_config.json 的 zotero 段（供侧边栏显示/编辑默认值）。"""
    return _load_section("zotero", config_path)


def save_zotero_config(updates: Dict, config_path: Optional[str] = None) -> str:
    """将 Zotero 连接参数写回 llm_config.json 的 zotero 段（持久化）。

    Args:
        updates: 要写入的字段（如 {"api_key": ..., "lib_type": ..., "lib_id": ...,
                              "query": ..., "limit": ...}）
        config_path: 目标路径，默认项目根 llm_config.json

    Returns:
        写入的文件绝对路径

    说明：
        - 仅替换 zotero 段，其它顶层字段（如 llm、prompts 等）保留不变
        - 文件不存在时自动以 {"zotero": updates} 初始化
    """
    return _save_section("zotero", updates, config_path)


def _load_section(section: str, config_path: Optional[str] = None) -> Dict:
    """读取 llm_config.json 中指定顶层段（如 llm / zotero）。"""
    import json

    path = config_path or os.path.join(PROJECT_ROOT, "llm_config.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get(section, {}) if isinstance(data, dict) else {}


def _save_section(
    section: str, updates: Dict, config_path: Optional[str] = None
) -> str:
    """将 updates 写入 llm_config.json 的指定顶层段，其它段原样保留。"""
    import json

    path = config_path or os.path.join(PROJECT_ROOT, "llm_config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    else:
        data = {}
    data.setdefault(section, {}).update(updates)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return os.path.abspath(path)


# ============================================================
# 内建常量（兜底；与 generate_md_reports / scoring_engine 一致）
# ============================================================

_BUILTIN_SYSTEM_PROMPT = """\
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

_BUILTIN_USER_TEMPLATE = """\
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

_BUILTIN_SCORING_PROMPT = """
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
# CLI 测试入口
# ============================================================

if __name__ == "__main__":
    defaults = load_prompt_files()
    print("磁盘 prompt 文件加载结果：")
    for key in ("system_prompt", "user_template", "scoring_prompt"):
        print(f"  {key}: {len(defaults[key])} chars")
    resolved = resolve_prompts({"system_prompt": "（自定义系统提示词，测试覆盖）"})
    print(
        "\n覆盖后 system_prompt 是否生效:",
        "自定义系统提示词" in resolved["system_prompt"],
    )
    print("完整 system_prompt 长度:", len(resolved["system_prompt_full"]))
