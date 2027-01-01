from __future__ import annotations

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pydantic import BaseModel

from .errors import ProjectError


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def write_json(path: Path, model: BaseModel | dict | list) -> None:
    if isinstance(model, BaseModel):
        payload = json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2)
    else:
        payload = json.dumps(model, ensure_ascii=False, indent=2)
    atomic_write_text(path, payload + "\n")


def read_json(path: Path, model_type: type[BaseModel]) -> BaseModel:
    try:
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProjectError(f"未找到 {path}") from exc
    except Exception as exc:
        raise ProjectError(f"无法读取 {path}：{exc}") from exc


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    other = len(text) - cjk
    return int(cjk * 0.95 + other * 0.28) + 1


@contextmanager
def project_lock(root: Path) -> Iterator[None]:
    lock_path = root / ".novel.lock"
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ProjectError("另一个 novel 进程正在运行（.novel.lock 已存在）") from exc
    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        yield
    finally:
        lock_path.unlink(missing_ok=True)
