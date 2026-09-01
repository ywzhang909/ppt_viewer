#!/usr/bin/env python3
"""
PPT / 文本文件 → 幻灯片 JSON 提取器

将上传的 .pptx（或纯文本 .txt / .md）转换为与 extracted_ppt_data.json
一致的结构，供后续 LLM 分析管道（generate_md_reports / scoring_engine）使用。

输出结构:
    {
      "slide_count": int,
      "slides": [
        {"slide_num": int, "shapes": [{"type": int, "name": str, "text": [..], "table": [[..]]}]}
      ]
    }

纯文本文件会被包装为单张"幻灯片"（文本直接作为 shapes[0].text），
以便复用同一套下游管道。
"""

import io
import json
import sys
from typing import Dict, Any, List


def extract_pptx_bytes(pptx_bytes: bytes, filename: str = "upload.pptx") -> Dict[str, Any]:
    """
    从 .pptx 文件字节流中提取幻灯片结构。

    Args:
        pptx_bytes: .pptx 文件的原始字节
        filename: 文件名（仅用于错误信息）

    Returns:
        与 extracted_ppt_data.json 一致的结构:
        {"slide_count": N, "slides": [{"slide_num", "shapes": [...]}]}

    Raises:
        ValueError: 无法解析 PPTX（文件损坏或格式不支持）
    """
    try:
        from pptx import Presentation
    except ImportError:
        raise ValueError("缺少 python-pptx 依赖，请先安装: pip install python-pptx")

    try:
        prs = Presentation(io.BytesIO(pptx_bytes))
    except Exception as e:
        raise ValueError(f"无法解析 PPTX 文件 '{filename}': {e}")

    slides = []
    for i, slide in enumerate(prs.slides, 1):
        shapes = []
        for shape in slide.shapes:
            entry: Dict[str, Any] = {
                "type": int(shape.shape_type) if shape.shape_type is not None else 0,
                "name": getattr(shape, "name", ""),
            }

            # 文本框
            if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                text = []
                for para in shape.text_frame.paragraphs:
                    # 优先使用 run 级文本（保留格式），回退整段文本
                    runs = [r.text for r in para.runs] if para.runs else [para.text]
                    t = "".join(runs).strip()
                    if t:
                        text.append(t)
                if text:
                    entry["text"] = text

            # 表格
            if getattr(shape, "has_table", False) and shape.has_table:
                table = []
                for row in shape.table.rows:
                    table.append([cell.text for cell in row.cells])
                entry["table"] = table

            if "text" in entry or "table" in entry:
                shapes.append(entry)

        slides.append({"slide_num": i, "shapes": shapes})

    return {"slide_count": len(slides), "slides": slides}


def extract_text_file(text: str, filename: str = "upload.txt") -> Dict[str, Any]:
    """
    将纯文本文件包装为单张"幻灯片"结构。

    文本按行拆分，作为 shapes[0].text，便于复用下游管道。
    """
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    shapes = []
    if lines:
        shapes.append({"type": 17, "name": "文本内容", "text": lines})
    return {"slide_count": 1 if shapes else 0, "slides": [{"slide_num": 1, "shapes": shapes}]}


def extract_file(filename: str, data: bytes) -> Dict[str, Any]:
    """
    按扩展名分发：.pptx 走二进制解析，其余按文本处理。

    Args:
        filename: 上传文件名
        data: 文件原始字节

    Returns:
        幻灯片 JSON 结构

    Raises:
        ValueError: 不支持的格式或无法解析
    """
    name_lower = filename.lower()
    if name_lower.endswith(".pptx"):
        return {"slide_count": 0, "slides": [], **extract_pptx_bytes(data, filename)}
    if name_lower.endswith((".txt", ".md", ".markdown", ".text")):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("gbk", errors="replace")
        return extract_text_file(text, filename)
    # 兜底：尝试按文本读取
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("gbk", errors="replace")
    return extract_text_file(text, filename)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python ppt_extractor.py <file.pptx|file.txt> [out.json]")
        sys.exit(1)

    path = sys.argv[1]
    with open(path, "rb") as f:
        raw = f.read()

    result = extract_file(path, raw)

    out = sys.argv[2] if len(sys.argv) > 2 else None
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(payload)
        print(f"已保存: {out} (slide_count={result['slide_count']})")
    else:
        print(payload)
