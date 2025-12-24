"""
ToolExecutor - Unified tool execution interface.

Provides a single class that handles all tool execution with consistent
cwd handling, error formatting, and schema access.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .ignore import IgnoreController
from .schemas import TOOL_SCHEMAS, SCHEMA_BY_NAME
from .tools import (
    execute_command,
    git_diff,
    git_log,
    git_show,
    git_staged_files,
    git_status,
    list_files,
    read_file,
    search_files,
    write_file,
)
from .types import ToolError


class ToolExecutor:
    """
    Unified executor for all cline-tools.

    Provides a consistent interface for executing tools with:
    - Shared cwd configuration
    - Automatic ignore pattern handling
    - Consistent error formatting
    - Schema access for API integration

    Example:
        executor = ToolExecutor(cwd="/path/to/project")

        # Execute tools
        result = executor.execute("read_file", {"path": "README.md"})
        result = executor.execute("git_status", {"short": True})

        # Get schemas for Anthropic API
        schemas = executor.get_schemas()
    """

    def __init__(
        self,
        cwd: str | Path | None = None,
        load_ignore: bool = True,
    ):
        """
        Initialize the executor.

        Args:
            cwd: Working directory for all operations. Defaults to current directory.
            load_ignore: If True, load .clineignore patterns automatically.
        """
        if cwd is None:
            cwd = Path.cwd()
        self.cwd = Path(cwd).resolve()

        self._ignore_controller: IgnoreController | None = None
        if load_ignore:
            self._ignore_controller = IgnoreController(self.cwd)
            self._ignore_controller.load()

    @property
    def ignore_controller(self) -> IgnoreController | None:
        """Get the ignore controller, if loaded."""
        return self._ignore_controller

    def get_schemas(self) -> list[dict[str, Any]]:
        """
        Get all tool schemas for Anthropic API integration.

        Returns:
            List of tool schemas ready for use with client.messages.create(tools=...)
        """
        return TOOL_SCHEMAS.copy()

    def get_schema(self, tool_name: str) -> dict[str, Any] | None:
        """
        Get schema for a specific tool.

        Args:
            tool_name: Name of the tool

        Returns:
            Tool schema dict, or None if not found
        """
        return SCHEMA_BY_NAME.get(tool_name)

    def execute(self, tool_name: str, inputs: dict[str, Any]) -> str:
        """
        Execute a tool by name with given inputs.

        Args:
            tool_name: Name of the tool to execute
            inputs: Tool input parameters

        Returns:
            Formatted string result

        Raises:
            ToolError: If tool execution fails
            ValueError: If tool name is unknown
        """
        try:
            if tool_name == "read_file":
                return self._execute_read_file(inputs)
            elif tool_name == "list_files":
                return self._execute_list_files(inputs)
            elif tool_name == "search_files":
                return self._execute_search_files(inputs)
            elif tool_name == "execute_command":
                return self._execute_command(inputs)
            elif tool_name == "write_file":
                return self._execute_write_file(inputs)
            elif tool_name == "git_status":
                return self._execute_git_status(inputs)
            elif tool_name == "git_diff":
                return self._execute_git_diff(inputs)
            elif tool_name == "git_show":
                return self._execute_git_show(inputs)
            elif tool_name == "git_log":
                return self._execute_git_log(inputs)
            elif tool_name == "git_staged_files":
                return self._execute_git_staged_files(inputs)
            else:
                raise ValueError(f"Unknown tool: {tool_name}")
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Error executing {tool_name}: {e}")

    def _execute_read_file(self, inputs: dict[str, Any]) -> str:
        """Execute read_file tool."""
        result = read_file(
            path=inputs["path"],
            cwd=self.cwd,
            ignore_controller=self._ignore_controller,
            offset=inputs.get("offset"),
            limit=inputs.get("limit"),
            staged=inputs.get("staged", False),
        )
        return result.format()

    def _execute_list_files(self, inputs: dict[str, Any]) -> str:
        """Execute list_files tool."""
        result = list_files(
            path=inputs["path"],
            recursive=inputs.get("recursive", False),
            cwd=self.cwd,
            ignore_controller=self._ignore_controller,
        )
        return result.format(cwd=self.cwd)

    def _execute_search_files(self, inputs: dict[str, Any]) -> str:
        """Execute search_files tool."""
        result = search_files(
            path=inputs["path"],
            regex=inputs["regex"],
            file_pattern=inputs.get("file_pattern", "*"),
            cwd=self.cwd,
            ignore_controller=self._ignore_controller,
        )
        return result.format(cwd=self.cwd)

    def _execute_command(self, inputs: dict[str, Any]) -> str:
        """Execute execute_command tool."""
        result = execute_command(
            command=inputs["command"],
            cwd=self.cwd,
            timeout=inputs.get("timeout", 30),
            ignore_controller=self._ignore_controller,
        )
        return result.format()

    def _execute_write_file(self, inputs: dict[str, Any]) -> str:
        """Execute write_file tool."""
        return write_file(
            path=inputs["path"],
            content=inputs["content"],
            cwd=self.cwd,
            ignore_controller=self._ignore_controller,
        )

    def _execute_git_status(self, inputs: dict[str, Any]) -> str:
        """Execute git_status tool."""
        result = git_status(
            cwd=self.cwd,
            short=inputs.get("short", False),
        )
        return result.format()

    def _execute_git_diff(self, inputs: dict[str, Any]) -> str:
        """Execute git_diff tool."""
        result = git_diff(
            cwd=self.cwd,
            path=inputs.get("path"),
            staged=inputs.get("staged", False),
            ref=inputs.get("ref"),
            ref2=inputs.get("ref2"),
        )
        return result.format()

    def _execute_git_show(self, inputs: dict[str, Any]) -> str:
        """Execute git_show tool."""
        result = git_show(
            path=inputs["path"],
            cwd=self.cwd,
            ref=inputs.get("ref", "HEAD"),
        )
        return result.format()

    def _execute_git_log(self, inputs: dict[str, Any]) -> str:
        """Execute git_log tool."""
        result = git_log(
            cwd=self.cwd,
            path=inputs.get("path"),
            n=inputs.get("n", 10),
            oneline=inputs.get("oneline", False),
            author=inputs.get("author"),
            since=inputs.get("since"),
            until=inputs.get("until"),
        )
        return result.format()

    def _execute_git_staged_files(self, inputs: dict[str, Any]) -> str:
        """Execute git_staged_files tool."""
        result = git_staged_files(cwd=self.cwd)
        return result.format()
