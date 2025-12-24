"""
JSON Schemas for Anthropic API tool definitions.

These schemas match Cline's tool specifications exactly, ready for use with
Claude's tool_use feature. All schemas include cache_control for prompt caching.

Usage:
    from cline_tools.schemas import TOOL_SCHEMAS

    # Use with Anthropic API
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        tools=TOOL_SCHEMAS,
        messages=[...]
    )

    # Or pick specific tools
    from cline_tools.schemas import READ_FILE_SCHEMA, SEARCH_FILES_SCHEMA
"""

from typing import Any

# =============================================================================
# READ FILE
# =============================================================================

READ_FILE_SCHEMA: dict[str, Any] = {
    "name": "read_file",
    "description": (
        "Read the contents of a file at the specified path. "
        "Automatically extracts raw text from PDF and DOCX files. "
        "For large files (>300 lines), you MUST use offset/limit for pagination. "
        "Output includes line numbers for easy reference (file.py:42 format). "
        "Use staged=true to read the staged version from git index (for code review)."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "The path of the file to read (relative to the working directory)"
                ),
            },
            "offset": {
                "type": "integer",
                "description": (
                    "Starting line number (1-based). Use for pagination of large files."
                ),
            },
            "limit": {
                "type": "integer",
                "description": (
                    "Maximum number of lines to return. Use for pagination of large files."
                ),
            },
            "staged": {
                "type": "boolean",
                "description": (
                    "If true, read staged version (git index) first, fallback to working directory."
                ),
            },
        },
        "required": ["path"],
    },
}


# =============================================================================
# LIST FILES
# =============================================================================

LIST_FILES_SCHEMA: dict[str, Any] = {
    "name": "list_files",
    "description": (
        "List files and directories within a specified directory. "
        "If recursive is true, lists contents recursively using breadth-first traversal. "
        "If recursive is false or not provided, only lists top-level contents. "
        "Do not use this tool to confirm the existence of files you may have created, "
        "as the user will let you know if the files were created successfully."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "The path of the directory to list contents for "
                    "(relative to the working directory)"
                ),
            },
            "recursive": {
                "type": "boolean",
                "description": (
                    "Whether to list files recursively. "
                    "Use true for recursive listing, false for top-level only."
                ),
            },
        },
        "required": ["path"],
    },
}


# =============================================================================
# SEARCH FILES
# =============================================================================

SEARCH_FILES_SCHEMA: dict[str, Any] = {
    "name": "search_files",
    "description": (
        "Search for a regex pattern in files. Returns a COMPACT summary with file paths "
        "and line numbers only (no content). Use read_file to see actual code. "
        "Automatically excludes: node_modules, .venv, backups, *.sql, *.min.js, lock files, etc."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "The path of the directory to search in "
                    "(relative to the working directory). "
                    "This directory will be recursively searched."
                ),
            },
            "regex": {
                "type": "string",
                "description": (
                    "The regular expression pattern to search for. "
                    "Uses Rust regex syntax."
                ),
            },
            "file_pattern": {
                "type": "string",
                "description": (
                    "Optional glob pattern to filter files (e.g., '*.ts' for TypeScript files). "
                    "If not provided, searches all files (*)."
                ),
            },
            "max_results": {
                "type": "integer",
                "description": (
                    "Maximum number of files to return. Default: 10. "
                    "Increase to 20, 30, etc. if you need more results."
                ),
            },
        },
        "required": ["path", "regex"],
    },
}


# =============================================================================
# EXECUTE COMMAND
# =============================================================================

EXECUTE_COMMAND_SCHEMA: dict[str, Any] = {
    "name": "execute_command",
    "description": (
        "Request to execute a CLI command on the system. "
        "Use this when you need to perform system operations or run specific commands "
        "to accomplish any step in the user's task. "
        "You must tailor your command to the user's system and provide a clear explanation "
        "of what the command does. For command chaining, use the appropriate chaining syntax "
        "for the user's shell. Prefer to execute complex CLI commands over creating executable "
        "scripts, as they are more flexible and easier to run."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": (
                    "The CLI command to execute. "
                    "This should be valid for the current operating system. "
                    "Ensure the command is properly formatted and does not contain "
                    "any harmful instructions."
                ),
            },
            "requires_approval": {
                "type": "boolean",
                "description": (
                    "A boolean indicating whether this command requires explicit user approval "
                    "before execution in case the user has auto-approve mode enabled. "
                    "Set to 'true' for potentially impactful operations like installing/uninstalling "
                    "packages, deleting/overwriting files, system configuration changes, network operations, "
                    "or any commands that could have unintended side effects. "
                    "Set to 'false' for safe operations like reading files/directories, running development "
                    "servers, building projects, and other non-destructive operations."
                ),
            },
            "timeout": {
                "type": "integer",
                "description": (
                    "Optional timeout in seconds for how long to run the terminal command "
                    "before timing out and continuing the task. Default is 30 seconds."
                ),
            },
        },
        "required": ["command", "requires_approval"],
    },
}


