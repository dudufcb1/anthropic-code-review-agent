#!/usr/bin/env python3
"""
Hook entry point for Claude Code PreToolUse.
Intercepts git commit commands and runs the reviewer agent.
"""

import json
import logging
import re
import sys
from pathlib import Path

from sdk_reviewer.agent import ReviewerAgent, load_claude_md
from sdk_reviewer.config import Settings, get_default_config_path

# Configure logging
LOG_FILE = Path.home() / ".claude-guardian" / "sdk-reviewer.log"
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="a"),
    ],
)
logger = logging.getLogger(__name__)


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

    # Only intercept git commit commands
    if not re.search(r"git\s+commit", command):
        logger.info("Not a git commit, skipping")
        return 0

    # Skip if --no-verify flag is present (user explicitly bypassing)
    if "--no-verify" in command:
        logger.warning("--no-verify flag detected, skipping review")
        return 0

    # Load settings
    config_path = get_default_config_path()
    settings = Settings.from_file(config_path)
    logger.info(f"Using model: {settings.model}")

    # Load CLAUDE.md if present
    claude_md = load_claude_md(cwd) if cwd else None
    if claude_md:
        logger.info("CLAUDE.md loaded")

    # Run the reviewer
    try:
        agent = ReviewerAgent(
            cwd=cwd,
            settings=settings,
            claude_md_content=claude_md,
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
