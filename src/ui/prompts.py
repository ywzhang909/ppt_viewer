"""
Prompt 配置侧边栏面板。

把 system_prompt / user_template / scoring_prompt 三个 prompt 独立配置文件的
「下载 + 上传覆盖」交互收敛在一处。上传仅临时生效（写入 st.session_state），
需要持久化请调用 prompt_config.save_prompt_files()。
"""

from typing import Dict

import streamlit as st

from src.config import prompt_config

PROMPT_FILES = {
    "system_prompt": ("system_prompt.md", "系统提示词"),
    "user_template": ("user_template.md", "用户模板"),
    "scoring_prompt": ("scoring_prompt.md", "评分格式"),
}


def render_prompts_panel() -> Dict[str, str]:
    """渲染 Prompt 文件管理面板，返回最终生效的 prompt dict。"""
    st.subheader("🧩 Prompt 配置")
    st.caption("各环节 prompt 独立配置文件，可下载编辑后上传（上传仅本次会话生效）。")

    prompt_defaults = prompt_config.load_prompt_files()
    uploaded = st.session_state.setdefault("uploaded_prompts", {})

    with st.expander("管理 Prompt 文件", expanded=True):
        for key, (fname, label) in PROMPT_FILES.items():
            st.markdown(f"**{label}**")
            c1, c2 = st.columns([1, 1])
            effective = uploaded.get(key) or prompt_defaults[key]
            with c1:
                st.download_button(
                    f"⬇️ 下载 {fname}",
                    data=effective.encode("utf-8"),
                    file_name=fname,
                    mime="text/markdown",
                    key=f"dl_{key}",
                    width="stretch",
                )
            with c2:
                up = st.file_uploader(
                    f"上传 {label}",
                    type=["md", "txt", "json"],
                    key=f"up_{key}",
                    label_visibility="collapsed",
                )
                if up is not None:
                    uploaded[key] = up.getvalue().decode("utf-8", errors="replace")
            if key in uploaded:
                st.caption(f"✅ 已上传（临时生效，{len(uploaded[key])} 字符）")
            st.divider()

        if uploaded and st.button(
            "🔄 清除上传，恢复默认",
            key="clear_prompts",
            width="stretch",
        ):
            for k in list(uploaded.keys()):
                uploaded.pop(k, None)

    return prompt_config.resolve_prompts(uploaded)
