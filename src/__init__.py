"""中期汇报辩论分析 — 底层模块包。

将分析管道的全部底层模块集中到 src/ 下，streamlit_app.py 作为根目录入口。
包内模块彼此使用相对导入；数据/配置（prompts/、llm_config.json、
extracted_ppt_data.json、reports/）相对项目根目录解析。
"""

__version__ = "1.0.0"
