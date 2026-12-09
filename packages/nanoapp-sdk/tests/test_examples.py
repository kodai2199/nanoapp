"""F21: every public name has a running example in its docstring."""

import doctest
import importlib
import pkgutil

import nanoapp_sdk
from nanoapp_sdk.runtime import run as _run

PUBLIC_MODULES = [
    "nanoapp_sdk",
    "nanoapp_sdk.tooling.manifest",
    "nanoapp_sdk.declare.params",
    "nanoapp_sdk.kinds",
    "nanoapp_sdk.testing",
]
CONSTANTS = {"BEGIN", "END"}


def public_objects():
    """``(dotted name, object)`` for every function and class in the ``__all__`` lists, and ``Run``'s methods."""
    found = {}
    for module in PUBLIC_MODULES:
        loaded = importlib.import_module(module)
        for name in loaded.__all__:
            obj = getattr(loaded, name)
            if name not in CONSTANTS and callable(obj):
                found[f"{module}.{name}"] = obj
    for name, obj in vars(_run.Run).items():
        if not name.startswith("_") and callable(obj):
            found[f"run.{name}"] = obj
    return found


def sdk_modules():
    names = ["nanoapp_sdk"] + [
        info.name
        for info in pkgutil.walk_packages(nanoapp_sdk.__path__, "nanoapp_sdk.")
        if not info.name.endswith(".__main__")
    ]
    return [importlib.import_module(name) for name in names]


def test_every_public_function_and_class_has_an_example_in_its_docstring():
    parser = doctest.DocTestParser()
    without = [
        name
        for name, obj in public_objects().items()
        if not parser.get_examples(obj.__doc__ or "")
    ]
    assert without == [], f"no '>>>' example in the docstring of: {without}"


def test_every_example_of_the_sdk_runs_and_every_public_name_was_among_them():
    finder = doctest.DocTestFinder()
    runner = doctest.DocTestRunner(optionflags=0)
    output, ran = [], set()
    for module in sdk_modules():
        for test in finder.find(module):
            if test.examples:
                ran.add(test.docstring)
                runner.run(test, out=output.append, clear_globs=True)
    assert runner.failures == 0, "".join(output)
    assert runner.tries > 0
    not_run = [
        name for name, obj in public_objects().items() if (obj.__doc__ or "") not in ran
    ]
    assert not_run == [], f"examples of these names were not run: {not_run}"
