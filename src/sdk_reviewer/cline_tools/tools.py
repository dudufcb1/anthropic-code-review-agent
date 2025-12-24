"""
Cline Tools - Core tool implementations.

Ported from Cline's TypeScript implementation with identical behavior:
- search_files: Regex search using ripgrep (src/services/ripgrep/index.ts)
- list_files: Directory listing with BFS traversal (src/services/glob/list-files.ts)
- read_file: File content extraction (src/integrations/misc/extract-text.ts)
- execute_command: Shell command execution (src/core/task/tools/handlers/ExecuteCommandToolHandler.ts)
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING

import chardet

from .ignore import IgnoreController, get_ignore_controller
from .types import (
    DEFAULT_COMMAND_TIMEOUT_SECONDS,
    DEFAULT_IGNORE_DIRECTORIES,
    DEFAULT_LIST_LIMIT,
    DEFAULT_SEARCH_EXCLUDE_FILE_PATTERNS,
    DEFAULT_SEARCH_EXCLUDE_PATTERNS,
    DEFAULT_SEARCH_MAX_RESULTS,
    GLOBBY_TIMEOUT_SECONDS,
    IMAGE_EXTENSIONS,
    LARGE_FILE_LINE_THRESHOLD,
    MAX_FILE_SIZE_BYTES,
    MAX_RIPGREP_BYTES,
    MAX_SEARCH_RESULTS,
    AccessDeniedError,
    BinaryFileError,
    ExecuteCommandResult,
    FileTooLargeError,
    GitResult,
    LargeFileError,
    ListFilesResult,
    NotAGitRepoError,
    ReadFileResult,
    RestrictedPathError,
    SearchMatch,
    SearchResult,
    ToolError,
)

if TYPE_CHECKING:
    pass


# =============================================================================
# SEARCH FILES (ripgrep)
# =============================================================================


def _should_exclude_path(file_path: str) -> bool:
    """Check if a file path should be excluded based on default patterns."""
    from fnmatch import fnmatch

    path_parts = Path(file_path).parts
    file_name = Path(file_path).name

    # Check directory patterns
    for part in path_parts:
        if part in DEFAULT_SEARCH_EXCLUDE_PATTERNS:
            return True

    # Check file patterns (globs)
    for pattern in DEFAULT_SEARCH_EXCLUDE_FILE_PATTERNS:
        if fnmatch(file_name, pattern):
            return True

    return False


def search_files(
    path: str | Path,
    regex: str,
    file_pattern: str = "*",
    cwd: str | Path | None = None,
    ignore_controller: IgnoreController | None = None,
    max_results: int = DEFAULT_SEARCH_MAX_RESULTS,
) -> SearchResult:
    """
    Search for regex pattern in files using ripgrep.

    Returns a compact summary of matches (file:lines format) instead of full content.
    Use read_file to see the actual code at specific locations.

    Args:
        path: Directory to search in
        regex: Regular expression pattern (Rust regex syntax)
        file_pattern: Glob pattern to filter files (default: "*")
        cwd: Working directory for relative paths (default: current directory)
        ignore_controller: Optional IgnoreController for access control
        max_results: Maximum files to return (default: 10, increase if needed)

    Returns:
        SearchResult with compact match summary and excluded files info

    Raises:
        ToolError: If ripgrep is not available or search fails

    Example:
        result = search_files("./src", r"validateUser", max_results=20)
        print(result.format(cwd="."))
        # Output:
        # Found 12 matches in 5 files:
        #   - src/auth/validator.ts:45,67,89 (3 matches)
        #   - src/api/users.ts:23,156 (2 matches)
        # ...
    """
    # Resolve paths
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    search_path = Path(path)
    if not search_path.is_absolute():
        search_path = cwd / search_path
    search_path = search_path.resolve()

    # Find ripgrep binary
    rg_path = shutil.which("rg")
    if not rg_path:
        raise ToolError(
            "ripgrep (rg) not found. Install it: https://github.com/BurntSushi/ripgrep#installation"
        )

    # Build ripgrep arguments - no context needed for compact format
    args = [
        rg_path,
        "--json",
        "-e", regex,
        "--glob", file_pattern,
        str(search_path),
    ]

    # Execute ripgrep
    try:
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        all_matches: list[SearchMatch] = []
        excluded_files: dict[str, list[int]] = {}  # file -> line numbers
        line_count = 0
        max_lines = MAX_SEARCH_RESULTS * 10  # Allow more raw results for filtering

        # Process output line by line (streaming style like Cline)
        assert process.stdout is not None
        for line in process.stdout:
            line_count += 1
            if line_count > max_lines:
                process.kill()
                break

            line = line.strip()
            if not line:
                continue

            try:
                parsed = json.loads(line)

                if parsed.get("type") == "match":
                    data = parsed["data"]
                    file_path = data["path"]["text"]
                    line_number = data["line_number"]

                    # Check if should be excluded
                    if _should_exclude_path(file_path):
                        if file_path not in excluded_files:
                            excluded_files[file_path] = []
                        excluded_files[file_path].append(line_number)
                        continue

                    match = SearchMatch(
                        file_path=file_path,
                        line_number=line_number,
                        column=data["submatches"][0]["start"] if data.get("submatches") else 0,
                        match_text=data["lines"]["text"],
                        before_context=[],
                        after_context=[],
                    )
                    all_matches.append(match)

            except json.JSONDecodeError:
                continue

        process.wait()

    except Exception as e:
        raise ToolError(f"Error executing ripgrep: {e}")

    # Filter by ignore patterns if controller provided
    if ignore_controller is not None:
        filtered_matches = []
        for m in all_matches:
            if ignore_controller.validate_access(m.file_path):
                filtered_matches.append(m)
            else:
                if m.file_path not in excluded_files:
                    excluded_files[m.file_path] = []
                excluded_files[m.file_path].append(m.line_number)
        all_matches = filtered_matches

    # Group by file and limit to max_results files
    files_seen: dict[str, list[SearchMatch]] = {}
    for match in all_matches:
        if match.file_path not in files_seen:
            files_seen[match.file_path] = []
        files_seen[match.file_path].append(match)

    # Take only max_results files
    truncated = len(files_seen) > max_results
    selected_files = list(files_seen.keys())[:max_results]
    final_matches = []
    for file_path in selected_files:
        final_matches.extend(files_seen[file_path])

    truncation_reason = None
    if truncated:
        truncation_reason = (
            f"Showing {max_results} of {len(files_seen)} files. "
            f"Use max_results={len(files_seen)} to see all."
        )

    return SearchResult(
        matches=final_matches,
        total_count=len(all_matches),
        truncated=truncated,
        truncation_reason=truncation_reason,
        excluded_files=excluded_files,
    )


# =============================================================================
# LIST FILES (glob)
# =============================================================================


def list_files(
    path: str | Path,
    recursive: bool = False,
    limit: int = DEFAULT_LIST_LIMIT,
    cwd: str | Path | None = None,
    ignore_controller: IgnoreController | None = None,
) -> ListFilesResult:
    """
    List files in a directory.

    Equivalent to Cline's list_files tool (src/services/glob/list-files.ts).
    Uses BFS traversal for recursive listing to get representative samples.

    Args:
        path: Directory to list
        recursive: If True, list recursively with BFS traversal
        limit: Maximum number of entries to return
        cwd: Working directory for relative paths
        ignore_controller: Optional IgnoreController for filtering

    Returns:
        ListFilesResult with file paths

    Raises:
        RestrictedPathError: If trying to list root or home directory

    Example:
        result = list_files("./src", recursive=True, limit=100)
        print(result.format(cwd="."))
    """
    # Resolve path
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    dir_path = Path(path)
    if not dir_path.is_absolute():
        dir_path = cwd / dir_path
    dir_path = dir_path.resolve()

    # Security: Don't allow listing root or home
    if _is_restricted_path(dir_path):
        raise RestrictedPathError(str(dir_path))

    if not dir_path.exists():
        return ListFilesResult(files=[], hit_limit=False)

    if not dir_path.is_dir():
        return ListFilesResult(files=[str(dir_path)], hit_limit=False)

    # Build ignore patterns for recursive mode
    ignore_patterns = _build_ignore_patterns(dir_path) if recursive else []

    if recursive:
        # BFS traversal (globbyLevelByLevel in Cline)
        files = _list_files_bfs(dir_path, limit, ignore_patterns)
    else:
        # Single level
        files = _list_files_single_level(dir_path, limit)

    # Filter by ignore controller if provided
    if ignore_controller is not None:
        files = ignore_controller.filter_paths(files)

    hit_limit = len(files) >= limit
    return ListFilesResult(files=files[:limit], hit_limit=hit_limit)


def _is_restricted_path(path: Path) -> bool:
    """Check if path is root or home directory."""
    # Root check
    if path == path.root or str(path) == "/":
        return True

    # Home directory check
    try:
        home = Path.home()
        if path == home:
            return True
    except Exception:
        pass

    return False


def _is_hidden(name: str) -> bool:
    """Check if a name represents a hidden file/directory."""
    return name.startswith(".")


def _should_ignore(name: str, ignore_patterns: list[str], is_hidden_target: bool) -> bool:
    """Check if a file/directory should be ignored."""
    # Check default ignore directories
    if name in DEFAULT_IGNORE_DIRECTORIES:
        return True

    # Check custom patterns
    for pattern in ignore_patterns:
        if fnmatch(name, pattern):
            return True

    # Ignore hidden files unless we're targeting a hidden directory
    if not is_hidden_target and _is_hidden(name):
        return True

    return False


def _build_ignore_patterns(target_path: Path) -> list[str]:
    """Build ignore patterns, respecting if target is hidden."""
    patterns = list(DEFAULT_IGNORE_DIRECTORIES)

    # Only ignore hidden if we're not targeting a hidden directory
    if not _is_hidden(target_path.name):
        patterns.append(".*")

    return patterns


def _list_files_single_level(dir_path: Path, limit: int) -> list[str]:
    """List files in a single directory level."""
    files = []
    try:
        for entry in dir_path.iterdir():
            if len(files) >= limit:
                break

            # Add trailing slash for directories (like Cline's markDirectories)
            if entry.is_dir():
                files.append(str(entry) + "/")
            else:
                files.append(str(entry))
    except PermissionError:
        pass

    return files


def _list_files_bfs(dir_path: Path, limit: int, ignore_patterns: list[str]) -> list[str]:
    """
    List files using BFS traversal.

    Equivalent to Cline's globbyLevelByLevel function.
    """
    import time

    results: set[str] = set()
    queue: list[Path] = [dir_path]
    start_time = time.time()
    is_hidden_target = _is_hidden(dir_path.name)

    while queue and len(results) < limit:
        # Timeout check (10 seconds like Cline)
        if time.time() - start_time > GLOBBY_TIMEOUT_SECONDS:
            break

        current = queue.pop(0)

        try:
            for entry in current.iterdir():
                if len(results) >= limit:
                    break

                name = entry.name

                # Skip ignored entries
                if _should_ignore(name, ignore_patterns, is_hidden_target):
                    continue

                if entry.is_dir():
                    path_str = str(entry) + "/"
                    results.add(path_str)
                    # Add to queue for BFS
                    queue.append(entry)
                else:
                    results.add(str(entry))

        except PermissionError:
            continue

    return list(results)[:limit]


# =============================================================================
# READ FILE
# =============================================================================


def read_file(
    path: str | Path,
    cwd: str | Path | None = None,
    ignore_controller: IgnoreController | None = None,
    supports_images: bool = False,
    offset: int | None = None,
    limit: int | None = None,
    staged: bool = False,
) -> ReadFileResult:
    """
    Read file content with automatic format detection and pagination support.

    Equivalent to Cline's read_file tool (src/integrations/misc/extract-text.ts).
    Supports: plain text, PDF, DOCX, XLSX, IPYNB, and images.

    Args:
        path: File to read
        cwd: Working directory for relative paths
        ignore_controller: Optional IgnoreController for access control
        supports_images: If True, return image data for image files
        offset: Starting line number (1-based). If None, starts from beginning.
        limit: Maximum number of lines to return. If None, returns all lines.
        staged: If True, read staged version from git index first, fallback to working dir.

    Returns:
        ReadFileResult with text content and metadata

    Raises:
        AccessDeniedError: If file is blocked by ignore patterns
        FileNotFoundError: If file doesn't exist
        FileTooLargeError: If file exceeds size limit
        BinaryFileError: If file is binary and can't be decoded
        LargeFileError: If file is >300 lines and no pagination specified

    Example:
        # Read entire file
        result = read_file("./README.md")
        print(result.format())  # With line numbers

        # Read with pagination
        result = read_file("./large_file.py", offset=100, limit=50)
        print(result.format())  # Lines 100-149

        # Read staged version (for code review)
        result = read_file("./modified.py", staged=True)
    """
    # Resolve path
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = cwd / file_path
    file_path = file_path.resolve()

    # Check ignore patterns
    if ignore_controller is not None:
        if not ignore_controller.validate_access(str(file_path)):
            raise AccessDeniedError(str(file_path))

    # Get relative path for git commands
    try:
        rel_path = file_path.relative_to(cwd).as_posix()
    except ValueError:
        rel_path = str(path)

    # Try staged version first if requested
    if staged:
        staged_content = _read_staged_content(rel_path, cwd)
        if staged_content is not None:
            return _process_text_content(
                staged_content,
                str(file_path),
                offset=offset,
                limit=limit,
                is_staged=True,
            )
        # Fallback to working directory if not staged

    # Check existence (only if not using staged or staged failed)
    if not file_path.exists():
        raise FileNotFoundError(str(file_path))

    # Get file extension
    ext = file_path.suffix.lower()

    # Handle images (no pagination support)
    if ext in IMAGE_EXTENSIONS:
        return _read_image_file(file_path, supports_images)

    # Handle special formats (no pagination support for these)
    if ext == ".pdf":
        return _read_pdf_file(file_path)
    if ext == ".docx":
        return _read_docx_file(file_path)
    if ext == ".xlsx":
        return _read_xlsx_file(file_path)
    if ext == ".ipynb":
        return _read_ipynb_file(file_path)

    # Default: read as text with encoding detection and pagination
    return _read_text_file(file_path, offset=offset, limit=limit)


def _read_staged_content(rel_path: str, cwd: Path) -> str | None:
    """Try to read file content from git staging area (index)."""
    try:
        result = subprocess.run(
            ["git", "show", f":{rel_path}"],
            capture_output=True,
            text=True,
            cwd=str(cwd),
            timeout=30,
        )
        if result.returncode == 0 and result.stdout:
            return result.stdout
        return None
    except Exception:
        return None


def _process_text_content(
    content: str,
    file_path: str,
    offset: int | None = None,
    limit: int | None = None,
    is_staged: bool = False,
) -> ReadFileResult:
    """Process text content with pagination (used for staged content)."""
    all_lines = content.splitlines(keepends=True)
    total_lines = len(all_lines)

    # Guardrail: if file is large and no pagination specified, raise error
    pagination_requested = offset is not None or limit is not None
    if total_lines > LARGE_FILE_LINE_THRESHOLD and not pagination_requested:
        raise LargeFileError(file_path, total_lines, LARGE_FILE_LINE_THRESHOLD)

    # Apply pagination if requested
    if pagination_requested:
        start_idx = (offset - 1) if offset and offset > 0 else 0
        end_idx = (start_idx + limit) if limit else None
        selected_lines = all_lines[start_idx:end_idx]
        text = "".join(selected_lines)
        actual_offset = start_idx + 1
    else:
        text = content
        actual_offset = 1

    result = ReadFileResult(
        text=text,
        file_path=file_path + (" [staged]" if is_staged else ""),
        encoding="utf-8",
        total_lines=total_lines,
        offset=actual_offset if pagination_requested else None,
        limit=limit,
    )
    return result


def _read_text_file(
    file_path: Path,
    offset: int | None = None,
    limit: int | None = None,
) -> ReadFileResult:
    """Read a text file with automatic encoding detection and pagination."""
    # Check file size
    size = file_path.stat().st_size
    if size > MAX_FILE_SIZE_BYTES:
        raise FileTooLargeError(str(file_path), size)

    # Read raw bytes
    raw_data = file_path.read_bytes()

    # Check if binary
    if _is_binary_data(raw_data):
        raise BinaryFileError(str(file_path))

    # Detect encoding
    detection = chardet.detect(raw_data)
    encoding = detection.get("encoding") or "utf-8"

    try:
        text = raw_data.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        # Fallback to utf-8 with error handling
        text = raw_data.decode("utf-8", errors="replace")
        encoding = "utf-8"

    # Split into lines for pagination
    all_lines = text.splitlines(keepends=True)
    total_lines = len(all_lines)

    # Guardrail: if file is large and no pagination specified, raise error
    pagination_requested = offset is not None or limit is not None
    if total_lines > LARGE_FILE_LINE_THRESHOLD and not pagination_requested:
        raise LargeFileError(str(file_path), total_lines, LARGE_FILE_LINE_THRESHOLD)

    # Apply pagination if requested
    if pagination_requested:
        start_idx = (offset - 1) if offset and offset > 0 else 0
        end_idx = (start_idx + limit) if limit else None
        selected_lines = all_lines[start_idx:end_idx]
        text = "".join(selected_lines)
        actual_offset = start_idx + 1  # 1-based for output
    else:
        actual_offset = 1

    return ReadFileResult(
        text=text,
        file_path=str(file_path),
        encoding=encoding,
        total_lines=total_lines,
        offset=actual_offset if pagination_requested else None,
        limit=limit,
    )


def _is_binary_data(data: bytes, sample_size: int = 8192) -> bool:
    """Check if data appears to be binary."""
    # Check first N bytes for null bytes or high concentration of non-text chars
    sample = data[:sample_size]

    # Null bytes are a strong indicator of binary
    if b"\x00" in sample:
        return True

    # High ratio of non-printable chars suggests binary
    try:
        text_chars = sum(
            1 for b in sample
            if b in b"\t\n\r" or 32 <= b < 127
        )
        return text_chars / len(sample) < 0.7 if sample else False
    except Exception:
        return True


def _read_pdf_file(file_path: Path) -> ReadFileResult:
    """Read text from PDF file."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(file_path))
        text_parts = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                text_parts.append(text)

        return ReadFileResult(
            text="\n\n".join(text_parts),
            file_path=str(file_path),
        )
    except ImportError:
        raise ToolError("pypdf not installed. Run: pip install pypdf")
    except Exception as e:
        raise ToolError(f"Error reading PDF: {e}")


