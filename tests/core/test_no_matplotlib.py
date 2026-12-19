"""Guard for ADR-0002: ``accuratum.core`` never imports matplotlib.

Two checks, because each misses what the other catches:

- a static scan of every ``accuratum/core/**/*.py`` for a direct
  ``import matplotlib`` / ``from matplotlib ...``, even one inside a
  function that the import check never runs;
- a fresh interpreter that imports every module under ``accuratum.core``
  and checks that matplotlib is not in ``sys.modules``, which also catches
  an indirect import through another module or dependency.

Modules are discovered with ``pkgutil``, so new ones are covered.
"""

import ast
import pkgutil
import subprocess
import sys
from pathlib import Path

import accuratum.core

CORE_DIR = Path(accuratum.core.__file__).parent


def _core_module_names() -> list[str]:
    return sorted(info.name for info in pkgutil.walk_packages(accuratum.core.__path__, prefix="accuratum.core."))


def _matplotlib_imports(path: Path) -> list[str]:
    """Return ``file:line`` for every direct matplotlib import in ``path``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        if any(name == "matplotlib" or name.startswith("matplotlib.") for name in names):
            hits.append(f"{path.name}:{node.lineno}")
    return hits


def test_scan_finds_a_matplotlib_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import os\n\ndef f():\n    from matplotlib import pyplot\n    import matplotlib.colors as c\n")
    assert _matplotlib_imports(bad) == ["bad.py:4", "bad.py:5"]


def test_discovery_finds_the_core_modules():
    names = _core_module_names()
    assert "accuratum.core.spec" in names
    assert "accuratum.core.builder" in names


def test_no_core_file_imports_matplotlib():
    files = sorted(CORE_DIR.rglob("*.py"))
    assert files
    hits = [hit for path in files for hit in _matplotlib_imports(path)]
    assert hits == [], f"accuratum/core/ imports matplotlib: {hits}"


def test_importing_all_of_core_does_not_load_matplotlib():
    imports = "".join(f"import {name}\n" for name in _core_module_names())
    code = (
        "import sys\n"
        "import accuratum.core\n"
        f"{imports}"
        "loaded = sorted(m for m in sys.modules if m == 'matplotlib' or m.startswith('matplotlib.'))\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
