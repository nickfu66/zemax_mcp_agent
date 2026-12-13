#!/usr/bin/env python3
r"""check_public.py - 发布前卫生检查。

用法:
    python scripts/check_public.py

检查项:
    1. 绝对个人路径（C:\Users\..., /home/...）
    2. 私有/厂商文件（.zmx .ZDA .agf .ZMF .exe .dll）出现在不该出现的地方
    3. 疑似密钥
    4. 单文件 > 5 MB
    5. cases/ 下的具体任务是否被误加进 git

退出码 1 表示有必须处理的问题。上传 GitHub 前必须通过。
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "build", "dist", ".pytest_cache", ".runtime"}
ALLOWED_BINARY_DIRS = (os.path.join("examples", "forms"),)
BAD_EXT = {".zmx", ".zda", ".agf", ".bgf", ".zmf", ".exe", ".dll", ".lic"}
PATH_PATTERNS = (re.compile(r"[A-Za-z]:\\\\Users\\\\"), re.compile(r"/home/[a-z0-9_]+/"))
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"(api[_-]?key|secret|token)\s*[:=]\s*['\"][^'\"]{12,}"),
)
TEXT_EXT = {".md", ".py", ".json", ".toml", ".yml", ".yaml", ".txt", ".cfg", ".ini"}


def _publishable():
    """列出真正会被发布的文件：已跟踪 + 未跟踪但未被 .gitignore 忽略。

    用 git 判断而不是直接 os.walk，是因为工作目录里常有 `.tmp/`、`snapshots/`、
    `cases/` 这类本地中间产物——它们不会进仓库，扫它们只会制造大量误报，
    把真正的密钥问题淹掉。git 不可用时退回全量遍历。
    """
    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if out.returncode != 0:
            raise RuntimeError(out.stderr)
        names = [n for n in out.stdout.split("\0") if n]
        if names:
            return [os.path.join(ROOT, n) for n in names]
    except Exception:
        pass
    return list(_walk_all())


def _walk_all():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            yield os.path.join(base, name)


def walk():
    return _publishable()


def tracked_cases():
    try:
        out = subprocess.run(
            ["git", "ls-files", "cases"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return [line for line in out.stdout.splitlines() if line.strip()]
    except Exception:
        return []


def main() -> int:
    issues = []
    for path in walk():
        rel = os.path.relpath(path, ROOT)
        ext = os.path.splitext(path)[1].lower()
        size = os.path.getsize(path)
        if size > 5 * 1024 * 1024:
            issues.append(("大文件", rel, "%.1f MB" % (size / 1048576)))
        local_only = (rel.startswith("cases" + os.sep) or rel.startswith("_scratch" + os.sep)
                  or rel.startswith("snapshots" + os.sep))
        if ext in BAD_EXT and not rel.startswith(ALLOWED_BINARY_DIRS) and not local_only:
            issues.append(("二进制/厂商文件", rel, ext))
        # local_only（cases / _scratch / snapshots）已被 .gitignore 排除，不会上传；
        # 若有人 git add -f 强加，下面的 tracked_cases() 会拦下来。
        if ext in TEXT_EXT and size < 2 * 1024 * 1024 and not local_only:
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            for pat in PATH_PATTERNS:
                if pat.search(text):
                    issues.append(("绝对个人路径", rel, pat.pattern))
                    break
            for pat in SECRET_PATTERNS:
                if pat.search(text):
                    issues.append(("疑似密钥", rel, pat.pattern))
                    break

    for rel in tracked_cases():
        if rel.endswith("README.md") or rel.startswith("cases/_模板"):
            continue
        issues.append(("cases 被入库", rel, "私有任务默认不应提交"))

    if not issues:
        print("PASS: 没有发现必须处理的问题")
        return 0
    print("发现 %d 个问题：" % len(issues))
    for kind, rel, detail in issues:
        print("  [%s] %s  (%s)" % (kind, rel, detail))
    print("")
    print("RESULT: FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())
