from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from .errors import ProjectError
from .models import BookConfig


DEFAULT_CONFIG = """title = "未命名小说"
target_chars = 3000
max_context_tokens = 40000
max_retries = 2
max_output_tokens = 8000
project_budget_cny = 100.0
chapter_budget_cny = 10.0
warn_ratio = 0.8
usd_cny_rate = 7.2

[routes.writer]
name = "deepseek"
base_url = "https://api.deepseek.com"
api_key_env = "DEEPSEEK_API_KEY"
model = "deepseek-v4-pro"
input_price_per_million = 1.32
output_price_per_million = 3.96

[routes.auditor]
name = "gemini"
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
api_key_env = "GEMINI_API_KEY"
model = "gemini-3.6-flash"
input_price_per_million = 0.75
output_price_per_million = 3.75

[routes.deslop]
name = "gemini"
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
api_key_env = "GEMINI_API_KEY"
model = "gemini-3.6-flash"
input_price_per_million = 0.75
output_price_per_million = 3.75

[routes.extractor]
name = "deepseek"
base_url = "https://api.deepseek.com"
api_key_env = "DEEPSEEK_API_KEY"
model = "deepseek-v4-pro"
input_price_per_million = 1.32
output_price_per_million = 3.96
"""


def load_config(path: Path) -> BookConfig:
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
        return BookConfig.model_validate(raw)
    except FileNotFoundError as exc:
        raise ProjectError(f"未找到 {path}，请先运行 novel init") from exc
    except (tomllib.TOMLDecodeError, PydanticValidationError) as exc:
        raise ProjectError(f"配置无效：{exc}") from exc
