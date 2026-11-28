import nanoapp_sdk


def test_version_is_a_non_empty_string() -> None:
    assert isinstance(nanoapp_sdk.__version__, str)
    assert nanoapp_sdk.__version__
