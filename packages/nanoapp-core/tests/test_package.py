import nanoapp_core


def test_version_is_a_non_empty_string() -> None:
    assert isinstance(nanoapp_core.__version__, str)
    assert nanoapp_core.__version__
