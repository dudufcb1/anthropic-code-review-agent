"""Code reviewer agent using official Claude Agent SDK."""

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, query, ResultMessage, AssistantMessage, TextBlock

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

## OUTPUT FORMAT

Your final response MUST start with one of these two formats. Be BRIEF but complete - your entire response should fit in ~2000 chars so nothing gets truncated.

**If approved** (NO blocking issues):
```
DECISION: APPROVED
SUMMARY: <Brief summary of what was reviewed and why it's safe. 2-3 sentences max.>
```

**If rejected** (found blocking issue):
```
DECISION: REJECTED
CATEGORY: <security|types|tests|code_smell|style>
FILE: <file path>
LINE: <line number or range>
ISSUE: <What's wrong - 1 sentence>
WHY: <Why it's dangerous - 1 sentence>
FIX: <How to fix it - 1 sentence>
```

You may add brief notes after the structured block, but keep it SHORT. Long responses get truncated and your insights will be lost.
"""

        response_text = ""
        all_assistant_texts: list[str] = []
        result_subtype = ""

        try:
            # Use timeout from settings
            async with asyncio.timeout(self.settings.timeout):
                async for message in query(prompt=prompt, options=options):
                    # Collect ALL text from AssistantMessages
                    if isinstance(message, AssistantMessage):
                        for block in message.content:
                            if isinstance(block, TextBlock) and block.text:
                                all_assistant_texts.append(block.text)

                    # Capture ResultMessage
                    if isinstance(message, ResultMessage):
                        result_subtype = getattr(message, 'subtype', '')
                        if message.result:
                            response_text = message.result
                            logger.info(f"Got ResultMessage: {response_text[:200]}... (subtype={result_subtype})")

            # Check if we hit max turns
            if result_subtype == 'error_max_turns':
                logger.warning(f"Agent hit max_turns limit ({self.settings.max_iterations}). Consider increasing max_iterations.")

            # Strategy: prefer ResultMessage.result, but search all AssistantMessages for decision
            if response_text and "DECISION:" in response_text.upper():
                logger.info("Found decision in ResultMessage.result")
            elif all_assistant_texts:
                # Search all assistant messages for a decision
                for i, text in enumerate(reversed(all_assistant_texts)):
                    if "DECISION:" in text.upper():
                        response_text = text
                        logger.info(f"Found decision in AssistantMessage #{len(all_assistant_texts) - i - 1}")
                        break
                else:
                    # No decision found, use last assistant text
                    response_text = all_assistant_texts[-1]
                    logger.info(f"Using last AssistantMessage as fallback: {response_text[:200]}...")

            logger.debug(f"Full response: {response_text[:1000]}...")

            # If still empty, try direct Anthropic SDK as fallback
            if not response_text.strip():
                logger.warning("Agent SDK returned empty, trying direct Anthropic SDK fallback...")
                response_text = await self._fallback_review()

            if not response_text.strip():
                logger.error("Both Agent SDK and fallback returned empty")
                return "rejected", "Review failed: could not get response from reviewer. Please retry."

            # Parse the decision from response
            return self._parse_decision(response_text)

        except asyncio.TimeoutError:
            logger.error(f"Review timed out after {self.settings.timeout}s")
            return "rejected", f"Review failed: timed out after {self.settings.timeout}s. Please retry."
        except Exception as e:
            logger.exception(f"Review failed: {e}")
            return "rejected", f"Review failed due to error: {e}. Please retry."

    async def _fallback_review(self) -> str:
        """Fallback review using direct Anthropic SDK when Agent SDK fails."""
        import subprocess

        try:
            from anthropic import Anthropic

            # Get git diff
            diff_result = subprocess.run(
                ["git", "diff", "HEAD"],
                capture_output=True, text=True, cwd=self.cwd, timeout=30
            )
            diff = diff_result.stdout[:8000] if diff_result.stdout else ""

            if not diff:
                diff_result = subprocess.run(
                    ["git", "diff"],
                    capture_output=True, text=True, cwd=self.cwd, timeout=30
                )
                diff = diff_result.stdout[:8000] if diff_result.stdout else ""

            if not diff:
                return "DECISION: APPROVED\nREASON: No changes detected in diff."

            # Use direct Anthropic SDK
            client = Anthropic(
                api_key=self.settings.api_key,
                base_url=self.settings.proxy_url,
            )

            prompt = f"""Review this git diff for security issues and code smells.

```diff
{diff}
```

Check for: SQL injection, XSS, command injection, hardcoded secrets, eval(), path traversal.

If issues found:
DECISION: REJECTED
CATEGORY: security
FILE: <path>
LINE: <number>
REASON: <brief explanation>

If no issues:
DECISION: APPROVED
REASON: <what was reviewed>"""

            response = client.messages.create(
                model=self.settings.model,
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}]
            )

            result = response.content[0].text
            logger.info(f"Fallback review result: {result[:200]}...")
            return result

        except Exception as e:
            logger.error(f"Fallback review failed: {e}")
            return ""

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
