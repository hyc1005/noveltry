from __future__ import annotations

import subprocess
from pathlib import Path

from .errors import GitError


class GitOps:
    def __init__(self, root: Path):
        self.root = root

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=self.root,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise GitError("未找到 Git，请先安装 Git") from exc
        if check and result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "未知错误"
            raise GitError(message)
        return result

    def require_repo(self) -> None:
        result = self._run("rev-parse", "--is-inside-work-tree", check=False)
        if result.returncode != 0 or result.stdout.strip() != "true":
            raise GitError("当前目录不是 Git 仓库；请先执行 git init 并配置用户信息")

    def preflight(self, paths: list[Path]) -> None:
        self.require_repo()
        for path in paths:
            relative = path.relative_to(self.root).as_posix()
            tracked = self._run("ls-files", "--error-unmatch", "--", relative, check=False)
            if tracked.returncode == 0:
                staged = self._run("diff", "--cached", "--quiet", "--", relative, check=False)
                unstaged = self._run("diff", "--quiet", "--", relative, check=False)
                if staged.returncode != 0 or unstaged.returncode != 0:
                    raise GitError(f"目标文件已有未提交改动，拒绝覆盖：{relative}")

    def commit(self, paths: list[Path], message: str) -> str:
        relative = [path.relative_to(self.root).as_posix() for path in paths]
        self._run("add", "--", *relative)
        result = self._run("commit", "--only", "-m", message, "--", *relative, check=False)
        if result.returncode != 0:
            self._run("restore", "--staged", "--", *relative, check=False)
            raise GitError(result.stderr.strip() or result.stdout.strip() or "Git 提交失败")
        return self._run("rev-parse", "--short", "HEAD").stdout.strip()
