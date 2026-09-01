#!/usr/bin/env python3
"""
中期汇报辩论分析 — LLM 辅助分析 + PDF 渲染 一体化脚本

流程:
  1. 读取 JSON 配置文件（llm_config.json）获取 LLM 连接信息
  2. 调用本地 vLLM（或远程 API）进行辩论分析
  3. 将分析结果渲染为 HTML → PDF

用法:
  # 使用本地 vLLM 分析并渲染（默认）
  python analyze_and_render.py --input student_data.json --output report.pdf

  # 指定配置文件
  python analyze_and_render.py --input data.json --output report.pdf --config my_config.json

  # 跳过 LLM 分析，直接渲染已有 JSON
  python analyze_and_render.py --input report_data.json --output report.pdf --skip-analysis

  # 仅预览 HTML
  python analyze_and_render.py --input data.json --preview

  # 测试 LLM 连接
  python analyze_and_render.py --test-llm

  # 列出可用模型
  python analyze_and_render.py --list-models
"""

import argparse
import json
import os
import sys
import subprocess

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
RENDER_SCRIPT = os.path.join(
    PROJECT_ROOT, "midterm-report-debate-analysis", "scripts", "render_report.py"
)
DEFAULT_CONFIG = os.path.join(PROJECT_ROOT, "llm_config.json")

# ============================================================
# LLM 分析提示词模板
# ============================================================

ANALYSIS_SYSTEM_PROMPT = """\
你是一位资深的学术评审专家，专门负责研究生中期进展汇报的多Agent辩论分析。

你的分析框架包含三个角色:
1. M（严谨方法论者 Methodologist）— 专挑方法与实验设计漏洞
2. F（前沿趋势派 Frontier）— 关注新颖性与领域影响力天花板
3. E（务实工程师 Engineer）— 审视可行性与实现成本

分析维度（四维 Rubric）:
- 新颖（Novelty）: 研究方向的创新程度
- 可行（Feasibility）: 技术路线的可实现性
- 可实验/可编码（Experimentable）: 实验/代码的可操作性
- 影响（Impact）: 预期学术/应用影响力

输出要求: 严格输出 JSON 格式，符合 report_data.json 的 schema。"""

ANALYSIS_USER_TEMPLATE = """\
请根据以下汇报内容，进行多Agent辩论分析并生成完整的分析报告 JSON。

## 汇报人信息
{reporter_info}

## 汇报内容
{content}

## 输出格式
请严格按照以下 JSON schema 输出:

```json
{{
  "reporter": {{
    "name": "姓名",
    "major": "专业",
    "advisor": "导师",
    "degree": "学位",
    "enroll": "入学年份",
    "grad": "毕业年份",
    "unit": "单位"
  }},
  "analysis_method": "三 Agent 辩论（领域技术 × 文献对标 × 科研逻辑）+ 四维 Rubric 评分（M/F/E三角色）",
  "sections": [
    {{
      "title": "一、对标 Nature/Science 级文献及参数差距",
      "conclusion": "结论段落",
      "headers": ["对标文献", "关键参数", "与本项目对比", "Rubric评分"],
      "rows": [["...", "...", "...", "..."]]
    }},
    {{
      "title": "二、实验进展与完成度评估",
      "conclusion": "结论段落",
      "headers": ["序号", "进展", "关键指标", "完成度", "Rubric"],
      "rows": [["1", "...", "...", "✅ 完成", "..."]]
    }},
    {{
      "title": "三、对项目实质性支撑评估",
      "conclusion": "",
      "headers": ["研究方向", "支撑力度", "实验数", "说明", "Rubric"],
      "rows": [["...", "...", "...", "...", "..."]]
    }}
  ],
  "rubric_summary": {{
    "dimensions": ["新颖", "可行", "可实验/可编码", "影响"],
    "scores_m": [0, 0, 0, 0],
    "scores_f": [0, 0, 0, 0],
    "scores_e": [0, 0, 0, 0],
    "scores_combined": [0.0, 0.0, 0.0, 0.0],
    "grades": ["", "", "", ""],
    "total_score": 0.0,
    "total_grade": ""
  }},
  "attachments": [
    {{
      "title": "附件一：详细分析",
      "content_html": "<h3>详细分析内容</h3><p>...</p>"
    }}
  ]
}}
```"""


