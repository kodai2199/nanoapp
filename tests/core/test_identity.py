"""What the desktop calls the running app (`nanoapp.identity`): name on the Dock and the taskbar.

The Linux parts run everywhere; the macOS and Windows parts only on their system (CI), and read the
name back from the system the way the Dock and the taskbar do. Nothing here shows a window.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Any

import pytest

from nanoapp import identity, shortcuts

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(autouse=True)
def offscreen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")


def test_before_app_names_the_desktop_file_on_linux(
    qapp: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QGuiApplication

    monkeypatch.setattr(identity, "desktop_entry", lambda: tmp_path / "nanoapp.desktop")
    before, name = QGuiApplication.desktopFileName(), QCoreApplication.applicationName()
    try:
        identity.before_app("linux")
        assert QGuiApplication.desktopFileName() == "nanoapp"
        assert (
            QCoreApplication.applicationName() == name
        )  # the data folders stay where they are
    finally:
        QGuiApplication.setDesktopFileName(before)


def test_the_desktop_entry_is_found_where_the_desktop_looks(tmp_path: Path) -> None:
    home, shared = tmp_path / "home", tmp_path / "shared"
    env = {
        "XDG_DATA_HOME": str(home),
        "XDG_DATA_DIRS": str(shared),
    }  # one folder: no separator
    assert identity.desktop_entry(env) is None
    entry = shared / "applications" / "nanoapp.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\n")
    assert identity.desktop_entry(env) == entry
    mine = home / "applications" / "nanoapp.desktop"
    mine.parent.mkdir(parents=True)
    mine.write_text("[Desktop Entry]\n")
    assert identity.desktop_entry(env) == mine


def test_without_an_entry_the_portal_warning_is_quiet(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtCore import QLoggingCategory
    from PySide6.QtGui import QGuiApplication

    rules: list[str] = []
    monkeypatch.setattr(identity, "desktop_entry", lambda: None)
    monkeypatch.setattr(QLoggingCategory, "setFilterRules", rules.append)
    before = QGuiApplication.desktopFileName()
    try:
        identity.before_app("linux")
    finally:
        QGuiApplication.setDesktopFileName(before)
    assert rules == ["qt.qpa.services.warning=false"]


def test_the_desktop_id_is_the_name_of_every_desktop_file(tmp_path: Path) -> None:
    ours = shortcuts._desktop_file(shortcuts.Folders(menu=tmp_path))
    assert ours.stem == identity.DESKTOP_ID
    assert (ROOT / "packaging/aur/nanoapp.desktop").stem == identity.DESKTOP_ID


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_before_app_survives_a_system_that_fails(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("no such library")

    monkeypatch.setattr(ctypes, "CDLL", fail)
    monkeypatch.setattr(ctypes, "WinDLL", fail, raising=False)
    identity.before_app(platform)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows names windows")
def test_name_window_does_nothing_off_windows() -> None:
    class Window:
        def winId(self) -> int:
            raise AssertionError("not asked")

    identity.name_window(Window(), ["nanoapp"], None)  # type: ignore[arg-type]


def test_name_window_survives_a_handle_that_is_not_a_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    class Window:
        def winId(self) -> int:
            return 0

    identity.name_window(Window(), ["nanoapp"], None)  # type: ignore[arg-type]


# --- macOS -------------------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="the Dock is macOS's")
def test_the_main_bundle_is_named_on_macos() -> None:
    identity.before_app()
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    address = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def send(
        target: int | None, selector: bytes, *args: Any, res: Any, types: Any = ()
    ) -> Any:
        prototype = ctypes.CFUNCTYPE(res, ctypes.c_void_p, ctypes.c_void_p, *types)
        return prototype(address)(target, objc.sel_registerName(selector), *args)

    bundle = send(objc.objc_getClass(b"NSBundle"), b"mainBundle", res=ctypes.c_void_p)
    info = send(bundle, b"infoDictionary", res=ctypes.c_void_p)
    for key in (b"CFBundleName", b"CFBundleDisplayName"):
        text = send(
            objc.objc_getClass(b"NSString"),
            b"stringWithUTF8String:",
            key,
            res=ctypes.c_void_p,
            types=(ctypes.c_char_p,),
        )
        value = send(
            info, b"objectForKey:", text, res=ctypes.c_void_p, types=(ctypes.c_void_p,)
        )
        assert send(value, b"UTF8String", res=ctypes.c_char_p) == b"NanoApp"


# --- Windows -----------------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="the taskbar is Windows's")
def test_the_process_id_is_set_on_windows() -> None:
    identity.before_app()
    shell32 = ctypes.WinDLL("shell32")
    shell32.GetCurrentProcessExplicitAppUserModelID.argtypes = [
        ctypes.POINTER(ctypes.c_void_p)
    ]
    shell32.GetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    pointer = ctypes.c_void_p()
    assert shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(pointer)) == 0
    try:
        assert ctypes.wstring_at(pointer.value) == identity.WINDOWS_ID
    finally:
        ctypes.WinDLL("ole32").CoTaskMemFree(ctypes.c_void_p(pointer.value))


@pytest.fixture
def hidden_window() -> Any:
    """A real HWND that is never shown (a STATIC control without WS_VISIBLE), in a COM apartment."""
    ole32 = ctypes.WinDLL("ole32")
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    ole32.CoInitialize(None)
    hwnd = user32.CreateWindowExW(
        0, "STATIC", "nanoapp", 0, 0, 0, 0, 0, None, None, None, None
    )
    assert hwnd
    yield hwnd
    user32.DestroyWindow(hwnd)
    ole32.CoUninitialize()


def read_property(hwnd: int, pid: int) -> str:
    store = identity._property_store(hwnd)
    try:
        get_value = identity._method(
            store,
            5,  # IPropertyStore::GetValue
            ctypes.POINTER(identity._PropertyKey),
            ctypes.POINTER(identity._PropVariant),
        )
        key = identity._PropertyKey(identity._guid(identity._APPUSERMODEL), pid)
        value = identity._PropVariant()
        assert get_value(store, ctypes.byref(key), ctypes.byref(value)) == 0
        assert value.vt == identity._VT_LPWSTR
        text = ctypes.wstring_at(value.pointer)
        ctypes.WinDLL("ole32").CoTaskMemFree(ctypes.c_void_p(value.pointer))
        return text
    finally:
        identity._method(store, 2)(store)


@pytest.mark.skipif(sys.platform != "win32", reason="the taskbar is Windows's")
def test_a_window_gets_its_id_relaunch_command_name_and_icon(
    hidden_window: int, tmp_path: Path
) -> None:
    class Window:
        def winId(self) -> int:
            return hidden_window

    icon = tmp_path / "NanoApp.ico"
    identity.name_window(
        Window(), [r"C:\Program Files\x\pythonw.exe", "-m", "nanoapp"], icon
    )  # type: ignore[arg-type]
    assert read_property(hidden_window, 5) == "kodai2199.NanoApp"
    assert (
        read_property(hidden_window, 2)
        == '"C:\\Program Files\\x\\pythonw.exe" -m nanoapp'
    )
    assert read_property(hidden_window, 4) == "NanoApp"
    assert read_property(hidden_window, 3) == f"{icon},0"
