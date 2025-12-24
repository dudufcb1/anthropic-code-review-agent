"""Tools ligeras para el code reviewer."""

import os
import subprocess
from pathlib import Path
from typing import Any


# === DEFINICION DE TOOLS ===

REVIEWER_TOOLS = [
    {
        "name": "git_diff",
        "description": "Obtiene el diff de git. Por defecto muestra cambios staged. Si no hay staged, muestra automaticamente diff vs HEAD.",
        "input_schema": {
            "type": "object",
            "properties": {
                "staged_only": {
                    "type": "boolean",
                    "description": "Si True, solo muestra cambios staged (--cached). Default: True",
                    "default": True
                },
                "file": {
                    "type": "string",
                    "description": "Archivo especifico para ver diff (opcional)"
                }
            },
            "required": []
        }
    },
    {
        "name": "git_staged_files",
        "description": "Lista los archivos con cambios. Muestra staged, o si no hay staged, muestra modificados vs HEAD.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "git_status",
        "description": "Muestra el estado actual del repositorio git.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "read_file",
        "description": "Lee el contenido de un archivo. Por defecto lee la version staged, si no existe lee del working directory.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta al archivo (absoluta o relativa al cwd)"
                },
                "staged": {
                    "type": "boolean",
                    "description": "Si True (default), intenta leer version staged primero.",
                    "default": True
                }
            },
            "required": ["path"]
        }
    },
    {
        "name": "glob",
        "description": "Lista archivos que matchean un patron glob. Usa esto para encontrar archivos por nombre/extension. Ejemplos: '*.py', '**/*.test.js', 'src/**/*.ts'",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Patron glob (ej: '**/*.py' para todos los .py recursivamente)"
                }
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "grep",
        "description": "Busca texto/regex DENTRO del contenido de archivos (usa ripgrep). NO usar para buscar archivos por nombre, usa 'glob' para eso.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Patron regex a buscar en el contenido"
                },
                "path": {
                    "type": "string",
                    "description": "Archivo o directorio donde buscar",
                    "default": "."
                },
                "glob": {
                    "type": "string",
                    "description": "Filtrar archivos por glob (ej: '*.py')"
                }
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "run_command",
        "description": "Ejecuta un comando de shell (solo lectura). Comandos permitidos: git, cat, ls, find, head, tail, grep, etc. NO permite rm, mv, cp, chmod, curl, wget, etc.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Comando a ejecutar (ej: 'git log -5', 'ls -la')"
                }
            },
            "required": ["command"]
        }
    },
    {
        "name": "submit_review",
        "description": "Envia tu decision final con TODOS los issues encontrados. Revisa todo el codigo ANTES de llamar esta tool.",
        "input_schema": {
            "type": "object",
            "properties": {
                "decision": {
                    "type": "string",
                    "enum": ["approved", "rejected"],
                    "description": "Tu decision: 'approved' o 'rejected'"
                },
                "issues": {
                    "type": "array",
                    "description": "Lista de TODOS los issues encontrados (vacio si approved)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string",
                                "enum": ["security", "types", "tests", "code_smell", "style"],
                                "description": "Categoria del issue"
                            },
                            "file": {
                                "type": "string",
                                "description": "Archivo con el issue"
                            },
                            "line": {
                                "type": "integer",
                                "description": "Numero de linea"
                            },
                            "issue": {
                                "type": "string",
                                "description": "Descripcion breve del problema"
                            },
                            "why": {
                                "type": "string",
                                "description": "Por que es problema"
                            },
                            "fix": {
                                "type": "string",
                                "description": "Como arreglarlo"
                            }
                        },
                        "required": ["category", "file", "issue"]
                    }
                },
                "summary": {
                    "type": "string",
                    "description": "Resumen del review"
                }
            },
            "required": ["decision"]
        }
    }
]


# === EJECUTORES DE TOOLS ===

