"""Tools para el code reviewer usando cline-tools."""

from pathlib import Path
from typing import Any

from .cline_tools import ToolExecutor, TOOL_SCHEMAS, SCHEMA_BY_NAME


# Tools a excluir (reviewer es read-only)
EXCLUDED_TOOLS = {"write_file", "execute_command"}

# Schema para submit_review (especifica del reviewer)
SUBMIT_REVIEW_SCHEMA: dict[str, Any] = {
    "name": "submit_review",
    "description": (
        "Submit your final review decision with ALL issues found. "
        "Call this ONLY after reviewing all modified files. "
        "One security issue = rejected. All good = approved."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "decision": {
                "type": "string",
                "enum": ["approved", "rejected"],
                "description": "Your decision: 'approved' or 'rejected'",
            },
            "issues": {
                "type": "array",
                "description": "List of ALL issues found (empty if approved)",
                "items": {
                    "type": "object",
                    "properties": {
                        "category": {
                            "type": "string",
                            "enum": ["security", "types", "tests", "code_smell", "style"],
                            "description": "Issue category",
                        },
                        "file": {
                            "type": "string",
                            "description": "File with the issue",
                        },
                        "line": {
                            "type": "integer",
                            "description": "Line number",
                        },
                        "issue": {
                            "type": "string",
                            "description": "Brief description of the problem",
                        },
                        "why": {
                            "type": "string",
                            "description": "Why it's a problem",
                        },
                        "fix": {
                            "type": "string",
                            "description": "How to fix it",
                        },
                    },
                    "required": ["category", "file", "issue"],
                },
            },
            "summary": {
                "type": "string",
                "description": "Review summary",
            },
        },
        "required": ["decision"],
    },
}


class ReviewerTools:
    """Tool executor for code reviewer, wrapping cline-tools."""

    def __init__(self, cwd: str | Path):
        self.cwd = Path(cwd)
        self._executor = ToolExecutor(cwd=cwd, load_ignore=True)
        self.review_result: dict[str, Any] | None = None

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """Get tool schemas for Anthropic API, excluding write tools."""
        # Filter out excluded tools and add submit_review
        schemas = [
            s for s in TOOL_SCHEMAS
            if s["name"] not in EXCLUDED_TOOLS
        ]
        schemas.append(SUBMIT_REVIEW_SCHEMA)
        return schemas

    def execute(self, name: str, inputs: dict[str, Any]) -> str:
        """Execute a tool by name."""
        # Handle submit_review locally
        if name == "submit_review":
            return self._submit_review(
                decision=inputs.get("decision", "rejected"),
                issues=inputs.get("issues"),
                summary=inputs.get("summary"),
            )

        # Block excluded tools
        if name in EXCLUDED_TOOLS:
            return f"Error: Tool '{name}' not available in reviewer mode (read-only)"

        # Delegate to cline-tools executor
        try:
            return self._executor.execute(name, inputs)
        except ValueError as e:
            return f"Error: {e}"
        except Exception as e:
            return f"Error executing {name}: {e}"

    def _submit_review(
        self,
        decision: str,
        issues: list[dict[str, Any]] | None = None,
        summary: str | None = None,
    ) -> str:
        """Save review result."""
        self.review_result = {
            "decision": decision,
            "issues": issues or [],
            "summary": summary,
        }

        if decision == "approved":
            return f"Review completed: APPROVED. {summary or ''}"
        else:
            count = len(issues) if issues else 0
            return f"Review completed: REJECTED. {count} issue(s) found."
