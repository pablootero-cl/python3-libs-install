"""
Original project by Pablo Otero (2024); universal update by Fran (2026).
Refactored for universal drop-in use across Python projects.
"""

from __future__ import annotations

import argparse
import ast
import configparser
from importlib import metadata
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

__author__ = "Pablo Otero"
__credits__ = "Pablo Otero (original project, 2024); universal update, 2026"
__version__ = "3.2.0"

# Solo alias donde el nombre al importar difiere del nombre de distribución en PyPI.
PAQUETE_PARA_MODULO: dict[str, str] = {
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "Cryptodome": "pycryptodomex",
    "Crypto": "pycryptodome",
    "nacl": "PyNaCl",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "serial": "pyserial",
    "dotenv": "python-dotenv",
}

IGNORAR_CARPETAS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "build",
    "dist",
    ".tox",
    ".nox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}

MARCADORES_RAIZ: tuple[str, ...] = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    ".git",
)


def _resolver_raiz(root: str | Path | None = None) -> Path:
    """
    Resuelve la raíz del proyecto de forma universal:
    - Si se pasa `root`, usa esa ruta.
    - Si no se pasa, busca hacia arriba desde el directorio actual o la ubicación
      del módulo un marcador de proyecto; si no encuentra, usa el directorio actual.
    """
    if root is not None:
        return Path(root).resolve()

    candidatos_inicio = [Path.cwd().resolve(), Path(__file__).resolve().parent]
    for inicio in candidatos_inicio:
        for actual in (inicio, *inicio.parents):
            if any((actual / marcador).exists() for marcador in MARCADORES_RAIZ):
                return actual
    return Path.cwd().resolve()


def _stdlib_modules() -> set[str]:
    return set(getattr(sys, "stdlib_module_names", ()))


def _python_files(root: str | Path | None = None) -> list[Path]:
    base = _resolver_raiz(root)
    if base.is_file():
        return [base] if base.suffix == ".py" else []
    if not base.is_dir():
        return []
    return sorted(
        file
        for file in base.rglob("*.py")
        if not any(part in IGNORAR_CARPETAS for part in file.parts)
    )


def _local_modules(root: str | Path | None = None) -> set[str]:
    """
    Detecta módulos y paquetes locales en todo el árbol del proyecto
    (excluyendo carpetas ignoradas) para no confundirlos con paquetes de PyPI.
    """
    base = _resolver_raiz(root)
    if not base.is_dir():
        return set()

    modules: set[str] = set()
    for file in _python_files(base):
        if file.stem != "__init__":
            modules.add(file.stem)
        # Cualquier carpeta intermedia dentro del proyecto puede actuar como paquete
        for parent in file.parents:
            if parent == base:
                break
            if parent.name not in IGNORAR_CARPETAS:
                modules.add(parent.name)
    return modules


def _source_imports(root: str | Path | None = None) -> set[str]:
    imports: set[str] = set()
    for file in _python_files(root):
        try:
            tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top:
                        imports.add(top)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                top = node.module.split(".", 1)[0]
                if top:
                    imports.add(top)
            elif isinstance(node, ast.Call) and node.args:
                dynamic = (
                    isinstance(node.func, ast.Name)
                    and node.func.id in ("__import__", "import_module")
                ) or (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "import_module"
                )
                if dynamic and isinstance(node.args[0], ast.Constant):
                    value = node.args[0].value
                    if isinstance(value, str) and value.strip():
                        imports.add(value.strip().split(".", 1)[0])
    return imports