def _build_allowed_args() -> dict[str, set[str]]:
    """Deriva los argumentos permitidos automaticamente del schema de REVIEWER_TOOLS."""
    allowed: dict[str, set[str]] = {}
    for tool in REVIEWER_TOOLS:
        name = tool["name"]
        schema = tool.get("input_schema", {})
        properties = schema.get("properties", {})
        allowed[name] = set(properties.keys())
    return allowed


# Mapa de argumentos permitidos por tool (derivado automaticamente del schema)
TOOL_ALLOWED_ARGS: dict[str, set[str]] = _build_allowed_args()


class ToolExecutor:
    """Ejecutor de tools con contexto de directorio."""

    def __init__(self, cwd: str | Path):
        self.cwd = Path(cwd)
        self.review_result: dict[str, Any] | None = None

    def _validate_inputs(self, name: str, inputs: dict[str, Any]) -> str | None:
        """Valida que los inputs sean argumentos permitidos. Retorna error o None si ok."""
        allowed = TOOL_ALLOWED_ARGS.get(name)
        if allowed is None:
            return None  # Tool desconocida, se manejara despues

        invalid_args = set(inputs.keys()) - allowed
        if invalid_args:
            return (
                f"Error: Argumentos no permitidos para '{name}': {sorted(invalid_args)}. "
                f"Argumentos validos: {sorted(allowed) if allowed else '(ninguno)'}."
            )
        return None

    def execute(self, name: str, inputs: dict[str, Any]) -> str:
        """Ejecuta una tool por nombre."""
        # Validar argumentos antes de ejecutar
        validation_error = self._validate_inputs(name, inputs)
        if validation_error:
            return validation_error

        if name == "git_diff":
            return self._git_diff(**inputs)
        elif name == "git_staged_files":
            return self._git_staged_files()
        elif name == "git_status":
            return self._git_status()
        elif name == "read_file":
            return self._read_file(**inputs)
        elif name == "glob":
            return self._glob(**inputs)
        elif name == "grep":
            return self._grep(**inputs)
        elif name == "run_command":
            return self._run_command(**inputs)
        elif name == "submit_review":
            return self._submit_review(**inputs)
        else:
            return f"Error: Tool desconocida: {name}"

    def _run_git(self, *args: str, timeout: int = 30) -> str:
        """Ejecuta comando git.

        Nota: Los errores se retornan como string al agente caller, no se pierden.
        El agente puede ver el error y decidir qué hacer.
        """
        try:
            result = subprocess.run(
                ["git", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=self.cwd
            )
            output = result.stdout
            if result.stderr and result.returncode != 0:
                output += f"\nSTDERR: {result.stderr}"
            return output or "(empty)"
        except subprocess.TimeoutExpired:
            return f"Error: Timeout despues de {timeout}s"
        except Exception as e:
            # Error retornado al caller, no silenciado
            return f"Error git: {e}"

    def _git_diff(self, staged_only: bool = True, file: str | None = None) -> str:
        """Obtiene diff de git con fallback automatico a HEAD."""
        args = ["diff"]
        if staged_only:
            args.append("--cached")
        if file:
            args.extend(["--", file])

        diff = self._run_git(*args)

        # Fallback: si staged vacio, diff vs HEAD
        if staged_only and (not diff.strip() or diff.strip() == "(empty)"):
            args = ["diff", "HEAD"]
            if file:
                args.extend(["--", file])
            diff = self._run_git(*args)
            if diff.strip() and diff.strip() != "(empty)":
                diff = "[FALLBACK: No hay staged, mostrando diff vs HEAD]\n\n" + diff

        if len(diff) > 30000:
            diff = diff[:30000] + "\n\n[...diff truncado]"

        return diff

    def _git_staged_files(self) -> str:
        """Lista archivos staged con fallback a modificados vs HEAD."""
        staged = self._run_git("diff", "--cached", "--name-only")

        if staged.strip() and staged != "(empty)":
            return staged

        # Fallback: archivos modificados vs HEAD
        modified = self._run_git("diff", "HEAD", "--name-only")

        if modified.strip() and modified != "(empty)":
            return f"[FALLBACK: No hay staged, mostrando modificados vs HEAD]\n{modified}"

        return "(empty)"

    def _git_status(self) -> str:
        """Estado del repo."""
        return self._run_git("status", "--short")

    def _read_file(self, path: str, staged: bool = True) -> str:
        """Lee un archivo, intentando version staged primero."""
        try:
            # Validar path traversal
            p = Path(path)
            if not p.is_absolute():
                p = self.cwd / p
            resolved = p.resolve()

            if not resolved.is_relative_to(self.cwd.resolve()):
                return f"Error: Acceso denegado. Solo se pueden leer archivos dentro del repositorio."

            content = None

            # Intentar leer version staged
            if staged:
                result = subprocess.run(
                    ["git", "show", f":{path}"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    cwd=self.cwd
                )
                if result.returncode == 0 and result.stdout:
                    content = result.stdout

            # Fallback: leer del working directory
            if content is None:
                if not resolved.exists():
                    return f"Error: Archivo no encontrado: {path}"
                if not resolved.is_file():
                    return f"Error: No es un archivo: {path}"

                content = resolved.read_text()

            # Agregar numeros de linea
            lines = content.splitlines()
            numbered = [f"{i:4d} | {line}" for i, line in enumerate(lines, start=1)]
            content = "\n".join(numbered)

            if len(content) > 50000:
                content = content[:50000] + "\n\n[...archivo truncado]"

            return content

        except Exception as e:
            return f"Error leyendo archivo: {e}"

    def _glob(self, pattern: str) -> str:
        """Lista archivos que matchean el patron glob."""
        try:
            # Rechazar patrones peligrosos
            if pattern.startswith("/"):
                return f"Error: Patron no permitido (no puede empezar con /): {pattern}"
            if ".." in pattern:
                return f"Error: Patron no permitido (no puede contener ..): {pattern}"

            matches = list(self.cwd.glob(pattern))

            if not matches:
                return f"No se encontraron archivos con patron: {pattern}"

            # Filtrar: solo archivos Y dentro del repo
            cwd_resolved = self.cwd.resolve()
            files = []
            for m in matches:
                if not m.is_file():
                    continue
                try:
                    resolved = m.resolve()
                    if resolved.is_relative_to(cwd_resolved):
                        files.append(m)
                except (ValueError, OSError):
                    # Skip archivos problematicos
                    continue

            if not files:
                return f"No se encontraron archivos validos con patron: {pattern}"

            # Limitar a 100 resultados
            result = [str(f.relative_to(self.cwd)) for f in files[:100]]

            output = "\n".join(result)
            if len(files) > 100:
                output += f"\n\n[...{len(files) - 100} archivos mas]"

            return output

        except Exception as e:
            return f"Error en glob: {e}"

    def _grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        """Busca texto en archivos usando ripgrep."""
        try:
            # Validar path traversal
            p = Path(path)
            if p.is_absolute():
                return f"Error: Rutas absolutas no permitidas en grep: {path}"
            search_path = (self.cwd / path).resolve()
            if not search_path.is_relative_to(self.cwd.resolve()):
                return f"Error: Acceso fuera del repositorio no permitido: {path}"

            # Construir comando ripgrep
            cmd = ["rg", "-n", "--no-heading", pattern, str(search_path)]

            if glob:
                cmd.extend(["-g", glob])

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self.cwd
            )

            if result.returncode == 0 and result.stdout:
                lines = result.stdout.splitlines()[:50]
                output = "\n".join(lines)
                if len(result.stdout.splitlines()) > 50:
                    output += f"\n\n[...{len(result.stdout.splitlines()) - 50} matches mas]"
                return output
            elif result.returncode == 1:
                # rg retorna 1 cuando no hay matches
                return f"No se encontraron coincidencias para: {pattern}"
            else:
                # Fallback a grep si rg no disponible
                return self._grep_fallback(pattern, path, glob)

        except FileNotFoundError:
            # ripgrep no instalado, fallback a grep
            return self._grep_fallback(pattern, path, glob)
        except Exception as e:
            return f"Error en grep: {e}"

    def _grep_fallback(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        """Fallback a grep tradicional si ripgrep no esta disponible."""
        try:
            # Path ya validado en _grep, pero validamos de nuevo por seguridad
            p = Path(path)
            if p.is_absolute():
                return f"Error: Rutas absolutas no permitidas: {path}"
            search_path = (self.cwd / path).resolve()
            if not search_path.is_relative_to(self.cwd.resolve()):
                return f"Error: Acceso fuera del repositorio no permitido: {path}"

            cmd = ["grep", "-rn", pattern, str(search_path)]
            if glob:
                cmd.insert(2, f"--include={glob}")

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self.cwd
            )

            if result.stdout:
                lines = result.stdout.splitlines()[:50]
                return "\n".join(lines)
            return f"No se encontraron coincidencias para: {pattern}"

        except Exception as e:
            return f"Error en grep fallback: {e}"

    # Comandos seguros que no leen archivos arbitrarios
    ALLOWED_COMMANDS = {
        "git", "pwd",
    }

    # Comandos que leen/acceden archivos - requieren validacion de path
    FILE_READING_COMMANDS = {
        "cat", "head", "tail", "file", "stat",  # Lectores directos
        "grep", "awk", "sort", "uniq", "diff",  # Procesadores que toman archivos
        "ls", "find", "wc", "tree",  # Exploradores de filesystem
    }

    # Caracteres que permiten ejecucion de comandos en shell
    # Con shell=False estos son extra-seguros pero bloqueamos patrones peligrosos
    SHELL_EXEC_CHARS = {
        ";",   # Encadena comandos
        ">",   # Redireccion output
        "<",   # Redireccion input
        "`",   # Command substitution
        "\n",  # Newline (multiples comandos)
    }

    # Patrones de shell peligrosos
    SHELL_EXEC_PATTERNS = [
        "$(", "${",  # Command/variable substitution
        "&&", "||",  # AND/OR (cuando aparecen literalmente)
    ]

    # Git subcommands destructivos o que modifican el repo
    GIT_DESTRUCTIVE = {
        # Push/sync remoto
        "push", "pull", "fetch", "clone",
        # Modifican historial/index
        "add", "commit", "reset", "rebase", "merge", "cherry-pick", "revert",
        # Modifican working tree
        "checkout", "switch", "restore", "clean", "stash",
        # Modifican refs
        "branch", "tag",
        # Otros peligrosos
        "init", "rm", "mv", "apply", "am",
    }

    def _get_git_subcommand(self, parts: list[str]) -> str | None:
        """Encuentra el subcomando de git (primer token que no es opcion)."""
        # Opciones de git que toman un argumento siguiente
        git_opts_with_arg = {"-c", "-C", "--git-dir", "--work-tree", "--namespace"}

        i = 1
        while i < len(parts):
            part = parts[i]
            if part.startswith("-"):
                # Opciones que toman argumento (ej: -c valor, -C path)
                if part in git_opts_with_arg and i + 1 < len(parts):
                    i += 2
                else:
                    i += 1
            else:
                # Primer no-opcion es el subcomando
                return part
        return None

    # Opciones peligrosas que no deben permitirse
    DANGEROUS_OPTIONS = {
        "-exec", "-execdir", "-ok", "-okdir",  # find: ejecutan comandos
        "--output", "--write",  # escriben archivos (sin -o/-w para evitar falsos positivos)
    }

    # Opciones que toman un argumento path (necesitan validacion del argumento)
    OPTIONS_WITH_PATH_ARG = {
        "-C", "-f", "--file", "-d", "--directory",
        "--work-tree", "--git-dir", "-I", "--include",
    }

    def _validate_path(self, path_str: str) -> str | None:
        """Valida un path individual. Retorna error o None si ok."""
        p = Path(path_str)
        if p.is_absolute():
            return f"Error: Rutas absolutas no permitidas: {path_str}"
        resolved = (self.cwd / p).resolve()
        if not resolved.is_relative_to(self.cwd.resolve()):
            return f"Error: Acceso fuera del repositorio no permitido: {path_str}"
        return None

    def _validate_file_paths(self, parts: list[str]) -> str | None:
        """Valida que los paths de archivos esten dentro del repo. Retorna error o None."""
        i = 1
        while i < len(parts):
            part = parts[i]

            # Bloquear opciones peligrosas
            opt_name = part.split("=")[0] if "=" in part else part
            if opt_name in self.DANGEROUS_OPTIONS:
                return f"Error: Opcion no permitida: {part}"

            # Opciones con = (ej: --file=../../etc/passwd)
            if part.startswith("-") and "=" in part:
                opt, val = part.split("=", 1)
                if val and not val.startswith("-"):
                    error = self._validate_path(val)
                    if error:
                        return error
                i += 1
                continue

            # Opciones que toman argumento path: validar el argumento
            if part in self.OPTIONS_WITH_PATH_ARG:
                if i + 1 < len(parts):
                    next_arg = parts[i + 1]
                    if not next_arg.startswith("-"):
                        error = self._validate_path(next_arg)
                        if error:
                            return error
                i += 2
                continue

            # Saltar otras opciones
            if part.startswith("-"):
                i += 1
                continue

            # Validar paths normales
            error = self._validate_path(part)
            if error:
                return error

            i += 1

        return None

    def _run_command(self, command: str) -> str:
        """Ejecuta un comando de shell capado (solo lectura)."""
        import shlex

        command = command.strip()

        try:
            parts = shlex.split(command)
            if not parts:
                return "Error: Comando vacio"
            base_cmd = parts[0]
        except ValueError as e:
            return f"Error parseando comando: {e}"

        if base_cmd not in self.ALLOWED_COMMANDS and base_cmd not in self.FILE_READING_COMMANDS:
            return f"Error: Comando '{base_cmd}' no permitido"

        # Bloquear caracteres y patrones de shell peligrosos
        for part in parts:
            if any(c in part for c in self.SHELL_EXEC_CHARS):
                return "Error: Caracteres de shell no permitidos"
            if any(p in part for p in self.SHELL_EXEC_PATTERNS):
                return "Error: Patron de shell no permitido (command substitution)"

        # Comandos que leen archivos requieren validacion de paths
        if base_cmd in self.FILE_READING_COMMANDS:
            path_error = self._validate_file_paths(parts)
            if path_error:
                return path_error

        # Bloquear git destructivo (buscar subcomando correctamente)
        if base_cmd == "git":
            subcommand = self._get_git_subcommand(parts)
            if subcommand in self.GIT_DESTRUCTIVE:
                return f"Error: 'git {subcommand}' no permitido (solo lectura)"

        try:
            result = subprocess.run(
                parts,  # Lista de args, no string
                shell=False,  # Sin shell
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self.cwd,
                env={**os.environ, "LC_ALL": "C"},
            )

            output = result.stdout
            if result.stderr and result.returncode != 0:
                output += f"\nSTDERR: {result.stderr}"

            if not output:
                output = "(empty output)"

            if len(output) > 50000:
                output = output[:50000] + "\n\n[...output truncado]"

            return output

        except subprocess.TimeoutExpired:
            return "Error: Timeout despues de 30s"
        except Exception as e:
            return f"Error ejecutando comando: {e}"

    def _submit_review(
        self,
        decision: str,
        issues: list[dict[str, Any]] | None = None,
        summary: str | None = None,
    ) -> str:
        """Guarda el resultado del review con todos los issues encontrados."""
        self.review_result = {
            "decision": decision,
            "issues": issues or [],
            "summary": summary,
        }

        if decision == "approved":
            return f"Review completado: APPROVED. {summary or ''}"
        else:
            count = len(issues) if issues else 0
            return f"Review completado: REJECTED. {count} issue(s) encontrados."
