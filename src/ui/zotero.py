"""
Zotero 云端配置 + 扫描/选择面板。

功能分层：
  - render_zotero_panel()：渲染整个侧边栏的 Zotero 配置 UI
      ① API Key / 库类型 / 库 ID（默认留空=全库） / 检索关键词（按 PPT 方向自动生成）
      ② 「自动解析 ID」按钮（调用 /keys/current）
      ③ 「扫描 Zotero 库」按钮（解析 userID / 群组 / collections）
      ④ library 与 collection 的下拉选择（collection 树形显示）
      ⑤ 「💾 保存到 llm_config.json」按钮（持久化 zotero 段）

返回值：dict，含本面板内用户输入的关键状态
  {
    "zotero_key", "zotero_lib_type", "zotero_lib_id", "zotero_query",
    "zotero_limit", "zotero_collection", "zotero_lib_type_effective",
    "zotero_lib_id_effective",
  }
"""

from typing import Dict, Optional

import streamlit as st

from src.clients.zotero_client import (
    ZoteroClient,
    build_collection_tree,
    flatten_collection_tree,
)
from src.config import prompt_config
from src.ui.common import extract_keywords_from_ppt, join_keywords_for_query


def render_zotero_panel(
    config_path: str,
    llm_timeout: int,
    ppt_data: Optional[dict] = None,
) -> Dict:
    """渲染 Zotero 配置面板并返回关键状态。

    Args:
        config_path: llm_config.json 路径
        llm_timeout: LLM 客户端超时（透传给 ZoteroClient）
        ppt_data: 当前已上传的 PPT 数据；提供时自动从 PPT 抽取关键词填入检索 query
    """
    st.subheader("📚 Zotero 云端配置")
    st.caption("配置后可检索/读取云端文献；留空则仅参考 PPT 内提及的文献。")
    defaults = prompt_config.load_zotero_config(config_path)

    zotero_key = st.text_input(
        "Zotero API Key",
        value=st.session_state.get("zotero_key") or defaults.get("api_key", ""),
        type="password",
        help="在 Zotero → 设置 → 安全 → 开发者设置 中创建 API Key。",
    )
    zotero_lib_type = st.selectbox(
        "文献库类型",
        ["users", "groups"],
        index=0 if defaults.get("lib_type", "users") == "users" else 1,
        help="users=个人库；groups=群组库。",
    )
    # 文献库 ID：默认留空（=全库），点击「自动解析」后才填 userID
    _lib_id_default = st.session_state.get("zotero_lib_id") or defaults.get("lib_id", "")
    zotero_lib_id = st.text_input(
        "文献库 ID",
        value=_lib_id_default,
        placeholder="留空=全库检索",
        help="默认留空=全库；运行时会自动解析 userID。点击下方「自动解析」按钮可立即获取 userID。",
        key="zotero_lib_id_input",
    )
    if zotero_key and st.button(
        "✨ 自动解析 ID",
        key="auto_zotero_id",
        width="stretch",
        help="调用 /keys/current 获取当前 API Key 的 userID，"
        "users 类型会填入个人库 ID；groups 类型会尝试解析首个可访问群组 ID。",
    ):
        try:
            _zc = ZoteroClient(zotero_key, timeout=int(llm_timeout))
            uid = _zc.get_user_id()
            st.session_state["zotero_lib_id"] = str(uid)
            st.success(f"已解析 userID = {uid}")
            st.rerun()
        except Exception as e:
            st.error(f"解析失败：{e}")

    # 检索关键词：优先用 session_state/默认值；提供 ppt_data 时自动生成
    _query_default = st.session_state.get("zotero_query") or defaults.get("query", "")
    auto_keywords: list = []
    if ppt_data and not _query_default:
        auto_keywords = extract_keywords_from_ppt(ppt_data, top_n=5)
        if auto_keywords:
            _query_default = join_keywords_for_query(auto_keywords)
    zotero_query = st.text_input(
        "检索关键词（可选）",
        value=_query_default,
        placeholder="留空=读取最近文献",
        help=(
            "留空=读取最近文献；填写则按关键词检索。"
            + (
                f"\n\n🎯 已根据 PPT 方向自动生成：{join_keywords_for_query(auto_keywords)}"
                if auto_keywords
                else "\n\n（未提供 PPT 文本，留空读取最近文献）"
            )
        ),
    )
    if auto_keywords and not st.session_state.get("zotero_query"):
        st.session_state["zotero_query"] = zotero_query
    zotero_limit = st.slider(
        "检索条数",
        1,
        50,
        int(defaults.get("limit", 10)),
        1,
        key="zotero_limit",
    )
    st.session_state["zotero_key"] = zotero_key
    st.session_state["zotero_lib_id"] = zotero_lib_id
    st.session_state["zotero_query"] = zotero_query

    if zotero_key:
        _render_zotero_scanner(zotero_key, zotero_lib_type, zotero_lib_id, llm_timeout)

    st.session_state["zotero_collection"] = st.session_state.get("zotero_scan", {}).get(
        "collection_key", defaults.get("collection_key", "")
    )
    st.session_state["zotero_lib_type_effective"] = (
        st.session_state.get("zotero_scan", {}).get("lib_type") or zotero_lib_type
    )
    st.session_state["zotero_lib_id_effective"] = str(
        st.session_state.get("zotero_scan", {}).get("lib_id") or zotero_lib_id
    ).strip()

    if st.button(
        "💾 保存到 llm_config.json",
        key="save_zotero_cfg",
        width="stretch",
        help="将以上参数（含选中的 collection）写入项目根目录 llm_config.json，下次启动自动加载。",
    ):
        try:
            path = prompt_config.save_zotero_config(
                {
                    "api_key": zotero_key,
                    "lib_type": zotero_lib_type,
                    "lib_id": zotero_lib_id,
                    "query": zotero_query,
                    "limit": int(zotero_limit),
                    "collection_key": st.session_state.get("zotero_collection", ""),
                },
                config_path,
            )
            st.success(f"已保存到 {path}")
        except Exception as e:
            st.error(f"保存失败: {e}")

    if zotero_key:
        st.success("Zotero 已配置 ✅（将用于检索文献）")
    else:
        st.info("未配置 Zotero（仅参考 PPT 内文献）")

    return {
        "zotero_key": zotero_key,
        "zotero_lib_type": zotero_lib_type,
        "zotero_lib_id": zotero_lib_id,
        "zotero_query": zotero_query,
        "zotero_limit": zotero_limit,
        "zotero_collection": st.session_state.get("zotero_collection", ""),
        "zotero_lib_type_effective": st.session_state.get(
            "zotero_lib_type_effective", zotero_lib_type
        ),
        "zotero_lib_id_effective": st.session_state.get("zotero_lib_id_effective", zotero_lib_id),
    }