# ============================================================
# 核心函数
# ============================================================

def load_config(config_path=None):
    """加载 LLM 配置"""
    path = config_path or DEFAULT_CONFIG
    if not os.path.exists(path):
        print(f"[WARN] 配置文件不存在: {path}", file=sys.stderr)
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_llm_client(config_path=None):
    """获取 LLM 客户端实例"""
    try:
        if PROJECT_ROOT not in sys.path:
            sys.path.insert(0, PROJECT_ROOT)
        from llm_client import LLMClient
        return LLMClient(config_path=config_path or DEFAULT_CONFIG)
    except ImportError as e:
        print(f"[ERROR] 无法导入 llm_client: {e}", file=sys.stderr)
        print("请确保 llm_client.py 在项目根目录", file=sys.stderr)
        sys.exit(1)


def extract_reporter_info(data):
    """从 JSON 数据中提取汇报人信息"""
    reporter = data.get("reporter", {})
    parts = [
        f"姓名: {reporter.get('name', '未知')}",
        f"专业: {reporter.get('major', '未知')}",
        f"导师: {reporter.get('advisor', '未知')}",
        f"学位: {reporter.get('degree', '未知')}",
        f"入学: {reporter.get('enroll', '未知')}",
        f"毕业: {reporter.get('grad', '未知')}",
        f"单位: {reporter.get('unit', '未知')}",
    ]
    return "\n".join(parts)


def call_llm_for_analysis(client, data):
    """调用 LLM 进行辩论分析"""
    reporter_info = extract_reporter_info(data)

    # 将已有内容作为分析输入
    content_parts = []
    for section in data.get("sections", []):
        content_parts.append(f"### {section.get('title', '')}")
        if section.get("conclusion"):
            content_parts.append(f"结论: {section['conclusion']}")
        if section.get("rows"):
            for row in section["rows"]:
                content_parts.append(f"  - {' | '.join(str(c) for c in row)}")

    for att in data.get("attachments", []):
        content_parts.append(f"### {att.get('title', '')}")
        # 去除 HTML 标签，只取文本
        import re
        text = re.sub(r'<[^>]+>', ' ', att.get("content_html", ""))
        text = re.sub(r'\s+', ' ', text).strip()
        if text:
            content_parts.append(text[:2000])  # 截断避免过长

    content = "\n".join(content_parts) if content_parts else "暂无详细内容，请基于汇报人信息进行通用分析。"

    user_message = ANALYSIS_USER_TEMPLATE.format(
        reporter_info=reporter_info,
        content=content,
    )

    print(f"[INFO] 正在调用 LLM 分析 ({client.model} @ {client.base_url})...", file=sys.stderr)

    result = client.chat(
        user_message=user_message,
        system=ANALYSIS_SYSTEM_PROMPT,
        max_tokens=8192,
        temperature=0.7,
    )

    if result["reasoning"]:
        print(f"[LLM reasoning] {result['reasoning'][:500]}...", file=sys.stderr)

    # 解析 JSON 响应
    content_text = result["content"]
    try:
        # 尝试从 markdown code block 中提取 JSON
        import re
        json_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', content_text, re.DOTALL)
        if json_match:
            analysis_data = json.loads(json_match.group(1))
        else:
            # 直接尝试解析
            analysis_data = json.loads(content_text)
        print(f"[OK] LLM 分析完成，tokens: {result['usage'].get('total_tokens', '?')}", file=sys.stderr)
        return analysis_data
    except json.JSONDecodeError as e:
        print(f"[WARN] LLM 返回非 JSON 格式: {e}", file=sys.stderr)
        print(f"[LLM 原始输出前 500 字符]: {content_text[:500]}", file=sys.stderr)
        # 回退：返回原始数据
        return data


