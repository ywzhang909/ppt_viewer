#!/usr/bin/env python3
"""pre-commit 敏感信息检测：阻止硬编码密钥/Token 进入提交。

用法：作为 pre-commit hook 调用，检查暂存区（git diff --cached）中的文件内容。
高置信模式（密钥/Token/私钥/JWT）命中则阻止提交；
邮箱/手机号仅提示（INFO），不阻塞，避免误伤合法示例数据。
"""
import os
import re
import subprocess
import sys

BLOCK_PATTERNS = [
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "Private key"),
    (re.compile(r"ak_[A-Za-z0-9]{16,}"), "API key (ak_ prefix)"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), "JWT"),
    (re.compile(r"(?i)(api[_-]?key|secret|passwd|password)\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}[\"']"), "Generic key assignment"),
]
INFO_PATTERNS = [
    (re.compile(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}"), "Email"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "Chinese phone"),
]


def staged_files():
    out = subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"])
    return [f.decode("utf-8") for f in out.split(b"\0") if f]


def main():
    blocked, info = [], []
    for path in staged_files():
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as fh:
                data = fh.read().decode("utf-8", errors="ignore")
        except OSError:
            continue
        for pat, label in BLOCK_PATTERNS:
            m = pat.search(data)
            if m:
                blocked.append(f"{path}: {label} -> {m.group(0)[:60]}")
        for pat, label in INFO_PATTERNS:
            m = pat.search(data)
            if m:
                info.append(f"{path}: {label} -> {m.group(0)[:60]}")

    if info:
        print("INFO (possibly legitimate, review manually):")
        for i in info:
            print("  ", i)
    if blocked:
        print("BLOCKED: possible sensitive data in staged changes:")
        for b in blocked:
            print("  ", b)
        print("Commit aborted. Remove or redact these before committing.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
