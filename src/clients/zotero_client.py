"""
Zotero Cloud (Web API v3) 文献检索客户端。

- 使用个人 API Key（Zotero-API-Key 头）访问用户的在线文献库。
- 支持：解析当前用户 userID（/keys/current）、检索 / 读取条目、新增条目。
- 提供 format_zotero_refs() 将检索结果格式化为报告所需的注入块。

仅依赖标准库 requests，未依赖任何 Zotero 本地插件/CLI。
"""

import re

import requests

from src.utils.logger import logger

BASE_URL = "https://api.zotero.org"
_DEFAULT_HEADERS = {"Zotero-API-Version": "3"}


def build_collection_tree(collections: list) -> list:
    """将扁平的 collections 列表转换为按 parentCollection 嵌套的树。

    每个 collection 的 Zotero JSON 形态：
        {"key": "ABC12345", "data": {"key": ..., "name": ..., "parentCollection": false | "<KEY>"}}

    返回树节点列表，每个节点形如：
        {
            "key": "ABC12345",
            "name": "...",
            "parent": false | "<KEY>",
            "children": [<node>, ...],
            "_raw": <original item>,
        }
    根 collections (parentCollection=False) 出现在顶层列表中。
    """
    nodes: dict = {}
    for c in collections or []:
        data = c.get("data", c) if isinstance(c, dict) else {}
        key = data.get("key") or c.get("key", "")
        if not key:
            continue
        nodes[key] = {
            "key": key,
            "name": data.get("name") or "(未命名)",
            "parent": data.get("parentCollection", False),
            "children": [],
            "_raw": c,
        }
    roots: list = []
    for key, node in nodes.items():
        parent = node["parent"]
        if parent and parent in nodes:
            nodes[parent]["children"].append(node)
        else:
            roots.append(node)
    return roots


def flatten_collection_tree(roots: list, indent: int = 0, prefix: str = "") -> list:
    """深度优先展平树为带缩进的 (label, node) 列表，保留层级显示。

    Returns:
        [(label, node_dict), ...]  —— label 已含缩进字符（"  "×层级）
    """
    out: list = []
    for node in roots:
        label = f"{prefix}{node['name']} [{node['key'][:8]}]"
        out.append((label, node))
        if node["children"]:
            child_prefix = prefix + ("  " * max(indent, 1))
            out.extend(flatten_collection_tree(node["children"], indent + 1, child_prefix))
    return out


class ZoteroError(Exception):
    """Zotero API 调用失败。"""


