#!/usr/bin/env python3
"""
Hook entry point for Claude Code PreToolUse.
Intercepts git commit/merge commands and runs the reviewer agent.
"""

import json
import logging
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*Event loop is closed.*")

from sdk_reviewer.agent_light import LightReviewerAgent, format_review_result, load_claude_md
from sdk_reviewer.config import Settings

# Logging - solo a archivo, nivel INFO por defecto
LOG_FILE = Path.home() / ".claude-guardian" / "sdk-reviewer.log"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, mode="a")],
)
logger = logging.getLogger(__name__)


def detect_git_operation(command: str) -> str | None:
    """Detect git operation type from command."""
    if re.search(r"git\s+merge", command):
        return "merge"
    elif re.search(r"git\s+commit", command):
        return "commit"
    return None


def get_settings_for_operation(operation: str) -> Path:
    """Get the appropriate settings file for the git operation."""
    sdk_reviewer_dir = Path(__file__).parent
    if operation == "merge":
        return sdk_reviewer_dir / "reviewer-settings-merge.json"
    return sdk_reviewer_dir / "reviewer-settings-commit.json"


def main() -> int:
    """Main entry point for the hook."""
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    tool_input = input_data.get("tool_input", {})
    command = tool_input.get("command", "")
    cwd = input_data.get("cwd", "")

    operation = detect_git_operation(command)
    if not operation:
        return 0

    if "--no-verify" in command:
        logger.info("Skipping review (--no-verify)")
        return 0

    logger.info(f"Reviewing {operation} in {cwd}")

    settings_path = get_settings_for_operation(operation)
    settings = Settings.from_file(settings_path)

    sdk_reviewer_dir = Path(__file__).parent
    # Intentional: load CLAUDE.md from SDK package, not from user's project.
    # The SDK contains our review rules and best practices - we enforce those,
    # not project-specific preferences.
    claude_md = load_claude_md(str(sdk_reviewer_dir))

    try:
        agent = LightReviewerAgent(
            cwd=cwd,
            settings=settings,
            claude_md_content=claude_md,
        )
        decision, details = agent.review()

        if decision == "rejected":
            formatted = format_review_result(decision, details)
            issues = details.get("issues", []) if details else []
            issue_summary = f"{len(issues)} issue(s)" if issues else "No details"
            # Reminder for Claude Code to double-check staging before retry
            reminder = "\n\n---\nBefore retrying: run `git status` and `git diff --cached` to verify all fixes are properly staged."
            print(json.dumps({"error": f"Code review failed:\n{formatted}{reminder}"}), file=sys.stderr)
            logger.info(f"REJECTED: {issue_summary}")
            return 2

        logger.info("APPROVED")
        return 0

    except Exception as e:
        logger.exception(f"Review error: {e}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
