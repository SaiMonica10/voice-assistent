"""
tools/ — JARVIS's abilities. Every module in this folder is loaded at startup,
and any function decorated with @tool (see core/tools.py) becomes available.

To add an ability: create tools/<something>.py with a @tool function. Done.
A module that fails to import is skipped with a warning; JARVIS keeps running.
"""

import importlib
import logging
import pkgutil

log = logging.getLogger(__name__)

_loaded = False


def load_all():
    global _loaded
    if _loaded:
        return
    for module in pkgutil.iter_modules(__path__):
        if module.name.startswith("_"):
            continue
        try:
            importlib.import_module(f"{__name__}.{module.name}")
        except Exception as e:
            log.warning(f"⚠️  Skipped tools/{module.name}.py: {e}", exc_info=True)
    _loaded = True
