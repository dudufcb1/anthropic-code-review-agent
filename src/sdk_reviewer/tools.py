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

class ToolExecutor:
    """Ejecutor de tools con contexto de directorio."""

    def __init__(self, cwd: str | Path):
        self.cwd = Path(cwd)
        self.review_result: dict[str, Any] | None = None

    def execute(self, name: str, inputs: dict[str, Any]) -> str:
        """Ejecuta una tool por nombre."""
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
            matches = list(self.cwd.glob(pattern))

            if not matches:
                return f"No se encontraron archivos con patron: {pattern}"

            # Filtrar directorios, solo archivos
            files = [m for m in matches if m.is_file()]

            if not files:
                return f"No se encontraron archivos (solo directorios) con patron: {pattern}"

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
            search_path = self.cwd / path if not Path(path).is_absolute() else Path(path)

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
            search_path = self.cwd / path if not Path(path).is_absolute() else Path(path)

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

    # Whitelist de comandos permitidos (solo lectura)
    ALLOWED_COMMANDS = {
        "git", "cat", "ls", "find", "head", "tail", "wc", "file", "stat",
        "grep", "awk", "sort", "uniq", "diff", "tree", "pwd",
    }

    # Caracteres de shell peligrosos
    SHELL_METACHARACTERS = {";", "|", "&", ">", "<", "$", "`", "(", ")", "{", "}", "\n", "\\"}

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

        if base_cmd not in self.ALLOWED_COMMANDS:
            return f"Error: Comando '{base_cmd}' no permitido"

        # Bloquear metacaracteres de shell en cualquier argumento
        for part in parts:
            if any(c in part for c in self.SHELL_METACHARACTERS):
                return "Error: Caracteres de shell no permitidos"

        # Bloquear git destructivo
        if base_cmd == "git":
            destructive = ["push", "reset", "checkout", "clean", "stash", "rebase", "merge", "pull", "fetch", "clone", "init", "rm", "mv"]
            if len(parts) > 1 and parts[1] in destructive:
                return f"Error: 'git {parts[1]}' no permitido (solo lectura)"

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
