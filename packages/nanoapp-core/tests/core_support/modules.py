"""Plugin source files, imported in the test's own process.

A plugin is not importable by name (it lives in its own folder, in its own environment), so a
test that runs its code in process loads the file by path.
"""

import importlib.util


def load_plugin_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
