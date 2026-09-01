# midterm-report-debate-analysis 技能依赖说明

## 核心功能

PPT/学术汇报/中期报告/开题报告/进展汇报的深度分析。多Agent辩论审查 + 四维Rubric评分(M/F/E三角色) → HTML排版 → Chromium Headless转PDF。

## 直接依赖（运行必需）

| 序号 | Skill名称 | 安装路径 | 作用 | 必需性 |
|------|----------|---------|------|--------|
| 1 | `html-pdf-reports` | `/opt/data/skills/productivity/html-pdf-reports/` | HTML + Chromium headless 渲染PDF。提供CSS分页、徽章样式、表格格式化等PDF排版能力 | **必需** — `render_report.py` 使用 Chromium 转PDF |
| 2 | `powerpoint` | `/opt/data/skills/productivity/powerpoint/` | PPTX文件的读取、解析、编辑。提供python-pptx库封装 | **必需** — Phase 1 内容提取依赖 |
| 3 | `anysearch` | `/opt/data/skills/anysearch/` | 实时搜索引擎，学术搜索回退方案。当AMiner API不可达时（HTTP 500/超时），用AnySearch学术搜索检索文献 | **必需** — 文献检索回退 |
| 4 | `pdfplumber` (Python包) | pip install pdfplumber | PDF验证工具，用于检查渲染后的PDF内容完整性 | **必需** — render_report.py 验证步骤 |
| 5 | `python-pptx` (Python包) | pip install python-pptx | PPTX解析库 | **必需** — 内容提取 |

## 间接依赖（增强功能）

| 序号 | Skill名称 | 安装路径 | 作用 | 必需性 |
|------|----------|---------|------|--------|
| 6 | `aminer-academic-search` | `/opt/data/skills/aminer-academic-search/` | AMiner学术搜索（付费API，27个接口）。深度论文检索、引用链分析、学者画像 | 可选 — 付费API，AMiner不可达时用anysearch |
| 7 | `aminer-free-academic` | `/opt/data/skills/aminer-free-academic/` | AMiner免费学术搜索（7个免费接口）。轻量论文检索、学者识别、机构规范化 | 可选 — 免费API |
| 8 | `scansci-pdf` | `/opt/data/skills/scansci-pdf/` | 从CAPTCHA保护的出版商网站提取论文元数据和下载PDF | 可选 — 文献深度检索 |
| 9 | `paper-distillation` | `/opt/data/skills/paper-distillation/` | 文献蒸馏 — 将论文提炼为结构化摘要 | 可选 — 文献分析 |
| 10 | `student-research-portfolio` | `/opt/data/skills/research/student-research-portfolio/` | 学生研究方向分类、最新文献检索、对比概览 | 可选 — 批量分析后聚类 |

## Python环境依赖

```bash
pip install python-pptx pdfplumber
# Chromium 系统级安装（无需pip）
chromium --version  # 验证安装
```

## 运行时环境

- **Python 3.8+**
- **Chromium** (系统安装，`/usr/bin/chromium`)
- **AMINER_API_KEY** 环境变量（可选，付费API）
- **ANYSEARCH_API_KEY** 环境变量（可选，匿名可用但限速）

## 文件结构

```
midterm-report-debate-analysis/
├── SKILL.md                              ← 技能主文档（765行）
├── references/                           ← 参考资料（17个文件）
│   ├── batch-midterm-organization-pattern.md
│   ├── batch-processing-workflow.md
│   ├── batch-summary-report-pattern.md
│   ├── comprehensive-summary-report-pattern.md
│   ├── kerr-effect-turbulence-quantitative-analysis.md
│   ├── ppt-literature-first-principle.md
│   ├── report_data.json                  ← JSON输入格式示例
│   ├── scoring-consistency-v6v7-analysis.md
│   ├── scoring-fairness-diagnosis.md
│   ├── scoring-stability-v8v9-analysis.md
│   ├── scoring-stability-v9-v9.1.md
│   ├── student-direction-and-literature-workflow.md
│   ├── v10-improvement-roadmap.md
│   ├── v9.1-enhancement-pattern.md
│   ├── v9.2-pdf-truncation-and-rubric-reasoning.md
│   ├── v9_example.html
│   └── 中期汇报多Agent辩论分析报告_v9.pdf  ← 示例PDF
├── scripts/                              ← 处理脚本（3个文件）
│   ├── batch_generate_reports.py         ← 批量生成（单进程，防超时）
│   ├── generate_report.py               ← 单份报告生成（已废弃，用render_report.py）
│   └── render_report.py                 ← HTML→PDF渲染（核心脚本）
└── templates/                            ← 模板
    └── report_template.html              ← HTML报告模板
```

## 安装步骤

1. 将zip解压到 `~/.hermes/skills/` 或 `~/.openclaw/skills/`
2. 确认Python依赖已安装：`pip install python-pptx pdfplumber`
3. 确认Chromium已安装：`chromium --version`
4. 安装依赖技能（按需）：
   - 必需：`hermes skills install html-pdf-reports`
   - 推荐：`hermes skills install anysearch`
   - 可选：`hermes skills install aminer-free-academic`
