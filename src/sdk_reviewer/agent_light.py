"""Code reviewer agent usando Anthropic SDK con prompt caching."""

import logging
import os
from pathlib import Path
from typing import Any

from anthropic import Anthropic

from .config import Settings
from .rules import build_system_prompt
from .tools import ReviewerTools

logger = logging.getLogger(__name__)

DEBUG = os.environ.get("SDK_REVIEWER_DEBUG", "0") == "1"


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


class LightReviewerAgent:
    """Code reviewer usando Anthropic SDK con prompt caching."""

    # Límite conservador para dejar espacio para respuesta
    MAX_CONTEXT_TOKENS = 100000
    # Aproximación: 1 token ~ 4 caracteres
    CHARS_PER_TOKEN = 4

    def __init__(
        self,
        cwd: str,
        settings: Settings | None = None,
        claude_md_content: str | None = None,
    ):
        self.cwd = Path(cwd)
        self.settings = settings or Settings()
        self.system_prompt = self._build_system_prompt(claude_md_content)
        self.tools = ReviewerTools(cwd)

    def _build_system_prompt(self, claude_md_content: str | None) -> str:
        """Construye el system prompt completo."""
        base = build_system_prompt(claude_md_content)

        reviewer_instructions = """

## YOUR ROLE

You are a senior developer performing code review. You are also an INTELLIGENT AGENT
that knows how to use tools efficiently. You READ and UNDERSTAND code, not just
pattern-match. You analyze the files involved in a diff, understand their logic,
and check how they relate to the rest of the codebase.

## TOOL USAGE GUIDE (CRITICAL - READ THIS FIRST)

You have access to tools. Use them INTELLIGENTLY:

### `read_file` - The Scholar
USE WHEN: You need to see actual code content.
HOW TO USE:
- For files <300 lines: `read_file(path="file.py")` - reads whole file
- For files >300 lines: You MUST use pagination:
  - `read_file(path="file.py", offset=1, limit=150)` - first 150 lines
  - `read_file(path="file.py", offset=151, limit=150)` - next 150 lines
- To read staged version: `read_file(path="file.py", staged=true)`
- When reviewing a diff, calculate which lines changed and read ONLY those sections:
  - If diff shows lines 45-60 changed, use `read_file(path="file.py", offset=30, limit=50)`
  - This gives you context around the change without wasting tokens

NEVER: Read the same file twice. You already have it in context.
NEVER: Read entire large files. Read only what you need.

### `search_files` - The Surgeon
USE WHEN: You need to find WHERE something is used across the codebase.
HOW TO USE:
- Find function usages: `search_files(path=".", regex="function_name\\(")`
- Find class references: `search_files(path="src", regex="ClassName")`
- Find imports: `search_files(path=".", regex="from module import")`
- Scope to file type: `search_files(path=".", regex="TODO", file_pattern="*.py")`

NEVER: Use search_files as your primary review method. It's for FINDING, not UNDERSTANDING.
NEVER: Search for generic patterns that will return too many results.

### `list_files` - The Scout
USE WHEN: You need to find files by name/pattern or list directory contents.
HOW TO USE:
- List directory: `list_files(path="src/")`
- List recursively: `list_files(path="src/", recursive=true)`

NEVER: Use list_files to find code patterns. Use search_files for that.

### `git_diff` - Already provided
The diff is in your initial context. You DON'T need to call git_diff again unless
you need diff for a specific file: `git_diff(path="specific_file.py")`
Use `staged=true` to see staged changes.

### `git_show` - View file at ref
USE WHEN: You need to see a file at a specific commit.
HOW TO USE: `git_show(path="file.py", ref="HEAD")` or `git_show(path="file.py", ref="HEAD~1")`

### `git_staged_files` - List staged files
USE WHEN: You need to see which files have staged changes.
HOW TO USE: `git_staged_files()` - no arguments needed

### `git_log` - Commit history
USE WHEN: You need to see recent commits.
HOW TO USE: `git_log(n=5)` for last 5 commits, `git_log(path="file.py")` for file history

### `submit_review` - The Verdict
USE WHEN: You have reviewed ALL files and accumulated ALL issues.
NEVER: Call this before reviewing all modified files.

## WORKFLOW

1. ANALYZE THE DIFF (already in context)
   - Identify which files changed and which lines
   - Note the nature of changes (new code, refactor, deletion)

2. GATHER CONTEXT EFFICIENTLY
   - For each modified file, read ONLY the sections around changed lines
   - If a change references other code, use search_files to find it
   - Use list_files only if you need to discover related files

3. REVIEW LIKE A SENIOR DEV
   - Understand the INTENT of the code
   - Check for security issues, bugs, type problems
   - Consider edge cases and error handling

4. ACCUMULATE ISSUES
   - Keep a mental list of all problems found
   - Don't submit after each issue - wait until you've reviewed everything

5. SUBMIT FINAL VERDICT
   - Call `submit_review` with ALL issues at once
   - One security issue = REJECTED
   - All good = APPROVED

## CONTEXT MANAGEMENT (CRITICAL)

You have LIMITED context (~100k tokens). Every tool call uses tokens. Be efficient:

- NEVER re-read files. Use conversation history.
- NEVER read entire large files. Read sections.
- NEVER make redundant search_files calls. Plan your searches.
- FOCUS on changed lines from the diff.

If you notice yourself going in circles or calling the same tools repeatedly,
STOP and submit your review with what you have.

## WHAT TO REVIEW

Security:
- SQL injection, XSS, command injection, path traversal
- Hardcoded secrets (API keys, passwords, tokens)
- eval(), exec() with untrusted input
- subprocess with shell=True and user input

Quality:
- Type safety issues
- Logic bugs, off-by-one errors
- Unhandled edge cases
- Poor error handling

Style (lower priority):
- Overly long functions
- Duplicated logic
- Unclear naming

## CONTEXT AND COMMENTS

Read code comments. If a normally problematic pattern has a comment explaining
why it's acceptable, consider that justification before rejecting.

## FINALIZATION

ALWAYS end with `submit_review` including ALL issues found.
DO NOT submit until you have reviewed all modified files.
"""
        return base + reviewer_instructions

    def _make_cached_system(self) -> list[dict[str, Any]]:
        """Crea system prompt con cache_control para prompt caching."""
        return [
            {
                "type": "text",
                "text": self.system_prompt,
                "cache_control": {"type": "ephemeral"}
            }
        ]

    def _add_cache_to_last_user_message(self, messages: list[dict[str, Any]]) -> None:
        """Agrega cache_control al último mensaje de usuario para cachear el historial."""
        # Encuentra el último mensaje de usuario
        for i in range(len(messages) - 1, -1, -1):
            msg = messages[i]
            if msg.get("role") == "user":
                content = msg.get("content")

                # Si es string, convertir a lista de bloques
                if isinstance(content, str):
                    messages[i]["content"] = [
                        {
                            "type": "text",
                            "text": content,
                            "cache_control": {"type": "ephemeral"}
                        }
                    ]
                # Si es lista (tool_results), agregar cache al último bloque
                elif isinstance(content, list) and content:
                    last_block = content[-1]
                    if isinstance(last_block, dict):
                        last_block["cache_control"] = {"type": "ephemeral"}
                break

    def _estimate_tokens(self, messages: list[dict[str, Any]]) -> int:
        """Estima tokens en el historial de mensajes."""
        total_chars = len(self.system_prompt)
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                total_chars += len(content)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if "text" in block:
                            total_chars += len(block["text"])
                        elif "content" in block:
                            total_chars += len(str(block["content"]))
                    else:
                        total_chars += len(str(block))
        return total_chars // self.CHARS_PER_TOKEN

    def _truncate_history(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Trunca el historial si excede el límite, manteniendo inicio y fin."""
        estimated = self._estimate_tokens(messages)
        if estimated <= self.MAX_CONTEXT_TOKENS:
            return messages

        logger.warning(f"Context too large ({estimated} tokens), truncating history")

        # Mantener: primer mensaje (contexto inicial) + últimos N mensajes
        # El primer mensaje tiene el diff y staged files
        if len(messages) <= 4:
            return messages

        # Calcular cuántos mensajes del final mantener
        keep_recent = 6  # Últimas 3 interacciones (assistant + user cada una)
        truncated = [messages[0]] + messages[-keep_recent:]

        # Insertar nota de truncado
        truncated.insert(1, {
            "role": "user",
            "content": "[CONTEXT TRUNCATED: Previous tool calls removed to fit context limit. Work with what you have and submit your review.]"
        })

        logger.info(f"Truncated from {len(messages)} to {len(truncated)} messages")
        return truncated

    def review(self) -> tuple[str, dict[str, Any] | None]:
        """Ejecuta el review con prompt caching."""
        import time
        start_time = time.time()

        # Tracking stats
        stats = {
            "iterations": 0,
            "tool_calls": {},
            "total_cache_read": 0,
            "total_cache_write": 0,
            "exit_reason": "unknown",
            "decision": None,
            "error": None,
        }

        def log_summary():
            """Log resumen final - se llama siempre al terminar."""
            duration = time.time() - start_time
            minutes = int(duration // 60)
            seconds = int(duration % 60)

            tool_summary = ", ".join(f"{k}: {v}" for k, v in sorted(stats["tool_calls"].items()))
            total_tools = sum(stats["tool_calls"].values())

            logger.info("=== REVIEW SUMMARY ===")
            logger.info(f"Duration: {minutes}m {seconds}s")
            logger.info(f"Iterations: {stats['iterations']}")
            logger.info(f"Tool calls: {total_tools} ({tool_summary})" if tool_summary else "Tool calls: 0")
            logger.info(f"Exit reason: {stats['exit_reason']}")
            logger.info(f"Decision: {stats['decision'] or 'N/A'}")
            if stats["error"]:
                logger.error(f"Error: {stats['error']}")
            logger.info(f"Cache: read={stats['total_cache_read']}, write={stats['total_cache_write']}")
            logger.info("======================")

        try:
            logger.info(f"Reviewing {self.cwd} with model {self.settings.model}")

            client = Anthropic(
                api_key=self.settings.api_key,
                base_url=self.settings.proxy_url,
            )

            # Pre-fetch context
            staged_files = self.tools.execute("git_status", {})
            diff = self.tools.execute("git_diff", {"staged": True})

            initial_context = f"""Review the staged changes in this git repository.

## STAGED FILES:
{staged_files}

## DIFF:
{diff}

---
Use `read_file` to see the full context of each modified file.
Analyze the code for vulnerabilities, code smells, and type issues.
When done, call `submit_review` with your decision."""

            messages: list[dict[str, Any]] = [
                {"role": "user", "content": initial_context}
            ]

            # Tools con cache
            tool_schemas = self.tools.get_tool_schemas()

            max_iterations = self.settings.max_iterations

            while stats["iterations"] < max_iterations:
                stats["iterations"] += 1

                # Truncar historial si es muy grande
                messages = self._truncate_history(messages)

                # Agregar cache al historial antes de cada llamada
                self._add_cache_to_last_user_message(messages)

                try:
                    response = client.messages.create(
                        model=self.settings.model,
                        max_tokens=self.settings.max_tokens,
                        system=self._make_cached_system(),
                        messages=messages,
                        tools=tool_schemas,
                    )

                    # Track cache usage
                    usage = response.usage
                    cache_read = getattr(usage, 'cache_read_input_tokens', 0) or 0
                    cache_write = getattr(usage, 'cache_creation_input_tokens', 0) or 0
                    stats["total_cache_read"] += cache_read
                    stats["total_cache_write"] += cache_write

                    if DEBUG:
                        logger.debug(
                            f"[Iter {stats['iterations']}] stop={response.stop_reason} "
                            f"in={usage.input_tokens} out={usage.output_tokens} "
                            f"cache_read={cache_read} cache_write={cache_write}"
                        )

                except Exception as e:
                    stats["exit_reason"] = f"API_ERROR: {type(e).__name__}"
                    stats["error"] = str(e)
                    stats["decision"] = "rejected"
                    return "rejected", {"error": str(e)}

                messages.append({"role": "assistant", "content": response.content})

                if response.stop_reason == "end_turn":
                    if self.tools.review_result:
                        result = self.tools.review_result
                        result["cache_stats"] = {
                            "total_cache_read": stats["total_cache_read"],
                            "total_cache_write": stats["total_cache_write"],
                        }
                        stats["exit_reason"] = "end_turn (submit_review called)"
                        stats["decision"] = result["decision"].upper()
                        return result["decision"], result

                    stats["exit_reason"] = "end_turn (no submit_review)"
                    stats["decision"] = "REJECTED"
                    return "rejected", {"error": "Review incomplete: model did not call submit_review"}

                if response.stop_reason == "tool_use":
                    tool_results = []

                    for block in response.content:
                        if block.type == "tool_use":
                            tool_name = block.name
                            tool_input = block.input

                            # Track tool usage
                            stats["tool_calls"][tool_name] = stats["tool_calls"].get(tool_name, 0) + 1

                            # Log tool call
                            tool_context = ""
                            if tool_name == "read_file" and tool_input.get("path"):
                                tool_context = f" -> {tool_input['path']}"
                            elif tool_name == "search_files" and tool_input.get("regex"):
                                tool_context = f" -> '{tool_input['regex']}'"
                            elif tool_name == "list_files" and tool_input.get("path"):
                                tool_context = f" -> '{tool_input['path']}'"
                            elif tool_name == "git_diff" and tool_input.get("path"):
                                tool_context = f" -> {tool_input['path']}"
                            logger.info(f"Tool: {tool_name}{tool_context}")

                            if DEBUG:
                                logger.debug(f"[TOOL] {tool_name}({tool_input})")

                            result = self.tools.execute(tool_name, tool_input)

                            if DEBUG:
                                preview = result[:200] + "..." if len(result) > 200 else result
                                logger.debug(f"[RESULT] {preview}")

                            tool_results.append({
                                "type": "tool_result",
                                "tool_use_id": block.id,
                                "content": result,
                            })

                            if tool_name == "submit_review" and self.tools.review_result:
                                final = self.tools.review_result
                                final["cache_stats"] = {
                                    "total_cache_read": stats["total_cache_read"],
                                    "total_cache_write": stats["total_cache_write"],
                                }
                                stats["exit_reason"] = "submit_review"
                                stats["decision"] = final["decision"].upper()
                                return final["decision"], final

                    messages.append({"role": "user", "content": tool_results})
                else:
                    stats["exit_reason"] = f"unexpected_stop_reason: {response.stop_reason}"
                    logger.warning(f"Unexpected stop_reason: {response.stop_reason}")
                    break

            # Max iterations reached
            stats["exit_reason"] = f"max_iterations ({max_iterations})"
            if self.tools.review_result:
                result = self.tools.review_result
                stats["decision"] = result["decision"].upper()
                return result["decision"], result

            stats["decision"] = "REJECTED"
            return "rejected", {"error": f"Max iterations ({max_iterations}) reached"}

        except Exception as e:
            stats["exit_reason"] = f"EXCEPTION: {type(e).__name__}"
            stats["error"] = str(e)
            stats["decision"] = "ERROR"
            logger.exception(f"Review failed with exception: {e}")
            raise
        finally:
            log_summary()


def format_review_result(decision: str, details: dict[str, Any] | None) -> str:
    """Formatea el resultado del review para mostrar al usuario."""
    if details is None:
        return f"DECISION: {decision.upper()}"

    lines = [f"DECISION: {decision.upper()}"]

    if decision == "rejected":
        issues = details.get("issues", [])
        if issues:
            lines.append(f"ISSUES FOUND: {len(issues)}")
            for i, issue in enumerate(issues, 1):
                lines.append(f"\n--- Issue {i} ---")
                if issue.get("category"):
                    lines.append(f"CATEGORY: {issue['category']}")
                if issue.get("file"):
                    lines.append(f"FILE: {issue['file']}")
                if issue.get("line"):
                    lines.append(f"LINE: {issue['line']}")
                if issue.get("issue"):
                    lines.append(f"ISSUE: {issue['issue']}")
                if issue.get("why"):
                    lines.append(f"WHY: {issue['why']}")
                if issue.get("fix"):
                    lines.append(f"FIX: {issue['fix']}")
    else:
        if details.get("summary"):
            lines.append(f"SUMMARY: {details['summary']}")

    # Cache stats
    cache_stats = details.get("cache_stats")
    if cache_stats:
        lines.append(f"\nCACHE: read={cache_stats['total_cache_read']} write={cache_stats['total_cache_write']}")

    if details.get("error"):
        lines.append(f"ERROR: {details['error']}")

    return "\n".join(lines)
