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

    def test_grep_blocks_absolute_path(self, executor):
        """Bloquea grep con path absoluto."""
        result = executor.execute("grep", {
            "pattern": "root",
            "path": "/etc/passwd"
        })

        assert "Error" in result
        assert "absoluta" in result.lower()

    def test_grep_blocks_path_traversal(self, executor):
        """Bloquea grep con path traversal."""
        result = executor.execute("grep", {
            "pattern": "test",
            "path": "../../../etc"
        })

        assert "Error" in result
        assert "repositorio" in result.lower()


class TestGlobSecurity:
    """Tests de seguridad para glob."""

    def test_glob_blocks_absolute_pattern(self, executor):
        """Bloquea patrones que empiezan con /."""
        result = executor.execute("glob", {"pattern": "/etc/*.conf"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_glob_blocks_parent_traversal(self, executor):
        """Bloquea patrones que empiezan con ..."""
        result = executor.execute("glob", {"pattern": "../*.py"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_glob_blocks_embedded_parent_traversal(self, executor):
        """Bloquea patrones con .. embebido."""
        result = executor.execute("glob", {"pattern": "some/../../etc/*.py"})

        assert "Error" in result
        assert ".." in result

    def test_glob_blocks_hidden_traversal(self, executor):
        """Bloquea patrones como ./../"""
        result = executor.execute("glob", {"pattern": "./../*.py"})

        assert "Error" in result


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

    def test_blocked_git_push_with_options(self, executor):
        """Bloquea git push incluso con opciones antes del subcomando."""
        result = executor.execute("run_command", {"command": "git -c core.sshCommand=evil push"})

        assert "Error" in result
        assert "push" in result.lower()
        assert "no permitido" in result.lower()

    def test_blocked_git_reset_with_path(self, executor):
        """Bloquea git reset con -C path antes."""
        result = executor.execute("run_command", {"command": "git -C /tmp reset --hard"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_git_reset(self, executor):
        """Bloquea git reset."""
        result = executor.execute("run_command", {"command": "git reset --hard"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_cat_etc_passwd(self, executor):
        """Bloquea cat de archivos fuera del repo."""
        result = executor.execute("run_command", {"command": "cat /etc/passwd"})

        assert "Error" in result
        assert "absoluta" in result.lower() or "no permitid" in result.lower()

    def test_blocked_cat_path_traversal(self, executor):
        """Bloquea cat con path traversal."""
        result = executor.execute("run_command", {"command": "cat ../../../etc/passwd"})

        assert "Error" in result
        assert "repositorio" in result.lower() or "no permitid" in result.lower()

    def test_blocked_head_absolute_path(self, executor):
        """Bloquea head de archivos con path absoluto."""
        result = executor.execute("run_command", {"command": "head /etc/shadow"})

        assert "Error" in result

    def test_allowed_cat_local_file(self, executor, temp_repo):
        """Permite cat de archivo dentro del repo."""
        result = executor.execute("run_command", {"command": "cat README.md"})

        # Deberia funcionar (archivo existe en temp_repo)
        assert "Error: Rutas absolutas" not in result
        assert "Error: Acceso fuera" not in result

    def test_blocked_awk_absolute_path(self, executor):
        """Bloquea awk con path absoluto."""
        result = executor.execute("run_command", {"command": "awk '{print}' /etc/passwd"})

        assert "Error" in result

    def test_blocked_sort_absolute_path(self, executor):
        """Bloquea sort con path absoluto."""
        result = executor.execute("run_command", {"command": "sort /etc/passwd"})

        assert "Error" in result

    def test_blocked_diff_absolute_path(self, executor):
        """Bloquea diff con path absoluto."""
        result = executor.execute("run_command", {"command": "diff /etc/passwd /etc/shadow"})

        assert "Error" in result

    def test_blocked_find_absolute_path(self, executor):
        """Bloquea find con path absoluto."""
        result = executor.execute("run_command", {"command": "find /etc -name passwd"})

        assert "Error" in result

    def test_blocked_find_exec(self, executor):
        """Bloquea find con -exec (ejecuta comandos)."""
        result = executor.execute("run_command", {"command": "find . -exec rm {} +"})

        assert "Error" in result

    def test_blocked_wc_absolute_path(self, executor):
        """Bloquea wc con path absoluto."""
        result = executor.execute("run_command", {"command": "wc /etc/passwd"})

        assert "Error" in result

    def test_blocked_tree_absolute_path(self, executor):
        """Bloquea tree con path absoluto."""
        result = executor.execute("run_command", {"command": "tree /etc"})

        assert "Error" in result

    def test_blocked_ls_option_with_absolute_path(self, executor):
        """Bloquea ls -d con path absoluto."""
        result = executor.execute("run_command", {"command": "ls -d /etc"})

        assert "Error" in result

    def test_allowed_ls_option_with_local_path(self, executor, temp_repo):
        """Permite ls -d con path local."""
        result = executor.execute("run_command", {"command": "ls -la src"})

        # Deberia funcionar
        assert "Error: Rutas absolutas" not in result
        assert "Error: Acceso fuera" not in result

    def test_blocked_option_equals_absolute_path(self, executor):
        """Bloquea --file=/etc/passwd."""
        result = executor.execute("run_command", {"command": "cat --file=/etc/passwd"})

        assert "Error" in result

    def test_blocked_option_equals_traversal(self, executor):
        """Bloquea --file=../../etc/passwd."""
        result = executor.execute("run_command", {"command": "grep test --file=../../etc/passwd"})

        assert "Error" in result
        assert "repositorio" in result.lower()

    def test_blocked_option_arg_traversal(self, executor):
        """Bloquea -f ../../etc/passwd."""
        result = executor.execute("run_command", {"command": "cat -f ../../etc/passwd"})

        assert "Error" in result

    def test_allowed_awk_with_braces(self, executor, temp_repo):
        """Permite awk con {} en el programa (no es shell injection)."""
        result = executor.execute("run_command", {"command": "awk '{print $1}' README.md"})

        # {} son legitimos en awk, no deberian bloquearse
        assert "Caracteres de shell" not in result

    def test_allowed_grep_with_parens(self, executor, temp_repo):
        """Permite grep con () en regex."""
        result = executor.execute("run_command", {"command": "grep -E '(hello|world)' README.md"})

        # () son legitimos en regex
        assert "Caracteres de shell" not in result

    def test_blocked_git_add(self, executor):
        """Bloquea git add (modifica index)."""
        result = executor.execute("run_command", {"command": "git add ."})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_git_commit(self, executor):
        """Bloquea git commit (modifica historial)."""
        result = executor.execute("run_command", {"command": "git commit -m 'test'"})

        assert "Error" in result
        assert "no permitido" in result.lower()

    def test_blocked_git_branch(self, executor):
        """Bloquea git branch (crea refs)."""
        result = executor.execute("run_command", {"command": "git branch new-branch"})

        assert "Error" in result

    def test_blocked_git_tag(self, executor):
        """Bloquea git tag (crea refs)."""
        result = executor.execute("run_command", {"command": "git tag v1.0"})

        assert "Error" in result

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
        """Bloquea shell injection con || (OR)."""
        result = executor.execute("run_command", {"command": "ls || rm -rf ."})

        assert "Error" in result

    def test_blocked_command_substitution(self, executor):
        """Bloquea command substitution $()."""
        result = executor.execute("run_command", {"command": "ls $(whoami)"})

        assert "Error" in result
        assert "substitution" in result.lower() or "shell" in result.lower()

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


class TestInvalidArguments:
    """Tests para argumentos invalidos."""

    def test_invalid_argument_grep(self, executor):
        """Retorna error educativo para argumento invalido en grep."""
        result = executor.execute("grep", {
            "pattern": "test",
            "case_sensitive": False  # No existe en schema
        })

        assert "Error" in result
        assert "case_sensitive" in result
        assert "Argumentos validos" in result

    def test_invalid_argument_read_file(self, executor):
        """Retorna error educativo para argumento invalido en read_file."""
        result = executor.execute("read_file", {
            "path": "test.py",
            "start_line": 1,  # No existe en schema
            "end_line": 10
        })

        assert "Error" in result
        assert "start_line" in result or "end_line" in result
        assert "Argumentos validos" in result

    def test_valid_arguments_pass(self, executor):
        """Argumentos validos no generan error de validacion."""
        result = executor.execute("grep", {
            "pattern": "nonexistent_xyz",
            "path": "."
        })

        # No debe ser error de validacion, puede ser "no encontrado"
        assert "Argumentos no permitidos" not in result


class TestToolAllowedArgsDerived:
    """Tests para verificar que TOOL_ALLOWED_ARGS se deriva del schema."""

    def test_allowed_args_matches_schema(self):
        """TOOL_ALLOWED_ARGS debe coincidir con las properties del schema."""
        from sdk_reviewer.tools import REVIEWER_TOOLS, TOOL_ALLOWED_ARGS

        for tool in REVIEWER_TOOLS:
            name = tool["name"]
            schema = tool.get("input_schema", {})
            expected_args = set(schema.get("properties", {}).keys())

            assert name in TOOL_ALLOWED_ARGS, f"Tool {name} no esta en TOOL_ALLOWED_ARGS"
            assert TOOL_ALLOWED_ARGS[name] == expected_args, (
                f"Args para {name} no coinciden: "
                f"schema={expected_args}, allowed={TOOL_ALLOWED_ARGS[name]}"
            )

    def test_all_tools_have_allowed_args(self):
        """Todas las tools del schema deben estar en TOOL_ALLOWED_ARGS."""
        from sdk_reviewer.tools import REVIEWER_TOOLS, TOOL_ALLOWED_ARGS

        tool_names = {t["name"] for t in REVIEWER_TOOLS}
        assert tool_names == set(TOOL_ALLOWED_ARGS.keys())
