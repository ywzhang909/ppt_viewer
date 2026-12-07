"""
LLM 配置侧边栏面板。

渲染顺序：
  1. 标题 + 可编辑的连接参数（Base URL / API Key / 模型 / 超时 / max_tokens / temperature）
  2. 「💾 保存到 llm_config.json」按钮 —— 把当前 6 项写入项目根目录 llm_config.json
  3. 可达性检测（带 60s 缓存） + 「🔄 重新检测」按钮

返回值：
  client:      已缓存的 LLMClient 实例（Streamlit @st.cache_resource 托管）
  ok:          最近一次可达性检测的布尔结果
  temperature: 当前生效的 temperature
"""

from typing import Tuple

import streamlit as st

from src.clients.llm_client import LLMClient
from src.config import prompt_config


@st.cache_resource
def _get_client(base_url, api_key, model, max_tokens, timeout, temperature) -> LLMClient:
    return LLMClient(
        base_url=base_url or None,
        api_key=api_key or None,
        model=model or None,
        max_tokens=max_tokens,
        temperature=temperature,
        timeout=timeout,
    )


@st.cache_data(ttl=60, show_spinner=False)
def _cached_health(base_url: str, api_key: str, model: str) -> bool:
    """缓存 LLM 健康检查结果（60s）。"""
    try:
        return LLMClient(
            base_url=base_url or None,
            api_key=api_key or None,
            model=model or None,
        ).health_check()
    except Exception:
        return False


def render_llm_panel(config_path: str) -> Tuple[LLMClient, bool, float]:
    """渲染 LLM 配置面板，返回 (client, ok, temperature)。

    temperature 同时持久化到 llm_config.json 的 llm 段（与 base_url/api_key 等同级）。
    """
    st.subheader("🔌 LLM 配置")
    info = prompt_config.load_llm_config(config_path)

    with st.expander("连接参数", expanded=True):
        base_url = st.text_input("Base URL", value=info.get("base_url", "http://localhost:8005/v1"))
        api_key = st.text_input("API Key", value=os.environ.get("LONGCAT_API_KEY", ""), type="password")
        model = st.text_input("模型名称", value=info.get("model", "qwen"))
        timeout = st.number_input(
            "超时 (秒)",
            min_value=5,
            max_value=600,
            value=int(info.get("timeout", 300)),
        )
        max_tokens = st.number_input(
            "最大 tokens",
            min_value=1024,
            max_value=32768,
            value=int(info.get("max_tokens", 8192)),
            step=1024,
        )
        temperature = st.slider(
            "温度 (temperature)",
            min_value=0.0,
            max_value=1.5,
            value=float(info.get("temperature", 0.7)),
            step=0.1,
            help="采样温度：0=最确定，1=平衡，1.5=更有创造性。",
        )
        if st.button(
            "💾 保存到 llm_config.json",
            key="save_llm_cfg",
            width="stretch",
            help="将以上 6 项写入项目根目录 llm_config.json，下次启动自动加载。",
        ):
            try:
                path = prompt_config.save_llm_config(
                    {
                        "base_url": base_url,
                        "api_key": api_key,
                        "model": model,
                        "timeout": int(timeout),
                        "max_tokens": int(max_tokens),
                        "temperature": float(temperature),
                    },
                    config_path,
                )
                st.success(f"已保存到 {path}")
            except Exception as e:  # noqa: BLE001
                st.error(f"保存失败: {e}")

    client = _get_client(base_url, api_key, model, max_tokens, timeout, temperature)

    hc1, hc2 = st.columns([3, 1])
    with hc2:
        if st.button(
            "🔄 重新检测",
            key="recheck_llm",
            width="stretch",
            help="连接参数变更后手动重新检测 LLM 可达性。",
        ):
            _cached_health.clear()
    ok = _cached_health(base_url, api_key, model)
    with hc1:
        if ok:
            st.success("LLM 可达 ✅")
        else:
            st.warning("LLM 不可达 ⚠️")

    if not ok:
        st.caption(
            "无法连接 LLM，分析将失败。请核对：① Base URL（如 "
            "http://localhost:8005/v1）；② 是否已启动 vLLM 服务；③ API Key。"
            "确认后点击「🔄 重新检测」。"
        )

    return client, ok, float(temperature)
