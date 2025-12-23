"""Configuration for the reviewer agent."""

from dataclasses import dataclass
from pathlib import Path
import json


@dataclass
class Settings:
    """Reviewer agent settings."""

    proxy_url: str = "http://localhost:4141"
    api_key: str = "dummy"
    model: str = "gpt-4.1"
    temperature: float = 0.3
    max_tokens: int = 4096
    max_iterations: int = 10
    bash_timeout: int = 30
    timeout: int = 180  # Review timeout in seconds
    max_reason_chars: int = 1000  # Max chars for rejection reason

    @classmethod
    def from_file(cls, path: Path | str) -> "Settings":
        """Load settings from JSON file."""
        path = Path(path)
        if not path.exists():
            return cls()

        with open(path) as f:
            data = json.load(f)

        # Get env block if present (new format)
        env = data.get("env", {})

        return cls(
            proxy_url=env.get("ANTHROPIC_BASE_URL", data.get("proxy_url", cls.proxy_url)),
            api_key=env.get("ANTHROPIC_AUTH_TOKEN", data.get("api_key", cls.api_key)),
            model=env.get("ANTHROPIC_MODEL", data.get("model", cls.model)),
            temperature=data.get("temperature", cls.temperature),
            max_tokens=data.get("max_tokens", cls.max_tokens),
            max_iterations=data.get("max_iterations", cls.max_iterations),
            bash_timeout=data.get("bash_timeout", cls.bash_timeout),
            timeout=data.get("timeout", cls.timeout),
            max_reason_chars=data.get("max_reason_chars", cls.max_reason_chars),
        )

    @classmethod
    def from_env(cls) -> "Settings":
        """Load settings from environment variables."""
        import os

        return cls(
            proxy_url=os.getenv("REVIEWER_PROXY_URL", cls.proxy_url),
            api_key=os.getenv("REVIEWER_API_KEY", cls.api_key),
            model=os.getenv("REVIEWER_MODEL", cls.model),
            temperature=float(os.getenv("REVIEWER_TEMPERATURE", str(cls.temperature))),
            max_tokens=int(os.getenv("REVIEWER_MAX_TOKENS", str(cls.max_tokens))),
            max_iterations=int(os.getenv("REVIEWER_MAX_ITERATIONS", str(cls.max_iterations))),
            bash_timeout=int(os.getenv("REVIEWER_BASH_TIMEOUT", str(cls.bash_timeout))),
            timeout=int(os.getenv("REVIEWER_TIMEOUT", str(cls.timeout))),
            max_reason_chars=int(os.getenv("REVIEWER_MAX_REASON_CHARS", str(cls.max_reason_chars))),
        )


def get_default_config_path() -> Path:
    """Get default config path."""
    return Path.home() / ".claude-guardian" / "reviewer-config.json"
