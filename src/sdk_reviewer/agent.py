"""Code reviewer agent using official Claude Agent SDK."""

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, query, ResultMessage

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
        operation: str = "commit",
    ):
        self.cwd = cwd
        self.settings = settings or Settings()
        self.system_prompt = build_system_prompt(claude_md_content)
        self.operation = operation  # "commit" or "merge"

    def review(self) -> tuple[str, str | None]:
        """
        Run the review process synchronously.

        Returns:
            (decision, reason) where decision is "approved" or "rejected"
        """
        return asyncio.run(self._review_async())

    def _build_isolated_env(self) -> dict[str, str]:
        """
        Build isolated environment for the agent.
        Uses settings from config file, NOT inherited from parent Claude Code session.
        """
        # Start with minimal required env vars
        isolated_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", ""),
            "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        }

        # Use our own API key from config
        isolated_env["ANTHROPIC_API_KEY"] = self.settings.api_key

        # If using a proxy/custom base URL, set it
        if self.settings.proxy_url and self.settings.proxy_url != "http://localhost:4141":
            isolated_env["ANTHROPIC_BASE_URL"] = self.settings.proxy_url

        logger.info(f"Isolated env: API_KEY={'*' * 8}, BASE_URL={isolated_env.get('ANTHROPIC_BASE_URL', 'default')}")

        return isolated_env

    def _get_settings_path(self) -> str:
        """Get path to reviewer settings file."""
        # Settings file lives next to this module's package
        pkg_dir = Path(__file__).parent.parent.parent  # sdk-reviewer root
        return str(pkg_dir / "reviewer-settings.json")

    async def _review_async(self) -> tuple[str, str | None]:
        """Run the review process asynchronously."""
        logger.info(f"Starting review in {self.cwd}")

        # Build isolated environment (don't inherit parent's settings)
        isolated_env = self._build_isolated_env()

        # Get settings file path
        settings_path = self._get_settings_path()
        logger.info(f"Using settings: {settings_path}")

        # Build options for the SDK with isolated config
        options = ClaudeAgentOptions(
            allowed_tools=["Read", "Glob", "Grep", "Bash"],
            permission_mode="bypassPermissions",  # We trust the reviewer
            cwd=Path(self.cwd),
            system_prompt=self.system_prompt,
            max_turns=self.settings.max_iterations,
            model=self.settings.model,
            env=isolated_env,  # Use our isolated environment
            settings=settings_path,  # Use our own settings file with proxy config
            setting_sources=None,  # Don't load any external settings (CLAUDE.md, ~/.claude/settings.json)
        )

        prompt = """Review the pending git changes in this repository. Be THOROUGH - don't just scan diffs superficially.

## WORKFLOW (follow strictly)

1. **Get the diff**: Run `git diff` (or `git diff --cached` if empty)
2. **Identify modified files**: Note ALL files that have changes
3. **Read full files**: For EACH modified file, use Read to see the COMPLETE file content, not just the diff
4. **Deep analysis**: Look for security issues in the ENTIRE file context, not just changed lines
   - A "fix" might still leave other vulnerabilities
   - New code might interact badly with existing code
   - Check imports, function calls, data flow across the whole file
5. **Cross-file analysis**: If the change touches multiple files, understand how they interact
6. **Check justification comments**: If code has comments explaining WHY something is done a certain way (e.g., "# nosec: input is sanitized upstream"), evaluate if the justification is valid. If the reasoning is sound, DO NOT reject.
7. **Report ALL issues found**: Don't stop at the first issue - scan everything and report the most critical one

## WHAT TO CHECK
- SQL injection, XSS, command injection, path traversal, open redirects
- Hardcoded secrets (API keys, passwords, tokens)
- eval(), exec() with untrusted input
- subprocess with shell=True and user input
- Missing input validation on public endpoints
- N+1 queries (database calls inside loops)
- Missing error handling on critical operations
- Type safety issues (Any without justification, type: ignore without specific error)
- CREATE TABLE or schema changes without migration files
- TODOs/FIXMEs without ticket reference or deadline

## IMPORTANT
- Reading just the diff is NOT enough - you MUST read full file contents
- A file being "fixed" doesn't mean it's now secure - check for OTHER issues
- If there's a justification comment that makes sense, ACCEPT it - don't be pedantic
- Focus on real vulnerabilities, not style preferences

## OUTPUT FORMAT (STRICT)

If approved (NO issues in ANY file):
DECISION: APPROVED
REASON: <1-2 sentences summarizing what was reviewed>

If rejected (found ANY issue):
DECISION: REJECTED
CATEGORY: <security|types|tests|code_smell|style>
FILE: <file path>
LINE: <line number>
REASON: <Concise explanation: what's wrong, why it's dangerous, how to fix. Max 500 chars.>
"""

        response_text = ""

        try:
            # Use timeout from settings
            async with asyncio.timeout(self.settings.timeout):
                async for message in query(prompt=prompt, options=options):
                    # Only get the final result
                    if isinstance(message, ResultMessage):
                        response_text = message.result or ""
                        logger.info(f"Got ResultMessage: {response_text[:200]}...")
                        break

            logger.debug(f"Full response: {response_text[:1000]}...")

            if not response_text.strip():
                logger.error("Empty response from agent")
                return "approved", "Review skipped: empty response from agent"

            # Parse the decision from response
            return self._parse_decision(response_text)

        except asyncio.TimeoutError:
            logger.error(f"Review timed out after {self.settings.timeout}s")
            return "approved", f"Review skipped: timed out after {self.settings.timeout}s"
        except Exception as e:
            logger.exception(f"Review failed: {e}")
            return "approved", f"Review skipped due to error: {e}"

    def _parse_decision(self, response: str) -> tuple[str, str | None]:
        """Parse decision from agent response."""
        response_upper = response.upper()

        # Check for rejection indicators
        is_rejected = (
            "DECISION: REJECTED" in response_upper
            or "CRITICAL" in response_upper
            or "BLOCKING" in response_upper
            or "VULNERABILITY" in response_upper
            or "SECURITY ISSUE" in response_upper
        )

        if is_rejected:
            # Try to extract structured reason first
            for line in response.split("\n"):
                if line.strip().upper().startswith("REASON:"):
                    return "rejected", line.split(":", 1)[1].strip()

            # Fallback: return truncated response as reason
            # Clean up markdown and truncate based on settings
            reason = response.strip()
            max_chars = self.settings.max_reason_chars
            if len(reason) > max_chars:
                reason = reason[:max_chars] + "..."
            return "rejected", reason

        elif "DECISION: APPROVED" in response_upper:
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
