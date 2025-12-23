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

    @classmethod
    def from_file(cls, path: Path | str) -> "Settings":
        """Load settings from JSON file."""
        path = Path(path)
        if not path.exists():
            return cls()

        with open(path) as f:
            data = json.load(f)

        return cls(
            proxy_url=data.get("proxy_url", cls.proxy_url),
            api_key=data.get("api_key", cls.api_key),
            model=data.get("model", cls.model),
            temperature=data.get("temperature", cls.temperature),
            max_tokens=data.get("max_tokens", cls.max_tokens),
            max_iterations=data.get("max_iterations", cls.max_iterations),
            bash_timeout=data.get("bash_timeout", cls.bash_timeout),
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
        )


def get_default_config_path() -> Path:
    """Get default config path."""
    return Path.home() / ".claude-guardian" / "reviewer-config.json"
