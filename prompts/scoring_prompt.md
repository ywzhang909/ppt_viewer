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
