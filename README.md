# 中期汇报辩论分析报告生成器

基于本地 LLM（vLLM）的多 Agent 辩论分析 + 四维 Rubric 评分引擎，面向学术中期汇报场景，生成结构化分析报告。

## 功能

- **多 Agent 辩论分析**：调用本地 LLM 生成结构化辩论分析报告（v9.2 管道）
- **评分校准引擎**：TRL / 惩罚 / 复杂度校准（`scoring_engine.py`）
- **文献检索**：内置文献库关键词匹配 + 可选 **Zotero 云端库**（Web API v3）检索 / 读取 / 新增
- **Prompt 配置**：各阶段 prompt 独立文件，可下载 / 上传（临时生效）
- **可编辑 LLM 配置**：Base URL / API Key / 模型 / 超时 / 最大 tokens
- **格式化展示**：报告分段（tabs）渲染 + 完整报告下载（Markdown / HTML）

## 运行

```bash
export PATH="$HOME/bin:$PATH"
.venv/bin/streamlit run streamlit_app.py
```

## 架构

| 文件 | 说明 |
|------|------|
| `streamlit_app.py` | Streamlit Web 界面，编排分析流程 |
| `generate_md_reports.py` | 报告生成管道（`generate_report`） |
| `llm_client.py` | 本地 LLM（vLLM / OpenAI 兼容）客户端 |
| `scoring_engine.py` | 四维 Rubric 评分校准引擎 |
| `reference_library.py` | 内置文献库检索与格式化 |
| `zotero_client.py` | Zotero 云端 Web API v3 客户端（检索 / 读取 / 新增） |
| `prompt_config.py` | Prompt 文件加载与合并 |
| `ppt_extractor.py` | PPT / 文本文件内容提取 |
| `prompts/` | 各阶段 prompt 配置文件 |

## 依赖

- Python 3.8+，`streamlit`、`requests`、`python-pptx`
- 本地 LLM 服务（vLLM，OpenAI 兼容 API）
- Chromium（可选，用于 PDF 渲染）

## 配置

- **LLM**：侧边栏「LLM 配置」可直接编辑连接参数
- **Zotero**：侧边栏「Zotero 云端配置」填入 API Key。配置后将从云端库检索文献；未配置时仅参考 PPT 内提及的文献。
- **Prompt**：侧边栏「Prompt 配置」可下载 / 上传各阶段 prompt（上传仅本次会话生效）。

## 部署到 Streamlit Community Cloud

1. 将仓库推送到 GitHub
2. 访问 [Streamlit Community Cloud](https://share.streamlit.io/) 并登录
3. 点击 **New app** → 选择该仓库和 `streamlit_app.py` 作为入口
4. 点击 **Deploy** 即可在线分享
