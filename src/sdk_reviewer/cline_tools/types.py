"""
Types and constants shared across cline-tools.
Ported from Cline's TypeScript implementation.
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


# =============================================================================
# CONSTANTS - Mirroring Cline's limits and defaults
# =============================================================================

# Ripgrep limits (from src/services/ripgrep/index.ts)
MAX_SEARCH_RESULTS = 300
MAX_RIPGREP_MB = 0.25
MAX_RIPGREP_BYTES = int(MAX_RIPGREP_MB * 1024 * 1024)

# List files limits (from src/services/glob/list-files.ts)
DEFAULT_LIST_LIMIT = 200
GLOBBY_TIMEOUT_SECONDS = 10

# Read file limits (from src/integrations/misc/extract-text.ts)
MAX_FILE_SIZE_MB = 20
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1000 * 1024  # 20MB decimal

# Pagination guardrail
LARGE_FILE_LINE_THRESHOLD = 300  # Lines above which pagination is required

# Execute command defaults
DEFAULT_COMMAND_TIMEOUT_SECONDS = 30

# Default directories to ignore when listing files recursively
DEFAULT_IGNORE_DIRECTORIES = [
    "node_modules",
    "__pycache__",
    "env",
    "venv",
    ".venv",
    "target/dependency",
    "build/dependencies",
    "dist",
    "out",
    "bundle",
    "vendor",
    "tmp",
    "temp",
    "deps",
    "Pods",
    ".git",
    ".svn",
    ".hg",
]

# Patterns to exclude from search results (built-in, before gitignore/clineignore)
DEFAULT_SEARCH_EXCLUDE_PATTERNS = frozenset([
    # Dependencies
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pycache",
    "vendor",
    "Pods",
    "deps",
    ".bundle",
    # Build outputs
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    ".output",
    "target",
    # Caches
    ".cache",
    ".parcel-cache",
    ".turbo",
    ".eslintcache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    # IDE/Editor
    ".idea",
    ".vscode",
    ".vs",
    # Version control
    ".git",
    ".svn",
    ".hg",
    # Logs and data
    "logs",
    # Backups and dumps
    "backups",
    "backup",
    "dumps",
    # Coverage
    "coverage",
    ".coverage",
    "htmlcov",
    ".nyc_output",
    # Other
    ".DS_Store",
    "Thumbs.db",
])

# File patterns (globs) to exclude from search
DEFAULT_SEARCH_EXCLUDE_FILE_PATTERNS = frozenset([
    # Logs
    "*.log",
    # Database dumps and SQL files
    "*.sql",
    "*.dump",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
    # API specs (usually generated or very large)
    "openapi.json",
    "openapi.yaml",
    "swagger.json",
    "swagger.yaml",
    "*.openapi.json",
    "*.openapi.yaml",
    # Lock files
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Pipfile.lock",
    "poetry.lock",
    "composer.lock",
    "Gemfile.lock",
    "Cargo.lock",
    # Compiled/minified
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.pyc",
    "*.pyo",
    "*.so",
    "*.dylib",
    "*.dll",
    "*.exe",
    "*.o",
    "*.a",
    "*.class",
    # Generated
    "*.generated.*",
    "*.auto.*",
    # Archives
    "*.zip",
    "*.tar",
    "*.tar.gz",
    "*.tgz",
    "*.rar",
    "*.7z",
    # Media (binary)
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.webp",
    "*.ico",
    "*.svg",
    "*.mp3",
    "*.mp4",
    "*.wav",
    "*.pdf",
    "*.woff",
    "*.woff2",
    "*.ttf",
    "*.eot",
])

# Default max results for search (agent can increase if needed)
DEFAULT_SEARCH_MAX_RESULTS = 10

# Image extensions that can be processed
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

# File reading commands that should be validated against ignore patterns
FILE_READING_COMMANDS = [
    # Unix commands
    "cat", "less", "more", "head", "tail", "grep", "awk", "sed",
    # Windows/PowerShell
    "get-content", "gc", "type", "select-string", "sls",
]


# =============================================================================
# ERROR TYPES (defined first so they can be used by result types)
# =============================================================================

class ToolError(Exception):
    """Base exception for tool errors."""
    pass


class AccessDeniedError(ToolError):
    """Raised when access is denied by ignore patterns."""
    def __init__(self, path: str):
        self.path = path
        super().__init__(f"Access denied by .clineignore: {path}")


class FileNotFoundError(ToolError):
    """Raised when a file is not found."""
    def __init__(self, path: str):
        self.path = path
        super().__init__(f"File not found: {path}")


class FileTooLargeError(ToolError):
    """Raised when a file exceeds size limits."""
    def __init__(self, path: str, size_bytes: int):
        self.path = path
        self.size_bytes = size_bytes
        super().__init__(
            f"File too large: {path} ({size_bytes / 1024 / 1024:.1f}MB > {MAX_FILE_SIZE_MB}MB)"
        )


class BinaryFileError(ToolError):
    """Raised when trying to read a binary file as text."""
    def __init__(self, path: str):
        self.path = path
        super().__init__(f"Cannot read binary file as text: {path}")


class CommandError(ToolError):
    """Raised when a command fails validation."""
    pass


class RestrictedPathError(ToolError):
    """Raised when trying to access root or home directory."""
    def __init__(self, path: str):
        self.path = path
        super().__init__(f"Cannot list restricted path: {path}")


class LargeFileError(ToolError):
    """Raised when a file is too large and requires pagination."""
    def __init__(self, path: str, line_count: int, threshold: int = 300):
        self.path = path
        self.line_count = line_count
        self.threshold = threshold
        super().__init__(
            f"File has {line_count} lines (>{threshold}). "
            f"Use offset/limit for pagination: read_file(path='{path}', offset=1, limit={threshold})"
        )


class NotAGitRepoError(ToolError):
    """Raised when trying to use git tools outside a git repository."""
    def __init__(self, path: str):
        self.path = path
        super().__init__(f"Not a git repository: {path}")


# =============================================================================
# RESULT TYPES
# =============================================================================

@dataclass
class SearchMatch:
    """A single search match from ripgrep."""
    file_path: str
    line_number: int
    column: int
    match_text: str
    before_context: list[str] = field(default_factory=list)
    after_context: list[str] = field(default_factory=list)


@dataclass
class SearchResult:
    """Result from search_files operation."""
    matches: list[SearchMatch]
    total_count: int
    truncated: bool = False
    truncation_reason: str | None = None
    excluded_files: dict[str, list[int]] = field(default_factory=dict)  # file -> lines excluded

    def format(self, cwd: str | Path) -> str:
        """Format results as compact summary (file:lines format)."""
        cwd = Path(cwd)

        if not self.matches and not self.excluded_files:
            return "Found 0 results."

        output_lines = []

        # Group by file
        grouped: dict[str, list[int]] = {}
        for match in self.matches:
            try:
                rel_path = Path(match.file_path).relative_to(cwd).as_posix()
            except ValueError:
                rel_path = match.file_path

            if rel_path not in grouped:
                grouped[rel_path] = []
            grouped[rel_path].append(match.line_number)

        total_matches = sum(len(lines) for lines in grouped.values())
        total_files = len(grouped)

        # Header
        if self.truncated:
            output_lines.append(
                f"Found {total_matches}+ matches in {total_files}+ files (truncated):"
            )
        else:
            match_word = "match" if total_matches == 1 else "matches"
            file_word = "file" if total_files == 1 else "files"
            output_lines.append(f"Found {total_matches} {match_word} in {total_files} {file_word}:")

        # Compact list
        for file_path, line_numbers in sorted(grouped.items()):
            lines_str = ",".join(str(ln) for ln in sorted(line_numbers))
            match_count = len(line_numbers)
            output_lines.append(f"  - {file_path}:{lines_str} ({match_count} matches)")

        # Show excluded files if any
        if self.excluded_files:
            excluded_count = sum(len(lines) for lines in self.excluded_files.values())
            output_lines.append("")
            output_lines.append(f"Excluded {excluded_count} matches in {len(self.excluded_files)} files (backup/generated):")
            for file_path, line_numbers in sorted(self.excluded_files.items()):
                try:
                    rel_path = Path(file_path).relative_to(cwd).as_posix()
                except ValueError:
                    rel_path = file_path
                output_lines.append(f"  - {rel_path} ({len(line_numbers)} matches) [excluded]")

        result = "\n".join(output_lines)

        if self.truncation_reason:
            result += f"\n\n[{self.truncation_reason}]"

        return result

    def format_verbose(self, cwd: str | Path) -> str:
        """Format results with full context (old behavior for debugging)."""
        cwd = Path(cwd)

        if not self.matches:
            return "Found 0 results."

        output_lines = []

        # Header
        if self.truncated:
            output_lines.append(
                f"Showing first {MAX_SEARCH_RESULTS} of {MAX_SEARCH_RESULTS}+ results. "
                "Use a more specific search if necessary.\n"
            )
        else:
            count_str = "1 result" if self.total_count == 1 else f"{self.total_count:,} results"
            output_lines.append(f"Found {count_str}.\n")

        # Group by file
        grouped: dict[str, list[SearchMatch]] = {}
        for match in self.matches[:MAX_SEARCH_RESULTS]:
            try:
                rel_path = Path(match.file_path).relative_to(cwd).as_posix()
            except ValueError:
                rel_path = match.file_path

            if rel_path not in grouped:
                grouped[rel_path] = []
            grouped[rel_path].append(match)

        # Format each file's matches with line numbers
        for file_path, file_matches in grouped.items():
            # File header with clickable reference to first match
            first_line = file_matches[0].line_number
            output_lines.append(f"{file_path}:{first_line}")
            output_lines.append("|----")

            for i, match in enumerate(file_matches):
                # Calculate line numbers for context
                ctx_before_start = match.line_number - len(match.before_context)

                # Context before with line numbers
                for j, ctx in enumerate(match.before_context):
                    line_num = ctx_before_start + j
                    output_lines.append(f"|{line_num:>4}\t{ctx.rstrip()}")

                # The match itself with line number (highlighted)
                output_lines.append(f"|{match.line_number:>4}\t{match.match_text.rstrip()}")

                # Context after with line numbers
                for j, ctx in enumerate(match.after_context):
                    line_num = match.line_number + 1 + j
                    output_lines.append(f"|{line_num:>4}\t{ctx.rstrip()}")

                # Separator between matches in same file
                if i < len(file_matches) - 1:
                    output_lines.append("|----")

            output_lines.append("|----\n")

        result = "\n".join(output_lines).strip()

        if self.truncation_reason:
            result += f"\n\n[{self.truncation_reason}]"

        return result


@dataclass
class ListFilesResult:
    """Result from list_files operation."""
    files: list[str]
    hit_limit: bool = False

    def format(self, cwd: str | Path, show_absolute: bool = False) -> str:
        """Format file list."""
        cwd = Path(cwd)
        lines = []

        for f in self.files:
            if show_absolute:
                lines.append(f)
            else:
                try:
                    lines.append(Path(f).relative_to(cwd).as_posix())
                except ValueError:
                    lines.append(f)

        result = "\n".join(sorted(lines))

        if self.hit_limit:
            result += f"\n\n(Results limited to {len(self.files)} entries)"

        return result


@dataclass
class ReadFileResult:
    """Result from read_file operation."""
    text: str
    file_path: str
    encoding: str | None = None
    is_binary: bool = False
    image_data: bytes | None = None  # For image files, base64-encodable
    image_dimensions: tuple[int, int] | None = None  # (width, height)
    total_lines: int | None = None  # Total lines in file (for pagination info)
    offset: int | None = None  # Starting line (1-based)
    limit: int | None = None  # Lines returned

    def format(self, show_line_numbers: bool = True) -> str:
        """Format file content with optional line numbers (like cat -n)."""
        if self.is_binary:
            return self.text

        lines = self.text.splitlines(keepends=True)
        if not lines:
            return self.text

        if not show_line_numbers:
            return self.text

        # Calculate starting line number
        start_line = self.offset if self.offset else 1

        # Format like cat -n: right-aligned line numbers + tab + content
        formatted_lines = []
        max_width = len(str(start_line + len(lines) - 1))
        for i, line in enumerate(lines):
            line_num = start_line + i
            formatted_lines.append(f"{line_num:>{max_width}}\t{line.rstrip()}")

        result = "\n".join(formatted_lines)

        # Add pagination info if applicable
        if self.total_lines and self.limit:
            end_line = start_line + len(lines) - 1
            result += f"\n\n[Showing lines {start_line}-{end_line} of {self.total_lines}]"

        return result


@dataclass
class ExecuteCommandResult:
    """Result from execute_command operation."""
    stdout: str
    stderr: str
    return_code: int
    timed_out: bool = False

    @property
    def success(self) -> bool:
        return self.return_code == 0 and not self.timed_out

    def format(self) -> str:
        """Format command output."""
        parts = []
        if self.stdout:
            parts.append(self.stdout)
        if self.stderr:
            parts.append(f"[stderr]\n{self.stderr}")
        if self.timed_out:
            parts.append("[Command timed out]")
        return "\n".join(parts) if parts else "(no output)"


@dataclass
class GitResult:
    """Result from git operations."""
    output: str
    return_code: int
    error: str | None = None

    @property
    def success(self) -> bool:
        return self.return_code == 0

    def format(self) -> str:
        """Format git output."""
        if not self.success and self.error:
            return f"[git error]\n{self.error}"
        return self.output if self.output else "(no output)"
