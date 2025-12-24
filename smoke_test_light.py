#!/usr/bin/env python3
"""Smoke test para el Light Reviewer Agent."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from sdk_reviewer.config import Settings
from sdk_reviewer.agent_light import LightReviewerAgent, format_review_result


def test_light_reviewer():
    """Test del reviewer ligero."""
    print("=" * 60)
    print("Light Reviewer Agent - Smoke Test")
    print("=" * 60)

    # Cargar settings
    settings_path = Path(__file__).parent / "reviewer-settings-commit.json"
    settings = Settings.from_file(settings_path)

    print(f"Model: {settings.model}")
    print(f"Proxy: {settings.proxy_url}")
    print(f"CWD: {Path.cwd()}")
    print()

    # Crear agente
    agent = LightReviewerAgent(
        cwd=str(Path.cwd()),
        settings=settings,
    )

    print("Running review...")
    print("-" * 40)

    # Ejecutar review
    decision, details = agent.review()

    print("-" * 40)
    print()
    print("RESULTADO:")
    print("=" * 40)
    print(format_review_result(decision, details))
    print()

    if details:
        print("RAW DETAILS:")
        for k, v in details.items():
            if v is not None:
                print(f"  {k}: {v}")


def test_tools_only():
    """Test solo las tools sin el agente."""
    print("=" * 60)
    print("Tools - Smoke Test")
    print("=" * 60)

    from sdk_reviewer.tools import ToolExecutor

    executor = ToolExecutor(Path.cwd())

    print("\n1. git_status:")
    print(executor.execute("git_status", {}))

    print("\n2. git_staged_files:")
    print(executor.execute("git_staged_files", {}))

    print("\n3. git_diff (primeros 500 chars):")
    diff = executor.execute("git_diff", {"staged_only": False})
    print(diff[:500] if len(diff) > 500 else diff)

    print("\n4. glob *.py:")
    print(executor.execute("glob", {"pattern": "*.py"}))

    print("\n5. read_file (config.py, lines 1-20):")
    print(executor.execute("read_file", {
        "path": "src/sdk_reviewer/config.py",
        "start_line": 1,
        "end_line": 20
    }))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "tools":
        test_tools_only()
    else:
        test_light_reviewer()