def _render_zotero_scanner(
    zotero_key: str,
    zotero_lib_type: str,
    zotero_lib_id: Optional[str],
    llm_timeout: int,
) -> None:
    """扫描 userID / 群组 / collections，让用户选择 library 和 collection。"""
    scan_key = (
        f"zotero_scan::{zotero_key[-6:]}::{zotero_lib_type}::"
        f"{st.session_state.get('zotero_lib_id', '')}"
    )
    scan_clicked = st.button(
        "🔍 扫描 Zotero 库（解析 userID / 群组 / collections）",
        key="scan_zotero",
        width="stretch",
        help="调用 /keys/current、/users/{id}/groups、/{library}/{id}/collections"
        " 拉取可访问的库与分组。",
    )
    if not (scan_clicked or scan_key in st.session_state):
        return

    scan_state = st.session_state.setdefault(scan_key, {})
    if scan_clicked or "data" not in scan_state:
        with st.spinner("🔍 正在连接 Zotero..."):
            try:
                zc = ZoteroClient(zotero_key, timeout=int(llm_timeout))
                info: Dict = {"api_key_masked": zotero_key[:4] + "..." + zotero_key[-4:]}
                me = zc.get_user()
                info["user_id"] = me.get("userID")
                info["username"] = me.get("username")
                info["access"] = me.get("access", {})
                groups = zc.get_groups(me["userID"]) if me.get("userID") else []
                info["groups"] = groups or []

                if zotero_lib_type == "users":
                    active_lib_id = me.get("userID")
                else:
                    lib_id_str = zotero_lib_id.strip()
                    if lib_id_str.isdigit():
                        active_lib_id = int(lib_id_str)
                    elif groups:
                        active_lib_id = groups[0]["id"]
                    else:
                        active_lib_id = None

                info["active_lib_id"] = active_lib_id
                collections: list = []
                if active_lib_id is not None:
                    collections = zc.list_collections(zotero_lib_type, active_lib_id, limit=200)
                info["collections"] = collections
                scan_state["data"] = info
                scan_state["error"] = None
            except Exception as e:
                scan_state["error"] = f"{type(e).__name__}: {e}"

    err = scan_state.get("error")
    if err:
        st.error(f"扫描失败：{err}")
        return

    info = scan_state["data"]
    st.success(
        f"已连接 Zotero ✅  userID={info.get('user_id')}"
        + (f"  username={info['username']}" if info.get("username") else "")
    )

    lib_opts: list = []
    lib_map: list = []  # [(label, lib_type, lib_id), ...]
    personal_label = f"👤 我的个人库 (ID={info.get('user_id')})"
    lib_opts.append(personal_label)
    lib_map.append((personal_label, "users", info.get("user_id")))
    for g in info.get("groups", []):
        label = f"👥 群组: {g.get('name', g.get('id'))} (ID={g.get('id')})"
        lib_opts.append(label)
        lib_map.append((label, "groups", g.get("id")))

    picked_lib = st.selectbox(
        "选择 Library",
        lib_opts,
        key=f"pick_lib::{scan_key}",
        help="个人库 + 可访问的群组库",
    )
    picked_entry = next((m for m in lib_map if m[0] == picked_lib), lib_map[0])
    lib_type_picked, lib_id_picked, _ = picked_entry[1], picked_entry[2], ""

    coll_key = f"{scan_key}::{lib_type_picked}::{lib_id_picked}"
    coll_state = st.session_state.setdefault(coll_key, {})
    if coll_state.get("lib_id") != lib_id_picked or "items" not in coll_state:
        try:
            zc = ZoteroClient(zotero_key, timeout=int(llm_timeout))
            colls = zc.list_collections(lib_type_picked, lib_id_picked, limit=200)
            coll_state["items"] = colls
            coll_state["lib_id"] = lib_id_picked
            coll_state["lib_type"] = lib_type_picked
            coll_state["error"] = None
        except Exception as e:
            coll_state["error"] = f"{type(e).__name__}: {e}"

    _coll_err = coll_state.get("error")
    if _coll_err:
        st.error(f"Collections 拉取失败：{_coll_err}")
        return
    collections = coll_state.get("items", [])
    roots = build_collection_tree(collections)
    flat = flatten_collection_tree(roots)
    coll_opts = ["🌐 整库（不限 collection）"] + [label for label, _ in flat]
    coll_nodes: Dict = {label: node for label, node in flat}
    picked_coll_label = st.selectbox(
        "选择 Collection（可选）",
        coll_opts,
        key=f"pick_coll::{scan_key}",
        help="子 collection 通过缩进展示；选择具体分组后，"
        "检索/读取将限定在该 collection 下的 top-level items。",
    )
    if picked_coll_label.startswith("🌐"):
        picked_coll_key = ""
    else:
        picked_coll_key = (
            coll_nodes[picked_coll_label]["key"] if picked_coll_label in coll_nodes else ""
        )

    with st.expander(
        f"📊 共 {len(collections)} 个 collections（树形预览）",
        expanded=False,
    ):
        if roots:
            st.markdown("\n".join(f"- **{n['name']}** `[{n['key'][:8]}]`" for n in roots))
        else:
            st.caption("（无 collections）")

    st.session_state["zotero_scan"] = {
        "lib_type": lib_type_picked,
        "lib_id": lib_id_picked,
        "collection_key": picked_coll_key,
        "collection_label": picked_coll_label,
    }

    with st.expander("📊 扫描结果明细", expanded=False):
        st.json(
            {
                "user_id": info.get("user_id"),
                "username": info.get("username"),
                "access": info.get("access"),
                "groups": [
                    {
                        "id": g.get("id"),
                        "name": g.get("name"),
                        "owner": g.get("owner"),
                        "type": g.get("type"),
                    }
                    for g in info.get("groups", [])
                ],
                "collections_count": len(collections),
            }
        )
