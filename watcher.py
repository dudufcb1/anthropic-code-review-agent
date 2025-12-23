#!/usr/bin/env python3
"""
PostToolUse hook - Senior Dev watcher using Claude Agent SDK.
Runs every N edits, reviews all uncommitted changes with full context.
Non-blocking, just asks curious questions.
"""

import asyncio
import json
import logging
import sys
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, query, AssistantMessage, TextBlock

# Configure logging
LOG_FILE = Path.home() / ".claude-guardian" / "watcher.log"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, mode="a")],
)
logger = logging.getLogger(__name__)

# Check every N edits
CHECK_FREQUENCY = 5
STATE_FILE = Path.home() / ".claude-guardian" / "watcher_state.json"


def should_check() -> bool:
    """Only check every N edits to reduce noise."""
    try:
        state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"count": 0}
        state["count"] = state.get("count", 0) + 1
        STATE_FILE.write_text(json.dumps(state))
        check = state["count"] % CHECK_FREQUENCY == 0
        logger.info(f"Edit count: {state['count']}, will check: {check}")
        return check
    except Exception:
        return True


def get_settings_path() -> str:
    """Get path to watcher settings file."""
    return str(Path(__file__).parent / "reviewer-settings-commit.json")


async def run_watcher(cwd: str) -> str | None:
    """Run the senior dev watcher with Agent SDK."""

    settings_path = get_settings_path()
    logger.info(f"Using settings: {settings_path}")

    options = ClaudeAgentOptions(
        allowed_tools=["Read", "Glob", "Grep", "Bash"],
        permission_mode="bypassPermissions",
        cwd=Path(cwd),
        max_turns=5,  # Keep it short
        model="haiku",  # Fast model
        settings=settings_path,
        setting_sources=None,
    )

    prompt = """Revisa los cambios sin commitear con `git diff`. Si algo te llama la atencion, haz UNA pregunta corta.

Cosas que te harian preguntar:
- SQL injection, command injection, path traversal
- Secrets/passwords hardcodeados
- Endpoints sin auth o error handling
- Codigo que va a causar problemas despues

IMPORTANTE: Responde SOLO con la pregunta (max 30 palabras). Sin explicaciones, sin proceso, sin pasos. Solo la pregunta.

Si todo esta bien, responde: OK"""

    response_text = ""

    try:
        async with asyncio.timeout(60):  # 1 minute max
            async for message in query(prompt=prompt, options=options):
                # Only get final text from AssistantMessage
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            response_text += block.text

        logger.info(f"Watcher response: {response_text[:200]}")

        # If not OK, return the question (truncate to avoid long outputs)
        result = response_text.strip()
        if result.upper() != "OK" and result:
            # Extract just the question (last line usually)
            lines = [l.strip() for l in result.split("\n") if l.strip() and "?" in l]
            if lines:
                return lines[-1][:150]  # Last question, max 150 chars
            return result[:150]
        return None

    except asyncio.TimeoutError:
        logger.warning("Watcher timed out")
        return None
    except Exception as e:
        logger.error(f"Watcher failed: {e}")
        return None


def main() -> int:
    logger.info("=== Watcher Hook ===")

    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse input: {e}")
        return 0

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})
    cwd = input_data.get("cwd", "")

    # Only track Edit/Write
    if tool_name not in ["Edit", "Write", "MultiEdit"]:
        return 0

    # Skip non-code files
    file_path = tool_input.get("file_path", "")
    ext = Path(file_path).suffix.lower()
    code_extensions = {".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".rb", ".go", ".java", ".sql", ".prisma"}
    if ext not in code_extensions:
        logger.info(f"Skipping non-code file: {file_path}")
        return 0

    # Only check every N edits
    if not should_check():
        return 0

    logger.info(f"Running watcher in {cwd}")

    # Run the watcher
    question = asyncio.run(run_watcher(cwd))

    if question:
        # Output as additional context (non-blocking)
        output = {
            "hookSpecificOutput": {
                "additionalContext": f"\n[Senior Dev]: {question}\n"
            }
        }
        print(json.dumps(output))
        logger.info(f"Question: {question}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
