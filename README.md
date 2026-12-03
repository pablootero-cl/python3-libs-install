# python3-libs-install

Módulo universal en **Python 3** (`actualiza_librerias.py`) para detectar, inspeccionar e instalar dependencias faltantes en cualquier proyecto Python, combinando análisis sintáctico del código (`AST`) y lectura de manifiestos del proyecto.

## Descripción

`actualiza_librerias` permite integrar un detector e instalador de dependencias en proyectos Python sin depender de expresiones regulares frágiles ni de comandos con `sudo` o `shell`. Resuelve automáticamente la raíz del proyecto, filtra módulos de la librería estándar y módulos locales, traduce alias habituales de importación a nombres de paquetes en PyPI e instala los faltantes usando el intérprete activo (`sys.executable -m pip`).

## Mejoras respecto a la versión de 2024 (Gracias a Santi)

* **Análisis de código con AST:** Sustituye las expresiones regulares sobre texto plano por `ast.parse` para detectar `import`, `from ... import` e importaciones dinámicas (`__import__` e `importlib.import_module`), evitando falsos positivos en comentarios, cadenas o submódulos.
* **Lectura de manifiestos del proyecto:** Incorpora soporte para extraer dependencias declaradas desde `pyproject.toml`, `setup.cfg` y `requirements.txt` (incluyendo dependencias opcionales cuando se solicitan).
* **Filtrado de librería estándar y módulos locales:** Combina `sys.stdlib_module_names`, `importlib.util.find_spec()`, `importlib.metadata` y el escaneo recursivo de archivos y carpetas del proyecto para no confundir módulos propios o de la librería estándar con paquetes de PyPI.
* **Resolución automática de la raíz del proyecto:** Deja de depender únicamente del directorio actual y solo de la carpeta raíz; resuelve la raíz del proyecto mediante marcadores (`pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt`, `.git`) o mediante el parámetro `root`.
* **Ejecución segura y verificable de `pip`:** Reemplaza llamadas con `os.system`, `pip`/`pip3` sueltos o `sudo` por `[sys.executable, "-m", "pip", ...]`, comprobando códigos de retorno, capturando errores (`stderr`), aplicando `timeout` y devolviendo un resultado real de éxito o fallo.
* **Traducción de alias entre importación y PyPI:** Añade `PAQUETE_PARA_MODULO` para convertir nombres de importación a nombres de distribución en PyPI (como `PIL` a `Pillow`, `cv2` a `opencv-python` o `yaml` a `PyYAML`).
* **Soporte CLI y diagnóstico previo:** Incorpora `scan_project()` y opciones de línea de comandos como `--check`, `--dry-run`, `--ask`, `--json`, `--update-pip` e `--include-optional` para inspeccionar o simular antes de instalar.
* **Lectura en UTF-8 y salida limpia:** Lee archivos con codificación `UTF-8` manejando errores de lectura o sintaxis sin detener el análisis, y elimina el borrado de pantalla (`cls`/`clear`) tras cada paquete instalado.

## Funciones principales

* `scan_project(root=None, include_optional=False)`: Analiza importaciones del código, dependencias declaradas y paquetes faltantes sin instalar nada.
* `identify_dependencies(root=None)`: Devuelve los nombres de módulos de terceros faltantes detectados en el código fuente.
* `packages_to_pip(dependencies)`: Traduce alias conocidos de importación a nombres de paquete para `pip`.
* `actualizar_pip(timeout=300)`: Actualiza `pip` para el intérprete actual sin `shell` ni privilegios elevados.
* `install_dependencies(dependencies, timeout=300, dry_run=False)`: Instala los paquetes indicados usando `sys.executable -m pip` e informa éxitos y fallos.
* `main_lib(root=None, actualizar=False, ask=False, dry_run=False, json_output=False, include_optional=False)`: Orquesta el escaneo y la instalación de dependencias faltantes.

## Uso como módulo en tu proyecto

1. Copia `actualiza_librerias.py` en la raíz de tu proyecto o en una subcarpeta (por ejemplo, `librerias/` o `tools/`).
2. Importa el módulo en tu script principal:
   * En la misma carpeta: `import actualiza_librerias as lib`
   * En una subcarpeta: `import librerias.actualiza_librerias as lib`
3. Llama a `lib.main_lib()` (o `lib.main_lib(ask=True)` si deseas confirmación antes de instalar).

### Ejemplo (`prueba.py`)

```python
import librerias.actualiza_librerias as lib

# Verifica e instala dependencias faltantes (usa ask=True para pedir confirmación)
lib.main_lib(ask=False)

# Código de ejemplo de tu aplicación
import time

print("La hora actual es:", time.strftime("%H:%M:%S", time.localtime()))

# Aquí continúa tu programa