def _read_docx_file(file_path: Path) -> ReadFileResult:
    """Read text from DOCX file."""
    try:
        from docx import Document

        doc = Document(str(file_path))
        text_parts = [para.text for para in doc.paragraphs]

        return ReadFileResult(
            text="\n".join(text_parts),
            file_path=str(file_path),
        )
    except ImportError:
        raise ToolError("python-docx not installed. Run: pip install python-docx")
    except Exception as e:
        raise ToolError(f"Error reading DOCX: {e}")


def _read_xlsx_file(file_path: Path) -> ReadFileResult:
    """Read text from XLSX file."""
    try:
        from openpyxl import load_workbook

        wb = load_workbook(str(file_path), read_only=True, data_only=True)
        text_parts = []

        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            text_parts.append(f"--- Sheet: {sheet_name} ---")

            row_count = 0
            for row in sheet.iter_rows(values_only=True):
                row_count += 1
                if row_count > 50000:  # Same limit as Cline
                    text_parts.append(f"[... truncated at row {row_count} ...]")
                    break

                # Format row as tab-separated values
                cells = [str(cell) if cell is not None else "" for cell in row]
                if any(cells):  # Only add rows with content
                    text_parts.append("\t".join(cells))

            text_parts.append("")  # Blank line between sheets

        wb.close()

        return ReadFileResult(
            text="\n".join(text_parts).strip(),
            file_path=str(file_path),
        )
    except ImportError:
        raise ToolError("openpyxl not installed. Run: pip install openpyxl")
    except Exception as e:
        raise ToolError(f"Error reading XLSX: {e}")


