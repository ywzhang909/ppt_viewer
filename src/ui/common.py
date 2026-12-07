"""
Streamlit UI 共用的小工具函数。

任何页面/侧栏组件都可以直接复用：
- derive_student_name：从文件名推导学生姓名
- html_escape：把字符串中的 < > & " ' 转义，避免 st.markdown(unsafe_allow_html=True) 注入
- extract_keywords_from_ppt：从 PPT 文本中抽取研究方向关键词（中文 n-gram 频次 + 停用词过滤）
- join_keywords_for_query：把关键词列表组合成 Zotero 检索 query
"""

import re
from collections import Counter
from typing import Iterable, List, Tuple

# 中文常见停用词（单字 + 常用虚词/连词/量词），不计入关键词
_CN_STOPWORDS = {
    "的",
    "了",
    "是",
    "在",
    "和",
    "与",
    "及",
    "或",
    "但",
    "而",
    "也",
    "都",
    "就",
    "要",
    "对",
    "这",
    "那",
    "我",
    "你",
    "他",
    "她",
    "它",
    "们",
    "把",
    "被",
    "从",
    "到",
    "为",
    "以",
    "由",
    "于",
    "上",
    "下",
    "中",
    "里",
    "外",
    "前",
    "后",
    "内",
    "间",
    "之",
    "其",
    "本",
    "该",
    "此",
    "并",
    "可",
    "能",
    "会",
    "应",
    "则",
    "如",
    "所",
    "通过",
    "进行",
    "使用",
    "采用",
    "方法",
    "研究",
    "工作",
    "实验",
    "分析",
    "结果",
    "目标",
    "内容",
    "主要",
    "本文",
    "提出",
    "基于",
    "针对",
    "实现",
    "设计",
    "一种",
    "一个",
    "以及",
    "因此",
    "但是",
    "具有",
    "存在",
    "首先",
    "然后",
    "最后",
    "同时",
    "包括",
    "其中",
    "由于",
    "所以",
    "得到",
    "可以",
    "需要",
    "根据",
    "表明",
    "提供",
    "构建",
    "结合",
    "完成",
    "开展",
    "情况",
    "方面",
    "部分",
    "相关",
    "不同",
    "两个",
    "一定",
    "当前",
    "未来",
    "目前",
    "我们",
    "你们",
    "他们",
    "么",
    "吗",
    "呢",
    "啊",
    "嗯",
    "哦",
    "哈",
    "啦",
    "嘛",
    "呀",
    "吧",
}


def derive_student_name(filename: str) -> str:
    """从文件名推导学生姓名（与 generate_md_reports.main 规则一致）"""
    name = filename.rsplit(".", 1)[0]
    name = re.sub(r"^\d{4}", "", name)
    name = re.sub(r"学生中期汇报[-_]?", "", name)
    name = re.sub(r"中期汇报[-_]?", "", name)
    name = re.sub(r"\(\d+\)$", "", name)
    return name.strip() or "未知学生"


def html_escape(s: str) -> str:
    """最小 HTML 转义，避免 unsafe_allow_html 注入风险。"""
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _cn_ngrams(text: str, min_n: int = 2, max_n: int = 4) -> Iterable[str]:
    """从 text 抽取连续中文 n-gram（min_n..max_n 字）。"""
    cleaned = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]+", "", text)
    for n in range(min_n, max_n + 1):
        for i in range(len(cleaned) - n + 1):
            gram = cleaned[i : i + n]
            if not gram or gram.isdigit():
                continue
            yield gram


def extract_keywords_from_ppt(ppt_data: dict, top_n: int = 5) -> List[str]:
    """从 PPT 提取研究方向关键词，用于自动生成 Zotero 检索 query。

    启发式：
      1. 收集每页 text 字段，过滤停用词
      2. 抽取 2-4 字中文 n-gram
      3. 按频次降序，长词优先；频次 < 2 的低频词只保留前 2 个
      4. 已被更长词覆盖的子串跳过（避免"学习"覆盖"深度学习"）

    Returns:
        关键词列表（按重要性降序）；若无内容则返回空列表
    """
    from src.pipeline.generate_md_reports import ppt_to_text

    if not ppt_data:
        return []
    text = ppt_to_text(ppt_data)
    if not text or not text.strip():
        return []

    counts: Counter = Counter()
    for gram in _cn_ngrams(text):
        if gram in _CN_STOPWORDS:
            continue
        # 1 字常见虚词（"图"、"表"等）二次过滤
        if len(gram) == 1 and gram in "图表式一二三四五六七八九十":
            continue
        counts[gram] += 1

    # 按频次降序，长词优先
    ranked: List[Tuple[str, int]] = sorted(counts.items(), key=lambda kv: (-kv[1], -len(kv[0])))

    keywords: List[str] = []
    seen_prefix: set = set()
    for word, freq in ranked:
        if freq < 2 and len(keywords) >= 2:
            break
        # 避免被同根词覆盖（已选了"深度学习"就不再选"深度"）
        if any(word in longer for longer in seen_prefix if longer != word):
            continue
        keywords.append(word)
        seen_prefix.add(word)
        if len(keywords) >= top_n:
            break

    return keywords


def join_keywords_for_query(keywords: List[str], sep: str = " ") -> str:
    """把关键词列表组合成 Zotero 检索 query（空格分隔，OR 语义）。"""
    return sep.join(keywords)
