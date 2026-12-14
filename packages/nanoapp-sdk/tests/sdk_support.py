"""What several SDK tests share: a source-meter kind and the "must be refused" helpers."""

import pytest

from nanoapp_sdk import DeclarationError, ParameterError, kinds


class DC(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


def _message(build, error):
    with pytest.raises(error) as caught:
        build()
    return str(caught.value)


def refused(build):
    """The message of the `DeclarationError` that `build()` raises."""
    return _message(build, DeclarationError)


def refused_parameter(build):
    """The message of the `ParameterError` that `build()` raises."""
    return _message(build, ParameterError)
