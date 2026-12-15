"""Make custom_components.btwb importable without running its __init__.py
(which needs Home Assistant): register the folders as bare packages."""
import sys
import types
from pathlib import Path

_BTWB = Path(__file__).resolve().parent.parent / "custom_components" / "btwb"
for _name, _path in (
    ("custom_components", _BTWB.parent),
    ("custom_components.btwb", _BTWB),
):
    _mod = types.ModuleType(_name)
    _mod.__path__ = [str(_path)]
    sys.modules[_name] = _mod