def merge_analysis(original, llm_analysis):
    """合并原始数据和 LLM 分析结果"""
    merged = original.copy()

    # 保留原始 reporter 信息
    if "reporter" in original:
        merged["reporter"] = original["reporter"]

    # 使用 LLM 生成的 sections（如果有效）
    if llm_analysis.get("sections"):
        merged["sections"] = llm_analysis["sections"]

    # 使用 LLM 生成的 rubric（如果有效）
    if llm_analysis.get("rubric_summary"):
        rubric = llm_analysis["rubric_summary"]
        if rubric.get("total_score", 0) > 0:
            merged["rubric_summary"] = rubric

    # 使用 LLM 生成的 attachments（如果有效）
    if llm_analysis.get("attachments"):
        merged["attachments"] = llm_analysis["attachments"]

    return merged


def render_to_pdf(data, output_path, preview=False, html_out=None):
    """调用 render_report.py 渲染 PDF"""
    import tempfile

    # 写入临时 JSON
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp_json = tmp.name

    try:
        cmd = [sys.executable, RENDER_SCRIPT, "--input", tmp_json]

        if preview:
            cmd.append("--preview")
        elif html_out:
            cmd.extend(["--html-out", html_out])
        else:
            if output_path:
                cmd.extend(["--output", output_path])

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        return result.returncode == 0
    finally:
        if os.path.exists(tmp_json):
            os.unlink(tmp_json)


# ============================================================
# CLI 入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="中期汇报辩论分析 — LLM 辅助分析 + PDF 渲染"
    )
    parser.add_argument("--input", "-i", help="JSON 输入文件")
    parser.add_argument("--output", "-o", help="PDF 输出文件路径")
    parser.add_argument("--config", "-c", help="LLM 配置文件路径 (默认: llm_config.json)")
    parser.add_argument("--preview", action="store_true", help="仅输出 HTML 到 stdout")
    parser.add_argument("--html-out", help="输出 HTML 文件路径（不转 PDF）")
    parser.add_argument(
        "--skip-analysis", action="store_true",
        help="跳过 LLM 分析，直接使用输入 JSON 渲染"
    )
    parser.add_argument(
        "--test-llm", action="store_true",
        help="测试 LLM 连接是否正常"
    )
    parser.add_argument(
        "--list-models", action="store_true",
        help="列出 LLM 可用模型"
    )
    parser.add_argument("--model", "-m", help="覆盖 LLM 模型名称")
    parser.add_argument("--base-url", help="覆盖 LLM API 地址")
    parser.add_argument("--api-key", help="覆盖 LLM API Key")

    args = parser.parse_args()

    # ---- LLM 测试模式 ----
    if args.test_llm or args.list_models:
        client = get_llm_client(args.config)
        if args.model:
            client.model = args.model
        if args.base_url:
            client.base_url = args.base_url
        if args.api_key:
            client.api_key = args.api_key

        ok = client.health_check()
        if not ok:
            print(f"❌ LLM 不可达: {client.base_url}", file=sys.stderr)
            sys.exit(1)

        print(f"✅ LLM 可达: {client.base_url}")
        print(f"   模型: {client.model}")

        if args.list_models:
            models = client.list_models()
            print(f"   可用模型: {', '.join(models) if models else '未知'}")
        else:
            result = client.chat("你好，请用一句话介绍自己")
            print(f"   测试回复: {result['content'][:200]}")
        return

    # ---- 正常渲染模式 ----
    if not args.input:
        parser.error("--input 是必需的（除非使用 --test-llm 或 --list-models）")

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not args.skip_analysis:
        client = get_llm_client(args.config)
        if args.model:
            client.model = args.model
        if args.base_url:
            client.base_url = args.base_url
        if args.api_key:
            client.api_key = args.api_key

        if client.health_check():
            llm_analysis = call_llm_for_analysis(client, data)
            data = merge_analysis(data, llm_analysis)
        else:
            print("[WARN] LLM 不可达，跳过分析，使用原始数据渲染", file=sys.stderr)

    # 渲染
    success = render_to_pdf(
        data,
        output_path=args.output,
        preview=args.preview,
        html_out=args.html_out,
    )
    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