def _manifest_requirements(
    root: str | Path | None = None, include_optional: bool = False
) -> list[str]:
    base = _resolver_raiz(root)
    requirements: set[str] = set()

    pyproject = base / "pyproject.toml"
    if pyproject.is_file():
        try:
            import tomllib

            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            project = data.get("project", {})
            if isinstance(project, dict):
                deps = project.get("dependencies", [])
                if isinstance(deps, list):
                    requirements.update(x.strip() for x in deps if isinstance(x, str) and x.strip())
                if include_optional:
                    opt = project.get("optional-dependencies", {})
                    if isinstance(opt, dict):
                        for values in opt.values():
                            if isinstance(values, list):
                                requirements.update(
                                    x.strip() for x in values if isinstance(x, str) and x.strip()
                                )
        except (OSError, UnicodeDecodeError, ValueError, ImportError):
            pass

    setup_cfg = base / "setup.cfg"
    if setup_cfg.is_file():
        parser = configparser.ConfigParser()
        try:
            parser.read(setup_cfg, encoding="utf-8")
            if parser.has_option("options", "install_requires"):
                requirements.update(
                    line.strip()
                    for line in parser.get("options", "install_requires").splitlines()
                    if line.strip() and not line.strip().startswith("#")
                )
            if include_optional and parser.has_option("options", "extras_require"):
                for line in parser.get("options", "extras_require").splitlines():
                    cleaned = line.strip()
                    if not cleaned or cleaned.startswith(("[", "#")):
                        continue
                    if "=" in cleaned:
                        _, rhs = cleaned.split("=", 1)
                        requirements.update(
                            item.strip() for item in rhs.splitlines() if item.strip()
                        )
                    else:
                        requirements.add(cleaned)
        except (OSError, configparser.Error):
            pass

    requirement_files = [base / "requirements.txt"]
    if include_optional:
        requirement_files.extend(sorted(base.glob("requirements-*.txt")))

    for file in requirement_files:
        if not file.is_file():
            continue
        try:
            for line in file.read_text(encoding="utf-8").splitlines():
                req = line.split("#", 1)[0].strip()
                if req and not req.startswith(("-", ".")):
                    requirements.add(req)
        except (OSError, UnicodeDecodeError):
            continue

    return sorted(requirements)


def _requirement_name(requirement: str) -> str | None:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return match.group(1) if match else None


def _distribution_installed(name: str) -> bool:
    wanted = re.sub(r"[-_.]+", "-", name).lower()
    for dist in metadata.distributions():
        dist_name = dist.metadata.get("Name") or ""
        if re.sub(r"[-_.]+", "-", dist_name).lower() == wanted:
            return True
    return False


def _missing_imports(root: str | Path | None = None) -> list[str]:
    standard = _stdlib_modules()
    local = _local_modules(root)
    missing: set[str] = set()

    for module in _source_imports(root) - standard - local:
        if not module or module.startswith("_"):
            continue
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError, ModuleNotFoundError):
            found = False
        if not found:
            missing.add(module)

    return sorted(missing)


def identify_dependencies(root: str | Path | None = None) -> list[str]:
    """Devuelve nombres de módulos de terceros faltantes detectados en el código."""
    return _missing_imports(root)


def packages_to_pip(dependencies: list[str] | tuple[str, ...] | set[str]) -> list[str]:
    """Traduce alias conocidos de importación a nombres de paquete en pip."""
    packages: list[str] = []
    for dependency in dependencies:
        if any(char in dependency for char in "<>=!~; "):
            package = dependency
        else:
            package = PAQUETE_PARA_MODULO.get(dependency, dependency)
        if package not in packages:
            packages.append(package)
    return packages


def scan_project(
    root: str | Path | None = None, include_optional: bool = False
) -> dict[str, object]:
    """Analiza importaciones del código, dependencias declaradas y faltantes."""
    base = _resolver_raiz(root)
    imports = _source_imports(base)
    standard = _stdlib_modules()
    local = _local_modules(base)
    declared = _manifest_requirements(base, include_optional=include_optional)

    missing_declared: list[str] = []
    for requirement in declared:
        req_name = _requirement_name(requirement)
        if req_name and not _distribution_installed(req_name):
            missing_declared.append(requirement)

    missing_modules = _missing_imports(base)
    packages = packages_to_pip(missing_modules)
    for requirement in missing_declared:
        if requirement not in packages:
            packages.append(requirement)

    return {
        "root": str(base),
        "python": sys.executable,
        "files": len(_python_files(base)),
        "imports": sorted(imports - standard - local),
        "stdlib": sorted(imports & standard),
        "local_modules": sorted(imports & local),
        "missing_modules": missing_modules,
        "declared_dependencies": declared,
        "missing_declared_dependencies": missing_declared,
        "missing_packages": packages,
    }


