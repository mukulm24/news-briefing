import os
from pathlib import Path

PROMPT_VERSION = os.environ.get("NEWS_AGENT_PROMPT_VERSION", "newsroom-v6")
PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"


def load_prompt(name: str) -> str:
    prompt_path = PROMPT_DIR / name
    if not prompt_path.is_file():
        raise FileNotFoundError(f"Required prompt file is missing: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8").strip()