# =============================================================================
# WRITE FILE
# =============================================================================

WRITE_FILE_SCHEMA: dict[str, Any] = {
    "name": "write_file",
    "description": (
        "Write content to a file at the specified path. "
        "If the file exists, it will be overwritten. "
        "If the file doesn't exist, it will be created along with any necessary directories."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "The path of the file to write (relative to the working directory)"
                ),
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file",
            },
        },
        "required": ["path", "content"],
    },
}


# =============================================================================
# GIT TOOLS
# =============================================================================

GIT_STATUS_SCHEMA: dict[str, Any] = {
    "name": "git_status",
    "description": (
        "Get the current git status of the repository. "
        "Shows staged, unstaged, and untracked files."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "short": {
                "type": "boolean",
                "description": (
                    "If true, show short format output. Default is false (long format)."
                ),
            },
        },
        "required": [],
    },
}

GIT_DIFF_SCHEMA: dict[str, Any] = {
    "name": "git_diff",
    "description": (
        "Show changes between commits, working tree, and staging area. "
        "By default shows unstaged changes. Use staged=true for staged changes."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "Optional path to limit diff to specific file or directory."
                ),
            },
            "staged": {
                "type": "boolean",
                "description": (
                    "If true, show staged changes (--cached). Default is false (unstaged)."
                ),
            },
            "ref": {
                "type": "string",
                "description": (
                    "Optional git ref (commit, branch, tag) to diff against. "
                    "E.g., 'HEAD~1', 'main', 'v1.0.0'."
                ),
            },
            "ref2": {
                "type": "string",
                "description": (
                    "Optional second git ref for comparing two refs. "
                    "When provided with ref, shows diff between ref and ref2."
                ),
            },
        },
        "required": [],
    },
}

GIT_SHOW_SCHEMA: dict[str, Any] = {
    "name": "git_show",
    "description": (
        "Show the contents of a file at a specific git ref (commit, branch, tag). "
        "Useful for viewing historical versions of files."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The path of the file to show.",
            },
            "ref": {
                "type": "string",
                "description": (
                    "Git ref to show the file at. E.g., 'HEAD', 'HEAD~1', 'main', 'abc123'. "
                    "Default is 'HEAD'."
                ),
            },
        },
        "required": ["path"],
    },
}

GIT_LOG_SCHEMA: dict[str, Any] = {
    "name": "git_log",
    "description": (
        "Show commit history. Supports filtering by path, author, date, and number of commits."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Optional path to show history for specific file/directory.",
            },
            "n": {
                "type": "integer",
                "description": "Number of commits to show. Default is 10.",
            },
            "oneline": {
                "type": "boolean",
                "description": "If true, show compact one-line format. Default is false.",
            },
            "author": {
                "type": "string",
                "description": "Filter commits by author name or email.",
            },
            "since": {
                "type": "string",
                "description": "Show commits after date. E.g., '2024-01-01', '1 week ago'.",
            },
            "until": {
                "type": "string",
                "description": "Show commits before date. E.g., '2024-12-31', 'yesterday'.",
            },
        },
        "required": [],
    },
}

GIT_STAGED_FILES_SCHEMA: dict[str, Any] = {
    "name": "git_staged_files",
    "description": (
        "List files with staged changes. If nothing staged, shows modified files vs HEAD. "
        "Useful for code review to know which files need to be reviewed."
    ),
    "cache_control": {"type": "ephemeral"},
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}


# =============================================================================
# ALL SCHEMAS (for convenience)
# =============================================================================

TOOL_SCHEMAS: list[dict[str, Any]] = [
    READ_FILE_SCHEMA,
    LIST_FILES_SCHEMA,
    SEARCH_FILES_SCHEMA,
    EXECUTE_COMMAND_SCHEMA,
    WRITE_FILE_SCHEMA,
    GIT_STATUS_SCHEMA,
    GIT_DIFF_SCHEMA,
    GIT_SHOW_SCHEMA,
    GIT_LOG_SCHEMA,
    GIT_STAGED_FILES_SCHEMA,
]

# Mapping from tool name to schema (useful for dynamic lookup)
SCHEMA_BY_NAME: dict[str, dict[str, Any]] = {
    schema["name"]: schema for schema in TOOL_SCHEMAS
}


# =============================================================================
# HELPER: Generate tool result format
# =============================================================================

def format_tool_result(
    tool_name: str,
    result: str | None = None,
    error: str | None = None,
    is_error: bool = False,
) -> dict[str, Any]:
    """
    Format a tool result for the Anthropic API.

    Args:
        tool_name: Name of the tool that was executed
        result: The result content (if successful)
        error: Error message (if failed)
        is_error: Whether this is an error result

    Returns:
        Dict formatted for Anthropic's tool_result content block
    """
    if is_error or error:
        return {
            "type": "tool_result",
            "tool_use_id": "",  # Caller should set this
            "is_error": True,
            "content": error or "Unknown error",
        }

    return {
        "type": "tool_result",
        "tool_use_id": "",  # Caller should set this
        "content": result or "",
    }