def _read_ipynb_file(file_path: Path) -> ReadFileResult:
    """Read text from Jupyter notebook."""
    try:
        content = file_path.read_text(encoding="utf-8")
        notebook = json.loads(content)

        text_parts = []
        for cell in notebook.get("cells", []):
            cell_type = cell.get("cell_type")
            source = cell.get("source", [])

            if cell_type in ("markdown", "code") and source:
                # Source can be string or list of strings
                if isinstance(source, list):
                    text_parts.append("".join(source))
                else:
                    text_parts.append(source)

        return ReadFileResult(
            text="\n\n".join(text_parts),
            file_path=str(file_path),
        )
    except json.JSONDecodeError as e:
        raise ToolError(f"Error parsing notebook JSON: {e}")
    except Exception as e:
        raise ToolError(f"Error reading notebook: {e}")


def _read_image_file(file_path: Path, supports_images: bool) -> ReadFileResult:
    """Read image file, optionally returning base64 data."""
    if not supports_images:
        return ReadFileResult(
            text=f"[Image file: {file_path.name}]",
            file_path=str(file_path),
            is_binary=True,
        )

    try:
        from PIL import Image

        # Read raw bytes for base64
        raw_data = file_path.read_bytes()

        # Get dimensions
        with Image.open(file_path) as img:
            dimensions = img.size  # (width, height)

        return ReadFileResult(
            text=f"[Image: {file_path.name}, {dimensions[0]}x{dimensions[1]}]",
            file_path=str(file_path),
            is_binary=True,
            image_data=raw_data,
            image_dimensions=dimensions,
        )
    except ImportError:
        return ReadFileResult(
            text=f"[Image file: {file_path.name} - Pillow not installed]",
            file_path=str(file_path),
            is_binary=True,
        )
    except Exception as e:
        raise ToolError(f"Error reading image: {e}")


