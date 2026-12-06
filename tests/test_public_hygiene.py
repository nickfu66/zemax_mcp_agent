"""发布前卫生检查的回归测试：仓库里不能有个人路径/私有文件/密钥。"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_check_public_passes():
    result = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_public.py")],
                            cwd=ROOT, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode == 0, result.stdout + result.stderr
