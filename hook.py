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

# Suppress asyncio subprocess cleanup warnings
warnings.filterwarnings("ignore", message=".*Event loop is closed.*")

from sdk_reviewer.agent import ReviewerAgent, load_claude_md
from sdk_reviewer.config import Settings, get_default_config_path

# Configure logging
LOG_FILE = Path.home() / ".claude-guardian" / "sdk-reviewer.log"
logging.basicConfig(
    level=logging.DEBUG,  # Changed to DEBUG for more detail
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="a"),
    ],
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
        # Use gpt-5.1-mini for merges (more thorough)
        return sdk_reviewer_dir / "reviewer-settings-merge.json"
    else:
        # Use haiku for commits (faster)
        return sdk_reviewer_dir / "reviewer-settings-commit.json"


def main() -> int:
    """Main entry point for the hook."""
    logger.info("=== SDK Reviewer Hook Started ===")

    # Read input from stdin
    try:
        input_data = json.load(sys.stdin)
        logger.info(f"Input keys: {list(input_data.keys())}")
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse input: {e}")
        return 0  # Don't block on parse errors

    # Extract command and cwd
    tool_input = input_data.get("tool_input", {})
    command = tool_input.get("command", "")
    cwd = input_data.get("cwd", "")

    logger.info(f"CWD: {cwd}")
    logger.info(f"Command: {command[:100]}...")

    # Detect git operation
    operation = detect_git_operation(command)
    if not operation:
        logger.info("Not a git commit/merge, skipping")
        return 0

    logger.info(f"Git operation: {operation}")

    # Skip if --no-verify flag is present (user explicitly bypassing)
    if "--no-verify" in command:
        logger.warning("--no-verify flag detected, skipping review")
        return 0

    # Load settings based on operation type
    settings_path = get_settings_for_operation(operation)
    settings = Settings.from_file(settings_path)
    logger.info(f"Using settings: {settings_path.name}")
    logger.info(f"Using model: {settings.model}")

    # Load CLAUDE.md from the sdk-reviewer project (not the target project)
    # This contains our review rules and best practices
    sdk_reviewer_dir = Path(__file__).parent
    claude_md = load_claude_md(str(sdk_reviewer_dir))
    if claude_md:
        logger.info(f"CLAUDE.md loaded from sdk-reviewer ({len(claude_md)} chars)")
        logger.debug(f"CLAUDE.md preview: {claude_md[:500]}...")
    else:
        logger.warning("No CLAUDE.md found in sdk-reviewer project!")

    # Run the reviewer
    try:
        agent = ReviewerAgent(
            cwd=cwd,
            settings=settings,
            claude_md_content=claude_md,
            operation=operation,  # Pass operation type to agent
        )
        decision, reason = agent.review()

        logger.info(f"Decision: {decision}")
        logger.info(f"Reason: {reason}")

        if decision == "rejected":
            # Output error to stderr for Claude Code to display
            error_msg = {
                "error": f"Code review failed: {reason}",
            }
            print(json.dumps(error_msg), file=sys.stderr)
            logger.info("BLOCKED")
            return 2  # Exit code 2 blocks the tool

        logger.info("APPROVED")
        return 0

    except Exception as e:
        logger.exception(f"Review failed with error: {e}")
        # Don't block on errors - let the commit proceed
        return 0


if __name__ == "__main__":
    sys.exit(main())