# =============================================================================
# EXECUTE COMMAND
# =============================================================================


def execute_command(
    command: str,
    cwd: str | Path | None = None,
    timeout: int = DEFAULT_COMMAND_TIMEOUT_SECONDS,
    ignore_controller: IgnoreController | None = None,
    shell: bool = True,
) -> ExecuteCommandResult:
    """
    Execute a shell command.

    Equivalent to Cline's execute_command tool.

    Args:
        command: Command string to execute
        cwd: Working directory for execution
        timeout: Timeout in seconds (default: 30)
        ignore_controller: Optional IgnoreController to validate command
        shell: If True, execute through shell (default: True)

    Returns:
        ExecuteCommandResult with stdout, stderr, return code

    Raises:
        AccessDeniedError: If command tries to access ignored files

    Example:
        result = execute_command("ls -la")
        print(result.stdout)
    """
    # Resolve cwd
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    # Validate command against ignore patterns
    if ignore_controller is not None:
        denied_path = ignore_controller.validate_command(command)
        if denied_path:
            raise AccessDeniedError(denied_path)

    try:
        process = subprocess.run(
            command,
            shell=shell,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        return ExecuteCommandResult(
            stdout=process.stdout,
            stderr=process.stderr,
            return_code=process.returncode,
        )

    except subprocess.TimeoutExpired:
        return ExecuteCommandResult(
            stdout="",
            stderr="",
            return_code=-1,
            timed_out=True,
        )

    except Exception as e:
        return ExecuteCommandResult(
            stdout="",
            stderr=str(e),
            return_code=-1,
        )


async def execute_command_async(
    command: str,
    cwd: str | Path | None = None,
    timeout: int = DEFAULT_COMMAND_TIMEOUT_SECONDS,
    ignore_controller: IgnoreController | None = None,
) -> ExecuteCommandResult:
    """
    Async version of execute_command.

    Same parameters and behavior as execute_command, but non-blocking.
    """
    loop = asyncio.get_event_loop()

    # Run in thread pool to avoid blocking
    with ThreadPoolExecutor() as pool:
        return await loop.run_in_executor(
            pool,
            lambda: execute_command(
                command=command,
                cwd=cwd,
                timeout=timeout,
                ignore_controller=ignore_controller,
            ),
        )


# =============================================================================
# GIT TOOLS
# =============================================================================


def _is_git_repo(cwd: Path) -> bool:
    """Check if the directory is inside a git repository."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _run_git_command(args: list[str], cwd: Path, timeout: int = 30) -> GitResult:
    """Run a git command and return the result."""
    if not _is_git_repo(cwd):
        raise NotAGitRepoError(str(cwd))

    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return GitResult(
            output=result.stdout,
            return_code=result.returncode,
            error=result.stderr if result.returncode != 0 else None,
        )
    except subprocess.TimeoutExpired:
        return GitResult(
            output="",
            return_code=-1,
            error="Git command timed out",
        )
    except Exception as e:
        return GitResult(
            output="",
            return_code=-1,
            error=str(e),
        )


def git_status(
    cwd: str | Path | None = None,
    short: bool = False,
) -> GitResult:
    """
    Get the current git status.

    Args:
        cwd: Working directory (default: current directory)
        short: If True, show short format output

    Returns:
        GitResult with status output

    Raises:
        NotAGitRepoError: If not in a git repository
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    args = ["status"]
    if short:
        args.append("-s")

    return _run_git_command(args, cwd)


def git_diff(
    cwd: str | Path | None = None,
    path: str | None = None,
    staged: bool = False,
    ref: str | None = None,
    ref2: str | None = None,
) -> GitResult:
    """
    Show git diff.

    Args:
        cwd: Working directory (default: current directory)
        path: Optional path to limit diff
        staged: If True, show staged changes (--cached)
        ref: Optional git ref to diff against
        ref2: Optional second ref (for comparing two refs)

    Returns:
        GitResult with diff output

    Raises:
        NotAGitRepoError: If not in a git repository
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    args = ["diff"]

    if staged:
        args.append("--cached")

    if ref:
        args.append(ref)
        if ref2:
            args.append(ref2)

    if path:
        args.extend(["--", path])

    return _run_git_command(args, cwd)


def git_show(
    path: str,
    cwd: str | Path | None = None,
    ref: str = "HEAD",
) -> GitResult:
    """
    Show file contents at a specific git ref.

    Args:
        path: Path to the file
        cwd: Working directory (default: current directory)
        ref: Git ref (commit, branch, tag). Default is HEAD.

    Returns:
        GitResult with file contents

    Raises:
        NotAGitRepoError: If not in a git repository
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    # git show ref:path
    args = ["show", f"{ref}:{path}"]

    return _run_git_command(args, cwd)


def git_log(
    cwd: str | Path | None = None,
    path: str | None = None,
    n: int = 10,
    oneline: bool = False,
    author: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> GitResult:
    """
    Show git commit history.

    Args:
        cwd: Working directory (default: current directory)
        path: Optional path to show history for
        n: Number of commits to show (default: 10)
        oneline: If True, show compact one-line format
        author: Filter by author
        since: Show commits after date
        until: Show commits before date

    Returns:
        GitResult with log output

    Raises:
        NotAGitRepoError: If not in a git repository
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    args = ["log", f"-{n}"]

    if oneline:
        args.append("--oneline")

    if author:
        args.extend(["--author", author])

    if since:
        args.extend(["--since", since])

    if until:
        args.extend(["--until", until])

    if path:
        args.extend(["--", path])

    return _run_git_command(args, cwd)


def git_staged_files(
    cwd: str | Path | None = None,
) -> GitResult:
    """
    List files with staged changes. If nothing staged, fallback to modified vs HEAD.

    Args:
        cwd: Working directory (default: current directory)

    Returns:
        GitResult with file list (one per line).
        If using fallback, output is prefixed with "[FALLBACK: No staged, showing modified vs HEAD]"

    Raises:
        NotAGitRepoError: If not in a git repository
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    if not _is_git_repo(cwd):
        raise NotAGitRepoError(str(cwd))

    # Try staged files first
    result = _run_git_command(["diff", "--cached", "--name-only"], cwd)

    if result.success and result.output.strip():
        return result

    # Fallback to modified vs HEAD
    result = _run_git_command(["diff", "HEAD", "--name-only"], cwd)

    if result.success:
        output = result.output.strip()
        if output:
            return GitResult(
                output=f"[FALLBACK: No staged, showing modified vs HEAD]\n{output}",
                return_code=0,
            )
        # Nothing staged and nothing modified
        return GitResult(
            output="No staged or modified files.",
            return_code=0,
        )

    return result


# =============================================================================
# WRITE FILE
# =============================================================================


def write_file(
    path: str | Path,
    content: str,
    cwd: str | Path | None = None,
    ignore_controller: IgnoreController | None = None,
) -> str:
    """
    Write content to a file, creating directories if needed.

    Args:
        path: File path to write (relative to cwd)
        content: Content to write
        cwd: Working directory for relative paths
        ignore_controller: Optional IgnoreController for access control

    Returns:
        Success message

    Raises:
        AccessDeniedError: If file is blocked by ignore patterns
        ToolError: If write fails
    """
    if cwd is None:
        cwd = Path.cwd()
    cwd = Path(cwd).resolve()

    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = cwd / file_path
    file_path = file_path.resolve()

    # Check ignore patterns
    if ignore_controller is not None:
        if not ignore_controller.validate_access(str(file_path)):
            raise AccessDeniedError(str(file_path))

    try:
        # Create parent directories if needed
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Write content
        file_path.write_text(content, encoding="utf-8")

        return f"Successfully wrote {len(content)} bytes to {file_path}"

    except PermissionError:
        raise ToolError(f"Permission denied: {file_path}")
    except Exception as e:
        raise ToolError(f"Error writing file: {e}")
