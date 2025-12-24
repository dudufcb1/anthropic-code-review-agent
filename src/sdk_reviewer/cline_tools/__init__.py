"""
Cline Tools - File exploration tools ported from Cline.

Tools:
    - read_file: Read file content (supports PDF, DOCX, XLSX, images, pagination, staged)
    - list_files: List directory contents (glob-based, BFS traversal)
    - search_files: Regex search using ripgrep
    - execute_command: Execute shell commands with guardrails
    - write_file: Write content to files
    - git_status: Get git repository status
    - git_diff: Show git diff
    - git_show: Show file at specific git ref
    - git_log: Show commit history
    - git_staged_files: List staged/modified files for code review
"""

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
from .schemas import (
    TOOL_SCHEMAS,
    SCHEMA_BY_NAME,
    GIT_DIFF_SCHEMA,
    GIT_LOG_SCHEMA,
    GIT_SHOW_SCHEMA,
    GIT_STAGED_FILES_SCHEMA,
    GIT_STATUS_SCHEMA,
)
from .ignore import IgnoreController
from .executor import ToolExecutor

__version__ = "0.3.0"
__all__ = [
    # Core tools
    "read_file",
    "list_files",
    "search_files",
    "execute_command",
    "write_file",
    # Git tools
    "git_status",
    "git_diff",
    "git_show",
    "git_log",
    "git_staged_files",
    # Schemas
    "TOOL_SCHEMAS",
    "SCHEMA_BY_NAME",
    "GIT_STATUS_SCHEMA",
    "GIT_DIFF_SCHEMA",
    "GIT_SHOW_SCHEMA",
    "GIT_LOG_SCHEMA",
    "GIT_STAGED_FILES_SCHEMA",
    # Classes
    "IgnoreController",
    "ToolExecutor",
]
