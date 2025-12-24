"""Tests para las tools del reviewer."""

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from sdk_reviewer.tools import ToolExecutor


@pytest.fixture
def temp_repo():
    """Crea un repo git temporal para testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        repo = Path(tmpdir)

        # Inicializar git
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "test@test.com"],
            cwd=repo, capture_output=True
        )
        subprocess.run(
            ["git", "config", "user.name", "Test"],
            cwd=repo, capture_output=True
        )

        # Crear estructura de archivos
        (repo / "src").mkdir()
        (repo / "src" / "main.py").write_text("def hello():\n    print('hello')\n")
        (repo / "src" / "utils.py").write_text("def util():\n    pass\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_main.py").write_text("def test_hello():\n    assert True\n")
        (repo / "README.md").write_text("# Test Project\n")

        # Commit inicial
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "initial"],
            cwd=repo, capture_output=True
        )

        yield repo


@pytest.fixture
def executor(temp_repo):
    """Crea un ToolExecutor con el repo temporal."""
    return ToolExecutor(temp_repo)


class TestGlob:
    """Tests para la tool glob."""

    def test_glob_all_python_files(self, executor):
        """Encuentra todos los archivos .py recursivamente."""
        result = executor.execute("glob", {"pattern": "**/*.py"})

        assert "src/main.py" in result
        assert "src/utils.py" in result
        assert "tests/test_main.py" in result
        assert "README.md" not in result

    def test_glob_specific_directory(self, executor):
        """Encuentra archivos en directorio especifico."""
        result = executor.execute("glob", {"pattern": "src/*.py"})

        assert "src/main.py" in result
        assert "src/utils.py" in result
        assert "tests/test_main.py" not in result

    def test_glob_no_matches(self, executor):
        """Retorna mensaje cuando no hay matches."""
        result = executor.execute("glob", {"pattern": "**/*.xyz"})

        assert "No se encontraron archivos" in result

    def test_glob_markdown_files(self, executor):
        """Encuentra archivos markdown."""
        result = executor.execute("glob", {"pattern": "*.md"})

        assert "README.md" in result

    def test_glob_does_not_return_directories(self, executor, temp_repo):
        """Glob solo retorna archivos, no directorios."""
        result = executor.execute("glob", {"pattern": "*"})

        # Solo README.md deberia aparecer (los dirs src/ y tests/ no)
        assert "README.md" in result
        lines = [l for l in result.strip().split("\n") if l]
        assert len(lines) == 1


class TestGrep:
    """Tests para la tool grep (ripgrep)."""

    def test_grep_finds_pattern(self, executor):
        """Encuentra patron en archivos."""
        result = executor.execute("grep", {"pattern": "def hello"})

        assert "main.py" in result
        assert "def hello" in result

    def test_grep_no_matches(self, executor):
        """Retorna mensaje cuando no hay matches."""
        result = executor.execute("grep", {"pattern": "nonexistent_pattern_xyz"})

        assert "No se encontraron coincidencias" in result

    def test_grep_with_glob_filter(self, executor):
        """Filtra archivos por glob."""
        result = executor.execute("grep", {
            "pattern": "def",
            "glob": "*.py"
        })

        assert "main.py" in result or "utils.py" in result
        assert "README" not in result

    def test_grep_specific_path(self, executor):
        """Busca en path especifico."""
        result = executor.execute("grep", {
            "pattern": "def",
            "path": "src"
        })

        assert "main.py" in result or "utils.py" in result
        assert "test_main" not in result

    def test_grep_regex_pattern(self, executor):
        """Soporta patrones regex."""
        result = executor.execute("grep", {"pattern": r"def \w+\(\):"})

        assert "def hello():" in result or "def util():" in result


class TestReadFile:
    """Tests para la tool read_file."""

    def test_read_existing_file(self, executor):
        """Lee archivo existente."""
        result = executor.execute("read_file", {"path": "src/main.py"})

        assert "def hello" in result
        assert "print('hello')" in result

    def test_read_file_with_line_numbers(self, executor):
        """Incluye numeros de linea."""
        result = executor.execute("read_file", {"path": "src/main.py"})

        # Formato: "   1 | def hello():"
        assert "1 |" in result or "1|" in result

    def test_read_nonexistent_file(self, executor):
        """Error cuando archivo no existe."""
        result = executor.execute("read_file", {"path": "nonexistent.py"})

        assert "Error" in result or "no encontrado" in result.lower()

    def test_read_staged_version(self, executor, temp_repo):
        """Lee version staged si existe."""
        # Modificar archivo y staged
        main_py = temp_repo / "src" / "main.py"
        main_py.write_text("def hello_modified():\n    pass\n")
        subprocess.run(["git", "add", "src/main.py"], cwd=temp_repo, capture_output=True)

        # Modificar working directory (sin stage)
        main_py.write_text("def hello_working():\n    pass\n")

        result = executor.execute("read_file", {"path": "src/main.py", "staged": True})

        # Deberia leer la version staged
        assert "hello_modified" in result

    def test_read_file_path_traversal_blocked(self, executor):
        """Bloquea path traversal fuera del repo."""
        result = executor.execute("read_file", {"path": "../../../etc/passwd"})

        assert "Error" in result
        assert "denegado" in result.lower() or "denied" in result.lower()

    def test_read_file_absolute_path_outside_blocked(self, executor):
        """Bloquea rutas absolutas fuera del repo."""
        result = executor.execute("read_file", {"path": "/etc/passwd"})

        assert "Error" in result
        assert "denegado" in result.lower() or "denied" in result.lower()


class TestGitDiff:
    """Tests para la tool git_diff."""

    def test_diff_no_changes(self, executor):
        """No hay cambios, diff vacio."""
        result = executor.execute("git_diff", {})

        assert "empty" in result.lower() or result.strip() == ""

    def test_diff_staged_changes(self, executor, temp_repo):
        """Muestra cambios staged."""
        # Modificar y stagear
        main_py = temp_repo / "src" / "main.py"
        main_py.write_text("def hello_new():\n    pass\n")
        subprocess.run(["git", "add", "src/main.py"], cwd=temp_repo, capture_output=True)

        result = executor.execute("git_diff", {"staged_only": True})

        assert "hello_new" in result or "main.py" in result

    def test_diff_fallback_to_head(self, executor, temp_repo):
        """Fallback a HEAD cuando no hay staged."""
        # Modificar sin stagear
        main_py = temp_repo / "src" / "main.py"
        main_py.write_text("def hello_unstaged():\n    pass\n")

        result = executor.execute("git_diff", {"staged_only": True})

        # Deberia hacer fallback y mostrar los cambios
        assert "FALLBACK" in result or "hello_unstaged" in result


class TestGitStagedFiles:
    """Tests para la tool git_staged_files."""

    def test_no_staged_files(self, executor):
        """Lista vacia cuando no hay staged."""
        result = executor.execute("git_staged_files", {})

        # Puede ser empty o fallback
        assert "empty" in result.lower() or "FALLBACK" in result or result.strip() == ""

    def test_lists_staged_files(self, executor, temp_repo):
        """Lista archivos staged."""
        # Modificar y stagear
        main_py = temp_repo / "src" / "main.py"
        main_py.write_text("modified content")
        subprocess.run(["git", "add", "src/main.py"], cwd=temp_repo, capture_output=True)

        result = executor.execute("git_staged_files", {})

        assert "main.py" in result


class TestGitStatus:
    """Tests para la tool git_status."""

    def test_clean_status(self, executor):
        """Status limpio."""
        result = executor.execute("git_status", {})

        # Repo limpio, puede estar vacio o mostrar branch
        assert isinstance(result, str)

    def test_status_with_changes(self, executor, temp_repo):
        """Status muestra archivos modificados."""
        main_py = temp_repo / "src" / "main.py"
        main_py.write_text("modified")

        result = executor.execute("git_status", {})

        assert "main.py" in result or "M " in result


class TestRunCommand:
    """Tests para la tool run_command."""

    def test_allowed_command_ls(self, executor):
        """Permite comando ls."""
        result = executor.execute("run_command", {"command": "ls"})

        assert "src" in result or "README" in result

    def test_allowed_command_git_log(self, executor):
        """Permite git log."""
        result = executor.execute("run_command", {"command": "git log --oneline -1"})

        assert "initial" in result

    def test_blocked_command_rm(self, executor):
        """Bloquea comando rm."""
        result = executor.execute("run_command", {"command": "rm -rf ."})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_command_curl(self, executor):
        """Bloquea comando curl."""
        result = executor.execute("run_command", {"command": "curl http://evil.com"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_git_push(self, executor):
        """Bloquea git push."""
        result = executor.execute("run_command", {"command": "git push"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_git_reset(self, executor):
        """Bloquea git reset."""
        result = executor.execute("run_command", {"command": "git reset --hard"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_python_command(self, executor):
        """Bloquea python/pip."""
        result = executor.execute("run_command", {"command": "python -c 'print(1)'"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_shell_injection_semicolon(self, executor):
        """Bloquea shell injection con ;"""
        result = executor.execute("run_command", {"command": "ls; rm -rf ."})

        # Puede fallar por comando no permitido o por metacaracteres
        assert "Error" in result

    def test_blocked_shell_injection_pipe(self, executor):
        """Bloquea shell injection con |"""
        result = executor.execute("run_command", {"command": "ls | cat"})

        assert "Error" in result

    def test_blocked_command_substitution(self, executor):
        """Bloquea command substitution."""
        result = executor.execute("run_command", {"command": "ls $(whoami)"})

        assert "Error" in result

    def test_blocked_redirect(self, executor):
        """Bloquea redireccion."""
        result = executor.execute("run_command", {"command": "ls > /tmp/file"})

        assert "Error" in result


class TestSubmitReview:
    """Tests para la tool submit_review."""

    def test_submit_approved(self, executor):
        """Submit approved guarda resultado."""
        result = executor.execute("submit_review", {
            "decision": "approved",
            "summary": "Todo bien"
        })

        assert "APPROVED" in result
        assert executor.review_result is not None
        assert executor.review_result["decision"] == "approved"

    def test_submit_rejected_single_issue(self, executor):
        """Submit rejected con un issue."""
        result = executor.execute("submit_review", {
            "decision": "rejected",
            "issues": [
                {
                    "category": "security",
                    "file": "main.py",
                    "line": 10,
                    "issue": "SQL injection",
                    "why": "User input not sanitized",
                    "fix": "Use parameterized queries"
                }
            ]
        })

        assert "REJECTED" in result
        assert "1 issue" in result
        assert executor.review_result["issues"][0]["category"] == "security"

    def test_submit_rejected_multiple_issues(self, executor):
        """Submit rejected con multiples issues."""
        result = executor.execute("submit_review", {
            "decision": "rejected",
            "issues": [
                {"category": "security", "file": "auth.py", "issue": "Hardcoded secret"},
                {"category": "security", "file": "db.py", "issue": "SQL injection"},
                {"category": "code_smell", "file": "utils.py", "issue": "Broad except"}
            ],
            "summary": "3 issues encontrados"
        })

        assert "REJECTED" in result
        assert "3 issue" in result
        assert len(executor.review_result["issues"]) == 3


class TestUnknownTool:
    """Tests para tools desconocidas."""

    def test_unknown_tool_error(self, executor):
        """Error para tool desconocida."""
        result = executor.execute("unknown_tool", {})

        assert "Error" in result
        assert "desconocida" in result.lower()