class ZoteroClient:
    """Zotero Web API v3 客户端。"""

    def __init__(self, api_key: str, timeout: int = 30):
        self.api_key = (api_key or os.environ.get("ZOTERO_API_KEY") or "").strip()
        self.timeout = timeout
        self.headers = {**_DEFAULT_HEADERS, "Zotero-API-Key": self.api_key}

    # ---- user / library 解析 ----
    def get_user(self) -> dict:
        """通过 /keys/current 解析当前 API Key 的 userID 与权限。"""
        logger.debug("Zotero get_user")
        r = requests.get(f"{BASE_URL}/keys/current", headers=self.headers, timeout=self.timeout)
        if r.status_code >= 400:
            logger.error("Zotero get_user failed: HTTP {}", r.status_code)
            raise ZoteroError(f"Zotero 鉴权失败（HTTP {r.status_code}）：{r.text[:200]}")
        return r.json()

    def get_user_id(self) -> int:
        user = self.get_user()
        uid = user.get("userID")
        if not uid:
            logger.error("Zotero get_user_id: missing userID in response")
            raise ZoteroError("Zotero 未能解析 userID，请检查 API Key 权限")
        return uid

    def get_groups(self, user_id: int) -> list:
        """列出该 API Key 可访问的群组库。"""
        logger.debug("Zotero get_groups: user_id={}", user_id)
        r = requests.get(
            f"{BASE_URL}/users/{user_id}/groups",
            headers=self.headers,
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            logger.warning("Zotero get_groups failed: HTTP {}", r.status_code)
            return []
        return r.json()

    def list_collections(
        self, library: str, library_id: int, limit: int = 100, start: int = 0
    ) -> list:
        """列出指定 library 下的所有 collections（分组）。"""
        if library not in ("users", "groups"):
            raise ZoteroError(f"library 必须是 users/groups，got {library!r}")
        params = {"limit": limit, "start": start, "format": "json"}
        logger.debug("Zotero list_collections: library={}, library_id={}", library, library_id)
        r = requests.get(
            f"{BASE_URL}/{library}/{library_id}/collections",
            headers=self.headers,
            params=params,
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            logger.error("Zotero list_collections failed: HTTP {}", r.status_code)
            raise ZoteroError(
                f"Zotero 拉取 collections 失败（HTTP {r.status_code}）：{r.text[:200]}"
            )
        return r.json()

    # ---- 检索 / 读取 ----
    def search_items(
        self,
        library: str,
        library_id: int,
        query: str = "",
        qmode: str = "everything",
        item_type: str = "",
        limit: int = 25,
        start: int = 0,
        collection: str = "",
    ) -> tuple:
        """检索条目。library 为 'users' 或 'groups'。返回 (items, total)。"""
        params = {
            "q": query,
            "qmode": qmode,
            "limit": limit,
            "start": start,
            "sort": "date",
            "direction": "desc",
            "format": "json",
        }
        if item_type:
            params["itemType"] = item_type
        url = (
            f"{BASE_URL}/{library}/{library_id}/collections/{collection}/items/top"
            if collection
            else f"{BASE_URL}/{library}/{library_id}/items/top"
        )
        logger.debug("Zotero search_items: url={}, query={}", url, query)
        r = requests.get(
            url,
            headers=self.headers,
            params=params,
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            logger.error("Zotero search_items failed: HTTP {}", r.status_code)
            raise ZoteroError(f"Zotero 检索失败（HTTP {r.status_code}）：{r.text[:200]}")
        total = int(r.headers.get("Total-Results", 0))
        logger.debug("Zotero search_items: items={}, total={}", len(r.json()), total)
        return r.json(), total

    def get_item(self, library: str, library_id: int, item_key: str) -> dict:
        """读取单个条目元数据。"""
        r = requests.get(
            f"{BASE_URL}/{library}/{library_id}/items/{item_key}",
            headers=self.headers,
            params={"format": "json"},
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            raise ZoteroError(f"Zotero 读取条目失败（HTTP {r.status_code}）")
        return r.json()

    # ---- 新增 ----
    def add_item(self, library: str, library_id: int, data: dict) -> str:
        """新增条目。data 需含 itemType（其余可选），body 必须是 JSON 数组。"""
        r = requests.post(
            f"{BASE_URL}/{library}/{library_id}/items",
            headers={**self.headers, "Content-Type": "application/json"},
            json=[data],
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            raise ZoteroError(f"Zotero 新增失败（HTTP {r.status_code}）：{r.text[:200]}")
        resp = r.json()
        if resp.get("failed"):
            raise ZoteroError(f"Zotero 新增失败：{resp['failed']}")
        return resp.get("successful", {}).get("0", "")


# ============================================================
# 条目格式化
# ============================================================


def _authors(data: dict) -> str:
    names = []
    for c in data.get("creators", []):
        if c.get("creatorType") == "author":
            if c.get("name"):
                names.append(c["name"])
            else:
                first = c.get("firstName", "")
                last = c.get("lastName", "")
                names.append((f"{first} {last}").strip())
    return ", ".join(names)


def item_to_citation(data: dict) -> str:
    """将单条 Zotero 条目格式化为文献引用串。"""
    title = data.get("title") or "(无标题)"
    authors = _authors(data)
    venue = data.get("publicationTitle") or ""
    year = ""
    date = data.get("date") or ""
    m = re.match(r"(\d{4})", date)
    if m:
        year = m.group(1)
    doi = data.get("DOI") or ""
    parts = [p for p in [authors, f"“{title}”", venue, year] if p]
    cite = ", ".join(parts)
    if doi:
        cite += f" DOI:{doi}"
    return cite


def format_zotero_refs(items: list, source_label: str = "Zotero 云端文献库") -> str:
    """
    将 Zotero 检索结果格式化为报告注入块（与 format_retrieved_block 兼容，
    供 generate_report 的 retrieved_block 参数使用）。
    """
    if not items:
        return ""
    lines = [
        f"## 【系统检索获得】补充文献（来自 **{source_label}**，报告中必须标注为'系统检索'）",
        "",
    ]
    for i, it in enumerate(items, 1):
        data = it.get("data", it) if isinstance(it, dict) else {}
        lines.append(f"{i}. {item_to_citation(data)}")
    return "\n".join(lines)
