"""
IgnoreController - Controls access to files using .clineignore patterns.

Ported from Cline's ClineIgnoreController (src/core/ignore/ClineIgnoreController.ts).
Uses pathspec library for gitignore-style pattern matching.
"""

import os
from pathlib import Path
from typing import Callable

import pathspec

from .types import FILE_READING_COMMANDS


class IgnoreController:
    """
    Controls LLM access to files by enforcing ignore patterns.

    Uses .clineignore files with gitignore syntax. Supports:
    - Standard gitignore patterns
    - !include directives to import patterns from other files
    - Automatic reloading when .clineignore changes (optional)

    Example .clineignore:
        # Ignore secrets
        .env
        secrets/
        **/*.key

        # Include patterns from another file
        !include .gitignore
    """

    def __init__(
        self,
        cwd: str | Path,
        on_change: Callable[[], None] | None = None,
    ):
        """
        Initialize the controller.

        Args:
            cwd: Working directory (base for relative paths)
            on_change: Optional callback when .clineignore changes
        """
        self.cwd = Path(cwd).resolve()
        self._on_change = on_change
        self._spec: pathspec.PathSpec | None = None
        self._ignore_content: str | None = None
        self._loaded = False

    @property
    def ignore_content(self) -> str | None:
        """Raw content of .clineignore file, if it exists."""
        return self._ignore_content

    @property
    def has_ignore_file(self) -> bool:
        """Whether a .clineignore file exists."""
        return self._ignore_content is not None

    def load(self) -> None:
        """
        Load patterns from .clineignore.

        Call this after construction. Safe to call multiple times
        (reloads the file).
        """
        ignore_path = self.cwd / ".clineignore"

        if not ignore_path.exists():
            self._spec = None
            self._ignore_content = None
            self._loaded = True
            return

        try:
            content = ignore_path.read_text(encoding="utf-8")
            self._ignore_content = content

            # Process includes and build final pattern list
            all_patterns = self._process_content(content)

            # Always add .clineignore itself to ignored files
            all_patterns.append(".clineignore")

            # Create pathspec matcher
            self._spec = pathspec.PathSpec.from_lines(
                pathspec.patterns.GitWildMatchPattern,
                all_patterns,
            )
            self._loaded = True

        except Exception as e:
            print(f"[IgnoreController] Error loading .clineignore: {e}")
            self._spec = None
            self._ignore_content = None
            self._loaded = True

    def _process_content(self, content: str) -> list[str]:
        """
        Process .clineignore content, handling !include directives.

        Args:
            content: Raw .clineignore content

        Returns:
            List of all patterns (including from included files)
        """
        patterns = []

        for line in content.splitlines():
            stripped = line.strip()

            # Handle !include directive
            if stripped.startswith("!include "):
                include_path = stripped[9:].strip()  # len("!include ") = 9
                included = self._read_included_file(include_path)
                if included:
                    # Recursively process (supports nested includes)
                    patterns.extend(self._process_content(included))
            else:
                # Regular pattern line (including comments and empty lines)
                patterns.append(line)

        return patterns

    def _read_included_file(self, include_path: str) -> str | None:
        """Read content from an included file."""
        resolved = self.cwd / include_path

        if not resolved.exists():
            print(f"[IgnoreController] Included file not found: {resolved}")
            return None

        try:
            return resolved.read_text(encoding="utf-8")
        except Exception as e:
            print(f"[IgnoreController] Error reading included file {resolved}: {e}")
            return None

    def validate_access(self, file_path: str | Path) -> bool:
        """
        Check if a file should be accessible.

        Args:
            file_path: Path to check (can be relative or absolute)

        Returns:
            True if file is accessible, False if ignored
        """
        if not self._loaded:
            self.load()

        # Always allow if no .clineignore exists
        if self._spec is None:
            return True

        try:
            # Normalize to relative path from cwd
            path = Path(file_path)
            if path.is_absolute():
                try:
                    rel_path = path.relative_to(self.cwd)
                except ValueError:
                    # Path is outside cwd - allow access
                    return True
            else:
                rel_path = path

            # Convert to posix style for matching
            rel_posix = rel_path.as_posix()

            # Check if ignored
            return not self._spec.match_file(rel_posix)

        except Exception:
            # On error, allow access (fail open for usability)
            return True

    def validate_command(self, command: str) -> str | None:
        """
        Check if a terminal command should be allowed.

        Validates file paths in file-reading commands against ignore patterns.

        Args:
            command: Command string to validate

        Returns:
            Path of denied file if access denied, None if allowed
        """
        if not self._loaded:
            self.load()

        # Always allow if no .clineignore exists
        if self._spec is None:
            return None

        parts = command.strip().split()
        if not parts:
            return None

        base_command = parts[0].lower()

        # Only check file-reading commands
        if base_command not in FILE_READING_COMMANDS:
            return None

        # Check each argument that could be a file path
        for arg in parts[1:]:
            # Skip flags/options
            if arg.startswith("-") or arg.startswith("/"):
                continue
            # Skip PowerShell parameter names
            if ":" in arg:
                continue

            # Validate file access
            if not self.validate_access(arg):
                return arg

        return None

    def filter_paths(self, paths: list[str | Path]) -> list[str]:
        """
        Filter a list of paths, removing ignored ones.

        Args:
            paths: List of paths to filter

        Returns:
            List of allowed paths (as strings)
        """
        return [
            str(p) for p in paths
            if self.validate_access(p)
        ]

    def reload(self) -> None:
        """Reload patterns from .clineignore."""
        self.load()
        if self._on_change:
            self._on_change()


# Singleton-ish helper for simple use cases
_default_controller: IgnoreController | None = None


def get_ignore_controller(cwd: str | Path | None = None) -> IgnoreController:
    """
    Get or create an IgnoreController for the given directory.

    For simple scripts, you can use this helper. For more control,
    instantiate IgnoreController directly.

    Args:
        cwd: Working directory (defaults to current directory)

    Returns:
        IgnoreController instance
    """
    global _default_controller

    if cwd is None:
        cwd = Path.cwd()

    cwd = Path(cwd).resolve()

    if _default_controller is None or _default_controller.cwd != cwd:
        _default_controller = IgnoreController(cwd)
        _default_controller.load()

    return _default_controller