def actualizar_pip(timeout: int = 300) -> bool:
    """Actualiza pip para el intérprete actual sin usar shell ni privilegios elevados."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "pip"],
            capture_output=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            err = result.stderr.decode("utf-8", "replace").strip()
            print(err or "No se pudo actualizar pip.")
            return False
        return True
    except (OSError, subprocess.TimeoutExpired) as error:
        print("No se pudo actualizar pip:", error)
        return False


def install_dependencies(
    dependencies: list[str] | tuple[str, ...] | set[str],
    timeout: int = 300,
    dry_run: bool = False,
) -> dict[str, object]:
    """Instala los paquetes indicados usando el pip del intérprete actual."""
    packages = packages_to_pip(dependencies)
    if dry_run:
        return {"ok": True, "dry_run": True, "packages": packages, "failed": []}

    failed: list[str] = []
    for package in packages:
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    package,
                ],
                capture_output=True,
                timeout=timeout,
            )
            if result.returncode == 0:
                print(f"{package} instalado correctamente.")
            else:
                failed.append(package)
                error = result.stderr.decode("utf-8", "replace").strip()
                print(f"No se pudo instalar {package}: {error or 'pip falló'}")
        except (OSError, subprocess.TimeoutExpired) as error:
            failed.append(package)
            print(f"No se pudo instalar {package}: {error}")

    return {"ok": not failed, "packages": packages, "failed": failed}


def main_lib(
    root: str | Path | None = None,
    actualizar: bool = False,
    ask: bool = False,
    dry_run: bool = False,
    json_output: bool = False,
    include_optional: bool = False,
) -> bool:
    """Revisa el proyecto e instala dependencias faltantes si corresponde."""
    if actualizar:
        if ask and input("¿Actualizar pip primero? [s/N]: ").strip().lower() not in (
            "s",
            "si",
            "sí",
            "y",
            "yes",
        ):
            actualizar = False
        if actualizar:
            actualizar_pip()

    report = scan_project(root, include_optional=include_optional)
    packages = list(report["missing_packages"])  # type: ignore[arg-type]

    if not packages:
        if json_output:
            report.update({"ok": True, "dry_run": dry_run, "packages": [], "failed": []})
            print(json.dumps(report, ensure_ascii=False))
        else:
            print("No se detectaron dependencias faltantes.")
        return True

    if ask and input(f"¿Instalar {', '.join(packages)}? [s/N]: ").strip().lower() not in (
        "s",
        "si",
        "sí",
        "y",
        "yes",
    ):
        report["cancelled"] = True
        if json_output:
            print(json.dumps(report, ensure_ascii=False))
        return False

    result = install_dependencies(packages, dry_run=dry_run)
    report.update(result)
    if json_output:
        print(json.dumps(report, ensure_ascii=False))
    return bool(result["ok"])


def _cli() -> int:
    parser = argparse.ArgumentParser(
        description="Detecta e instala dependencias de un proyecto Python."
    )
    parser.add_argument("root", nargs="?", default=None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--update-pip", action="store_true")
    parser.add_argument("--ask", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--include-optional", action="store_true")
    args = parser.parse_args()

    if args.check or args.json:
        report = scan_project(args.root, include_optional=args.include_optional)
        missing = list(report["missing_packages"])  # type: ignore[arg-type]
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        elif missing:
            print("Faltantes:", ", ".join(missing))
        else:
            print("No hay dependencias faltantes.")
        return 1 if args.check and missing else 0

    ok = main_lib(
        root=args.root,
        actualizar=args.update_pip,
        ask=args.ask,
        dry_run=args.dry_run,
        include_optional=args.include_optional,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
