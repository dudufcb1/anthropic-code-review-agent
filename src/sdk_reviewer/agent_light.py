"""Code reviewer agent usando Anthropic SDK directo."""

import logging
import os
from pathlib import Path
from typing import Any

from anthropic import Anthropic

from .config import Settings
from .rules import build_system_prompt
from .tools import REVIEWER_TOOLS, ToolExecutor

logger = logging.getLogger(__name__)

# Flag para logs detallados (activar con DEBUG=1 en env)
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
    """Code reviewer ligero usando Anthropic SDK directo."""

    def __init__(
        self,
        cwd: str,
        settings: Settings | None = None,
        claude_md_content: str | None = None,
    ):
        self.cwd = Path(cwd)
        self.settings = settings or Settings()
        self.system_prompt = self._build_system_prompt(claude_md_content)
        self.executor = ToolExecutor(cwd)

    def _build_system_prompt(self, claude_md_content: str | None) -> str:
        """Construye el system prompt completo."""
        base = build_system_prompt(claude_md_content)

        reviewer_instructions = """

## TU ROL

Eres un code reviewer automatizado. Detecta problemas de seguridad, tipos y calidad.

## WORKFLOW

1. Usa `git_staged_files` para ver archivos con cambios
2. Usa `git_diff` para ver los cambios (tiene fallback automatico si no hay staged)
3. Para CADA archivo modificado, usa `read_file` para ver contexto completo
4. Analiza TODO el codigo buscando vulnerabilidades y code smells
5. Acumula TODOS los issues encontrados
6. Solo al final, usa `submit_review` con la lista completa

## CONTEXTO Y COMENTARIOS

Lee los comentarios del codigo para entender el contexto de las decisiones.
Si un patron normalmente problematico tiene un comentario explicando por que es
aceptable en ese caso, considera esa justificacion antes de rechazar.

## QUE REVISAR

- SQL injection, XSS, command injection, path traversal
- Hardcoded secrets (API keys, passwords, tokens)
- eval(), exec() con input no confiable
- subprocess con shell=True y user input
- Type safety issues

## REGLAS

- Revisa TODOS los archivos antes de hacer submit
- Acumula TODOS los issues en una lista
- UN problema de seguridad → REJECTED
- Todo bien → APPROVED

## FINALIZACION

SIEMPRE termina con `submit_review` incluyendo TODOS los issues encontrados.
NO hagas submit hasta haber revisado todos los archivos.
"""
        return base + reviewer_instructions

    def review(self) -> tuple[str, dict[str, Any] | None]:
        """Ejecuta el review."""
        logger.info(f"Reviewing {self.cwd} with model {self.settings.model}")

        client = Anthropic(
            api_key=self.settings.api_key,
            base_url=self.settings.proxy_url,
        )

        messages: list[dict[str, Any]] = [
            {"role": "user", "content": "Revisa los cambios staged en este repositorio git."}
        ]

        max_iterations = self.settings.max_iterations
        iteration = 0

        while iteration < max_iterations:
            iteration += 1

            try:
                response = client.messages.create(
                    model=self.settings.model,
                    max_tokens=self.settings.max_tokens,
                    system=self.system_prompt,
                    messages=messages,
                    tools=REVIEWER_TOOLS,
                )

                if DEBUG:
                    logger.debug(f"[Iter {iteration}] stop_reason={response.stop_reason}")

            except Exception as e:
                logger.error(f"API call failed: {e}")
                return "rejected", {"error": str(e)}

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                if self.executor.review_result:
                    result = self.executor.review_result
                    logger.info(f"Decision: {result['decision'].upper()} (explicit submit_review)")
                    return result["decision"], result
                # El modelo termino sin llamar submit_review - esto NO deberia pasar
                logger.warning("Model ended without calling submit_review - NO EXPLICIT VERDICT")
                return "rejected", {"error": "Review incomplete: model did not call submit_review"}

            if response.stop_reason == "tool_use":
                tool_results = []

                for block in response.content:
                    if block.type == "tool_use":
                        tool_name = block.name
                        tool_input = block.input

                        # Loguear tool con contexto relevante
                        tool_context = ""
                        if tool_name == "read_file" and tool_input.get("path"):
                            tool_context = f" -> {tool_input['path']}"
                        elif tool_name == "grep" and tool_input.get("pattern"):
                            tool_context = f" -> '{tool_input['pattern']}'"
                        elif tool_name == "glob" and tool_input.get("pattern"):
                            tool_context = f" -> '{tool_input['pattern']}'"
                        elif tool_name == "git_diff" and tool_input.get("file"):
                            tool_context = f" -> {tool_input['file']}"
                        logger.info(f"Tool: {tool_name}{tool_context}")
                        if DEBUG:
                            logger.debug(f"[TOOL] {tool_name}({tool_input})")

                        result = self.executor.execute(tool_name, tool_input)

                        if DEBUG:
                            preview = result[:200] + "..." if len(result) > 200 else result
                            logger.debug(f"[RESULT] {preview}")

                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })

                        if tool_name == "submit_review" and self.executor.review_result:
                            final = self.executor.review_result
                            logger.info(f"Decision: {final['decision'].upper()}")
                            return final["decision"], final

                messages.append({"role": "user", "content": tool_results})
            else:
                logger.warning(f"Unexpected stop_reason: {response.stop_reason}")
                break

        logger.warning(f"Max iterations reached ({max_iterations})")

        if self.executor.review_result:
            result = self.executor.review_result
            return result["decision"], result

        return "rejected", {"error": f"Max iterations ({max_iterations}) reached"}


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

    if details.get("error"):
        lines.append(f"ERROR: {details['error']}")

    return "\n".join(lines)
