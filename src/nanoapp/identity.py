"""What the desktop calls the running app: the Dock, the taskbar and the window switcher.

The process is the Python interpreter, so left alone each system shows "python". `before_app` runs
before the QApplication exists and `name_window` once the window has a native handle. Neither
raises: a name that does not show is no reason not to start.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PySide6.QtGui import QWindow

__all__ = [
    "DESKTOP_ID",
    "NAME",
    "WINDOWS_ID",
    "before_app",
    "desktop_entry",
    "name_window",
]

log = logging.getLogger("nanoapp.identity")

NAME = "NanoApp"
DESKTOP_ID = "nanoapp"  # the .desktop file's name, without the suffix
WINDOWS_ID = "kodai2199.NanoApp"  # the Windows AppUserModelID

_OBJC = "/usr/lib/libobjc.A.dylib"
_FOUNDATION = "/System/Library/Frameworks/Foundation.framework/Foundation"


def before_app(platform: str = sys.platform) -> None:
    """Name the app where the system reads it as the QApplication starts; call before it exists."""
    try:
        if platform == "darwin":
            _name_bundle()
        elif platform == "win32":
            _name_process()
        else:
            _name_desktop_file()
    except Exception:
        log.warning("could not name the process for %s", platform, exc_info=True)


def desktop_entry(env: Mapping[str, str] = os.environ) -> Path | None:
    """The installed `nanoapp.desktop` the desktop finds, or None (a run from a source checkout)."""
    home = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    shared = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for folder in [home, *shared.split(os.pathsep)]:
        entry = Path(folder) / "applications" / f"{DESKTOP_ID}.desktop"
        if folder and entry.is_file():
            return entry
    return None


# --- Linux ----------------------------------------------------------------------------------


def _name_desktop_file() -> None:
    """Tell the desktop which desktop file this is (Wayland app_id, KDE), so it takes its name and icon.

    Before the QApplication: the portal theme (`app._system_dialogs`) registers the app with the
    desktop as it starts, so a name set later finds it filed under the interpreter's ("python") and
    is refused ("Connection already associated with an application ID"). Not `setApplicationName`:
    that moves the QStandardPaths and QSettings folders.
    """
    # lazy: `shortcuts` imports this module without Qt
    from PySide6.QtCore import QLoggingCategory
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.setDesktopFileName(DESKTOP_ID)
    if desktop_entry() is None:
        # The portal knows no app without an installed entry and says so on every start; the
        # window still carries the name.
        QLoggingCategory.setFilterRules("qt.qpa.services.warning=false")


def name_window(window: QWindow, command: list[str], icon: Path | None) -> None:
    """Windows: give the window its own taskbar identity, relaunch command, name and icon.

    A zip or winget install makes no Start-menu shortcut, and without one the taskbar button
    would be named after pythonw.exe and could not be pinned.
    """
    if sys.platform != "win32":
        return
    try:
        _name_hwnd(int(window.winId()), command, icon)
    except Exception:
        log.warning("could not name the window", exc_info=True)


# --- macOS ----------------------------------------------------------------------------------


def _name_bundle() -> None:
    """Put the name in the main bundle's Info.plist dictionary: the interpreter has no bundle of
    its own, and the Dock and the menu bar read the name from this dictionary."""
    objc = ctypes.CDLL(_OBJC)
    ctypes.CDLL(_FOUNDATION)  # NSBundle and NSString live here
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    # objc_msgSend is one function for every call: it needs its own prototype for each.
    send_address = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def send(
        target: int,
        selector: str,
        *args: Any,
        types: tuple[Any, ...] = (),
        res: Any = ctypes.c_void_p,
    ) -> Any:
        prototype = ctypes.CFUNCTYPE(res, ctypes.c_void_p, ctypes.c_void_p, *types)
        return prototype(send_address)(
            target, objc.sel_registerName(selector.encode()), *args
        )

    bundle = send(objc.objc_getClass(b"NSBundle"), "mainBundle")
    info = send(bundle, "infoDictionary")
    if not bundle or not info:
        raise OSError("the main bundle has no info dictionary")
    # setObject:forKey: on an immutable dictionary raises an Objective-C exception, which would
    # abort the process: check first.
    mutable = objc.objc_getClass(b"NSMutableDictionary")
    if not send(
        info, "isKindOfClass:", mutable, types=(ctypes.c_void_p,), res=ctypes.c_bool
    ):
        raise OSError("the info dictionary of the main bundle is not mutable")
    string = objc.objc_getClass(b"NSString")
    value = send(
        string, "stringWithUTF8String:", NAME.encode(), types=(ctypes.c_char_p,)
    )
    for key in ("CFBundleName", "CFBundleDisplayName"):
        name = send(
            string, "stringWithUTF8String:", key.encode(), types=(ctypes.c_char_p,)
        )
        send(
            info,
            "setObject:forKey:",
            value,
            name,
            types=(ctypes.c_void_p, ctypes.c_void_p),
            res=None,
        )


# --- Windows --------------------------------------------------------------------------------


def _name_process() -> None:
    """Put the taskbar button under our own ID, not under pythonw.exe's."""
    shell32 = ctypes.WinDLL("shell32")
    shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
    shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    result = shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_ID)
    if result != 0:
        raise OSError(f"SetCurrentProcessExplicitAppUserModelID returned {result:#x}")


