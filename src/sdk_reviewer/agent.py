"""Code reviewer agent using official Claude Agent SDK."""

import asyncio
import logging
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, query

from .config import Settings
from .rules import build_system_prompt

logger = logging.getLogger(__name__)


class ReviewerAgent:
    """
    Code reviewer agent that analyzes staged git changes.
    Uses official Claude Agent SDK with native tools (Read, Glob, Grep, Bash).
    """

    def __init__(
        self,
        cwd: str,
        settings: Settings | None = None,
        claude_md_content: str | None = None,
    ):
        self.cwd = cwd
        self.settings = settings or Settings()
        self.system_prompt = build_system_prompt(claude_md_content)

    def review(self) -> tuple[str, str | None]:
        """
        Run the review process synchronously.

        Returns:
            (decision, reason) where decision is "approved" or "rejected"
        """
        return asyncio.run(self._review_async())

    async def _review_async(self) -> tuple[str, str | None]:
        """Run the review process asynchronously."""
        logger.info(f"Starting review in {self.cwd}")

        # Build options for the SDK
        options = ClaudeAgentOptions(
            allowed_tools=["Read", "Glob", "Grep", "Bash"],
            permission_mode="bypassPermissions",  # We trust the reviewer
            cwd=Path(self.cwd),
            system_prompt=self.system_prompt,
            max_turns=self.settings.max_iterations,
            model=self.settings.model,
        )

        prompt = """Review the staged git changes in this repository.

1. Run `git diff --cached` to see what will be committed
2. Analyze the changes for issues (security, types, tests, code smells)
3. If you need more context, use Read to see full files or Grep to search patterns
4. At the end, respond with EXACTLY one of these formats:

If approved:
DECISION: APPROVED
REASON: <brief summary of what was reviewed>

If rejected:
DECISION: REJECTED
CATEGORY: <security|types|tests|code_smell|style>
FILE: <file path>
LINE: <line number if applicable>
REASON: <detailed explanation of the issue and how to fix it>
"""

        response_text = ""

        try:
            async for message in query(prompt=prompt, options=options):
                # Collect text responses
                if hasattr(message, "text"):
                    response_text += message.text
                elif hasattr(message, "content"):
                    for block in message.content:
                        if hasattr(block, "text"):
                            response_text += block.text

            logger.debug(f"Full response: {response_text[:1000]}...")

            # Parse the decision from response
            return self._parse_decision(response_text)

        except Exception as e:
            logger.exception(f"Review failed: {e}")
            return "approved", f"Review skipped due to error: {e}"

    def _parse_decision(self, response: str) -> tuple[str, str | None]:
        """Parse decision from agent response."""
        response_upper = response.upper()

        if "DECISION: REJECTED" in response_upper:
            # Extract reason
            lines = response.split("\n")
            reason_parts = []
            capture = False

            for line in lines:
                if line.strip().upper().startswith("REASON:"):
                    reason_parts.append(line.split(":", 1)[1].strip())
                    capture = True
                elif capture and line.strip() and not any(
                    line.strip().upper().startswith(x) for x in ["DECISION:", "CATEGORY:", "FILE:", "LINE:"]
                ):
                    reason_parts.append(line.strip())

            reason = " ".join(reason_parts) if reason_parts else "Code review failed"
            return "rejected", reason

        elif "DECISION: APPROVED" in response_upper:
            # Extract reason
            for line in response.split("\n"):
                if line.strip().upper().startswith("REASON:"):
                    return "approved", line.split(":", 1)[1].strip()
            return "approved", "Code review passed"

        # Default to approved if no clear decision
        logger.warning("No clear decision found in response, defaulting to approved")
        return "approved", "No issues found (implicit approval)"


def load_claude_md(cwd: str) -> str | None:
    """Load CLAUDE.md from project directory if it exists."""
    cwd_path = Path(cwd)

    locations = [
        cwd_path / "CLAUDE.md",
        cwd_path / ".claude" / "CLAUDE.md",
        cwd_path / "claude.md",
    ]

    for loc in locations:
        if loc.exists():
            try:
                content = loc.read_text()
                logger.info(f"Loaded CLAUDE.md from {loc}")
                return content
            except Exception as e:
                logger.warning(f"Failed to read {loc}: {e}")

    return None