_APPUSERMODEL = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"  # PKEY_AppUserModel_* format id
_IID_PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_VT_LPWSTR = 31
# IPropertyStore's vtable slots (IUnknown's QueryInterface, AddRef, Release come first).
_RELEASE, _SET_VALUE, _COMMIT = 2, 6, 7
# AppUserModel property ids
_RELAUNCH_COMMAND, _RELAUNCH_ICON, _RELAUNCH_NAME, _ID = 2, 3, 4, 5


class _Guid(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", ctypes.c_uint32)]


class _PropVariant(ctypes.Structure):
    # vt, three reserved words, then a union whose widest member is two pointers; only the
    # string pointer is used. The size is 24 bytes on 64-bit Windows, as PROPVARIANT's.
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved", ctypes.c_ushort * 3),
        ("pointer", ctypes.c_void_p),
        ("padding", ctypes.c_void_p),
    ]


def _guid(text: str) -> _Guid:
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


def _method(store: int, slot: int, *types: Any) -> Any:
    """The COM method in vtable `slot` of `store`: call it with `store` as first argument."""
    pointers = ctypes.POINTER(ctypes.c_void_p)
    table = ctypes.cast(ctypes.cast(store, pointers)[0], pointers)
    result = ctypes.c_ulong if slot == _RELEASE else ctypes.c_long
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *types)(table[slot])


def _property_store(hwnd: int) -> int:
    """The window's IPropertyStore (a pointer to release)."""
    shell32 = ctypes.WinDLL("shell32")
    function = shell32.SHGetPropertyStoreForWindow
    function.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_Guid),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    function.restype = ctypes.c_long
    pointer = ctypes.c_void_p()
    iid = _guid(_IID_PROPERTY_STORE)
    result = function(hwnd, ctypes.byref(iid), ctypes.byref(pointer))
    if result != 0 or not pointer.value:
        raise OSError(f"SHGetPropertyStoreForWindow returned {result & 0xFFFFFFFF:#x}")
    return pointer.value


def _check(result: int, what: str) -> None:
    if result != 0:
        raise OSError(f"{what} returned {result & 0xFFFFFFFF:#x}")


def _name_hwnd(hwnd: int, command: list[str], icon: Path | None) -> None:
    # The relaunch properties before the ID, the order the taskbar reads them in (as Chromium does).
    values = {
        _RELAUNCH_COMMAND: subprocess.list2cmdline(command),
        _RELAUNCH_NAME: NAME,
    }
    if icon is not None:
        values[_RELAUNCH_ICON] = f"{icon},0"
    values[_ID] = WINDOWS_ID
    store = _property_store(hwnd)
    try:
        set_value = _method(
            store,
            _SET_VALUE,
            ctypes.POINTER(_PropertyKey),
            ctypes.POINTER(_PropVariant),
        )
        for pid, text in values.items():
            buffer = ctypes.create_unicode_buffer(text)  # SetValue copies it
            variant = _PropVariant(vt=_VT_LPWSTR, pointer=ctypes.addressof(buffer))
            key = _PropertyKey(_guid(_APPUSERMODEL), pid)
            _check(
                set_value(store, ctypes.byref(key), ctypes.byref(variant)),
                f"IPropertyStore.SetValue({pid})",
            )
        _check(_method(store, _COMMIT)(store), "IPropertyStore.Commit")
    finally:
        _method(store, _RELEASE)(store)
