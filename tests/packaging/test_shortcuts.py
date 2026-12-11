"""`nanoapp --shortcuts` (M7 step 5, Q7 a): the files each system gets, in temporary folders only.

Linux and macOS files are checked on every system; the Windows PowerShell text is checked everywhere and
a real ``.lnk`` is made only on Windows. Nothing here reads or writes a real home folder.
"""

from __future__ import annotations

import plistlib
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from nanoapp import __version__, identity, shortcuts
from nanoapp.shortcuts import Folders

FAKE = Path("/opt/nanoapp/bin/nanoapp-gui")


@pytest.fixture(autouse=True)
def offscreen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")


def tree(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def linux_folders(tmp_path: Path) -> Folders:
    return Folders(
        menu=tmp_path / "share" / "applications",
        icons=tmp_path / "share" / "icons" / "hicolor" / "scalable" / "apps",
    )


# --- Linux -------------------------------------------------------------------------------------


def test_linux_makes_a_menu_entry_and_its_icon(tmp_path: Path) -> None:
    folders = linux_folders(tmp_path)
    written = shortcuts.make(system="linux", launcher=FAKE, folders=folders)
    entry = folders.menu / "nanoapp.desktop"
    icon = folders.icons / "nanoapp.svg"
    assert set(written) == {entry, icon}
    assert icon.read_text(encoding="utf-8").startswith("<svg")
    lines = entry.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "[Desktop Entry]"
    assert {
        "Type=Application",
        "Name=NanoApp",
        f'Exec="{FAKE.as_posix()}"',
        f"Icon={icon.resolve()}",
        "Categories=Science;Education;",
        "Terminal=false",
    } <= set(lines)
    assert not any(line.startswith("StartupWMClass") for line in lines)


def test_linux_quotes_a_launcher_with_spaces_and_reserved_characters(
    tmp_path: Path,
) -> None:
    folders = linux_folders(tmp_path)
    odd = Path('/opt/my apps/50% "x"/nanoapp-gui')
    shortcuts.make(system="linux", launcher=odd, folders=folders)
    text = (folders.menu / "nanoapp.desktop").read_text(encoding="utf-8")
    assert 'Exec="/opt/my apps/50%% \\\\"x\\\\"/nanoapp-gui"\n' in text


def test_the_interpreter_as_launcher_runs_the_package(tmp_path: Path) -> None:
    folders = linux_folders(tmp_path)
    shortcuts.make(
        system="linux", launcher=Path("/usr/bin/python3.14"), folders=folders
    )
    text = (folders.menu / "nanoapp.desktop").read_text(encoding="utf-8")
    assert 'Exec="/usr/bin/python3.14" "-m" "nanoapp"\n' in text


# --- macOS -------------------------------------------------------------------------------------


def test_macos_makes_an_app_that_starts_the_launcher(tmp_path: Path) -> None:
    folders = Folders(menu=tmp_path / "Applications")
    written = shortcuts.make(system="macos", launcher=FAKE, folders=folders)
    contents = folders.menu / "NanoApp.app" / "Contents"
    assert set(written) == {
        contents / "Info.plist",
        contents / "MacOS" / "NanoApp",
        contents / "Resources" / "NanoApp.icns",
    }
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundleName"] == "NanoApp"
    assert info["CFBundleIdentifier"] == shortcuts.BUNDLE_ID
    assert info["CFBundleExecutable"] == "NanoApp"
    assert info["CFBundleIconFile"] == "NanoApp"
    assert info["CFBundleShortVersionString"] == __version__
    script = contents / "MacOS" / "NanoApp"
    assert (
        script.read_text(encoding="utf-8")
        == f'#!/bin/sh\nexec {FAKE.as_posix()} "$@"\n'
    )
    if sys.platform != "win32":  # Windows keeps no execute bit
        assert script.stat().st_mode & stat.S_IXUSR
    assert (contents / "Resources" / "NanoApp.icns").read_bytes()[:4] == b"icns"


def test_macos_script_quotes_a_launcher_with_spaces(tmp_path: Path) -> None:
    folders = Folders(menu=tmp_path / "Applications")
    shortcuts.make(system="macos", launcher=Path("/a b/nanoapp"), folders=folders)
    script = folders.menu / "NanoApp.app" / "Contents" / "MacOS" / "NanoApp"
    assert "exec '/a b/nanoapp' \"$@\"" in script.read_text(encoding="utf-8")


# --- Windows -----------------------------------------------------------------------------------


def windows_folders(tmp_path: Path) -> Folders:
    return Folders(
        menu=tmp_path / "Start Menu" / "Programs",
        desktop=tmp_path / "Desktop",
        icons=tmp_path / "Local" / "NanoApp" / "Icons",
    )


def test_the_powershell_text_makes_both_links_to_the_gui_launcher(
    tmp_path: Path,
) -> None:
    folders = windows_folders(tmp_path)
    links = [folders.desktop / "NanoApp.lnk", folders.menu / "NanoApp.lnk"]
    icon = folders.icons / "NanoApp.ico"
    script = shortcuts.powershell_script(
        links, Path(r"C:\x\Scripts\nanoapp-gui.exe"), icon
    )
    assert "WScript.Shell" in script
    assert script.count("CreateShortcut(") == 2
    assert all(f"'{link}'" in script for link in links)
    assert script.count(r"$link.TargetPath = 'C:\x\Scripts\nanoapp-gui.exe'") == 2
    assert f"$link.IconLocation = '{icon},0'" in script
    assert script.count("$link.Save()") == 2
    # each link is stamped with the ID the running app sets, after it is saved
    stamp = f"[NanoAppLink]::Stamp({{}}, '{identity.WINDOWS_ID}')"
    assert script.count("Add-Type") == 1 and "System.AppUserModel.ID" in script
    for link in links:
        assert f"$link.Save()\n{stamp.format(shortcuts._quoted(link))}" in script


def test_the_powershell_text_doubles_a_quote_in_a_path(tmp_path: Path) -> None:
    link = tmp_path / "it's" / "NanoApp.lnk"
    script = shortcuts.powershell_script([link], FAKE, tmp_path / "NanoApp.ico")
    assert f"'{str(link).replace(chr(39), chr(39) * 2)}'" in script


def test_windows_renders_the_icon_and_hands_the_text_to_powershell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = windows_folders(tmp_path)
    seen: list[str] = []
    monkeypatch.setattr(shortcuts, "_run_powershell", seen.append)
    written = shortcuts.make(system="windows", launcher=FAKE, folders=folders)
    icon = folders.icons / "NanoApp.ico"
    assert written == [
        icon,
        folders.desktop / "NanoApp.lnk",
        folders.menu / "NanoApp.lnk",
    ]
    assert icon.read_bytes()[:4] == b"\x00\x00\x01\x00"  # an ICO header
    assert len(seen) == 1 and "CreateShortcut" in seen[0]


def test_windows_removes_what_it_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = windows_folders(tmp_path)

    def fake_links(script: str) -> None:  # what PowerShell would have written
        for link in (folders.desktop / "NanoApp.lnk", folders.menu / "NanoApp.lnk"):
            link.write_bytes(b"lnk")

    monkeypatch.setattr(shortcuts, "_run_powershell", fake_links)
    made = shortcuts.make(system="windows", launcher=FAKE, folders=folders)
    assert set(shortcuts.remove(system="windows", folders=folders)) == set(made)
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


def link_id(link: Path) -> str:
    """The System.AppUserModel.ID of a .lnk, as Explorer reads it."""
    script = (
        "(New-Object -ComObject Shell.Application)"
        f".NameSpace({shortcuts._quoted(link.parent)})"
        f".ParseName({shortcuts._quoted(link.name)})"
        ".ExtendedProperty('System.AppUserModel.ID')"
    )
    done = subprocess.run(
        shortcuts._powershell(script),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return done.stdout.strip()


@pytest.mark.skipif(sys.platform != "win32", reason="a real .lnk needs Windows")
def test_a_real_lnk_is_made_and_removed_on_windows(tmp_path: Path) -> None:
    folders = windows_folders(tmp_path)
    for folder in (folders.menu, folders.desktop):
        folder.mkdir(parents=True)
    made = shortcuts.make(
        system="windows", launcher=Path(sys.executable), folders=folders
    )
    assert all(path.is_file() for path in made)
    assert made[1].read_bytes()[:4] == b"L\x00\x00\x00"  # a shell link header
    for link in made[1:]:  # the taskbar finds the link through the ID the process sets
        assert link_id(link) == identity.WINDOWS_ID
    shortcuts.remove(system="windows", folders=folders)
    assert not any(path.exists() for path in made)


# --- every system ------------------------------------------------------------------------------


def one_system(system: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Folders:
    if system == "linux":
        return linux_folders(tmp_path)
    if system == "macos":
        return Folders(menu=tmp_path / "Applications")
    folders = windows_folders(tmp_path)
    monkeypatch.setattr(shortcuts, "_run_powershell", lambda script: None)
    return folders


@pytest.mark.parametrize("system", ["linux", "macos", "windows"])
def test_make_twice_changes_nothing_and_remove_leaves_no_file(
    system: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = one_system(system, tmp_path, monkeypatch)
    first = shortcuts.make(system=system, launcher=FAKE, folders=folders)
    before = tree(tmp_path)
    again = shortcuts.make(system=system, launcher=FAKE, folders=folders)
    assert again == first and tree(tmp_path) == before
    gone = shortcuts.remove(system=system, folders=folders)
    assert gone
    assert not any(p.is_file() for p in tmp_path.rglob("*"))
    assert shortcuts.remove(system=system, folders=folders) == []


def test_an_unknown_system_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        shortcuts.make(system="beos", launcher=FAKE, folders=Folders(menu=tmp_path))
    with pytest.raises(ValueError):
        shortcuts.default_folders("beos")


def test_make_writes_only_where_the_folders_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(shortcuts, "_home", lambda: home)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    folders = linux_folders(tmp_path / "elsewhere")
    shortcuts.make(system="linux", launcher=FAKE, folders=folders)
    assert tree(home) == []


# --- the default folders and the launcher ------------------------------------------------------


def test_default_folders_follow_each_systems_convention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shortcuts, "_home", lambda: tmp_path)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    linux = shortcuts.default_folders("linux")
    assert linux.menu == tmp_path / ".local/share/applications"
    assert linux.icons == tmp_path / ".local/share/icons/hicolor/scalable/apps"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert shortcuts.default_folders("linux").menu == tmp_path / "xdg" / "applications"
    assert shortcuts.default_folders("macos").menu == tmp_path / "Applications"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    windows = shortcuts.default_folders("windows")
    assert windows.icons == tmp_path / "Local" / "NanoApp" / "Icons"
    assert windows.desktop is not None and windows.menu.name == "Programs"


def test_the_launcher_is_the_gui_script_beside_the_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = ".exe" if sys.platform == "win32" else ""
    python = bin_dir / ("python" + exe)
    python.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(shortcuts.shutil, "which", lambda name: None)
    assert shortcuts.launcher() == python  # nothing else: the interpreter, run with -m
    (bin_dir / ("nanoapp" + exe)).write_bytes(b"")
    assert shortcuts.launcher() == bin_dir / ("nanoapp" + exe)
    (bin_dir / ("nanoapp-gui" + exe)).write_bytes(b"")
    assert shortcuts.launcher() == bin_dir / ("nanoapp-gui" + exe)


def test_the_launcher_falls_back_to_nanoapp_on_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "bin" / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(shortcuts.shutil, "which", lambda name: "/usr/bin/nanoapp")
    assert shortcuts.launcher() == Path("/usr/bin/nanoapp")


# --- zip installs and the command line ----------------------------------------------------------


def test_a_zip_install_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    assert shortcuts.refusal() is None
    (tmp_path / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    assert "zip" in (shortcuts.refusal() or "")


def run_main(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    from nanoapp.app import main

    code = main(args)
    out, err = capsys.readouterr()
    return code, out, err


def test_version_prints_the_name_and_the_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_main(["--version"], capsys) == (0, f"NanoApp {__version__}\n", "")


def test_shortcuts_makes_and_removes_through_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folders = linux_folders(tmp_path)
    monkeypatch.setattr(shortcuts, "system_name", lambda: "linux")
    monkeypatch.setattr(shortcuts, "default_folders", lambda system: folders)
    monkeypatch.setattr(shortcuts, "launcher", lambda: FAKE)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "prefix"))
    code, out, err = run_main(["--shortcuts"], capsys)
    assert (code, err) == (0, "") and "nanoapp.desktop" in out
    assert (folders.menu / "nanoapp.desktop").is_file()
    code, out, err = run_main(["--shortcuts", "remove"], capsys)
    assert (code, err) == (0, "") and "nanoapp.desktop" in out
    assert not (folders.menu / "nanoapp.desktop").exists()


def test_shortcuts_on_a_zip_install_fails_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(
        shortcuts, "default_folders", lambda system: Folders(menu=tmp_path / "m")
    )
    code, out, err = run_main(["--shortcuts"], capsys)
    assert code == 1 and out == "" and len(err.splitlines()) == 1
    assert not (tmp_path / "m").exists()


def test_shortcuts_with_a_stray_word_fails_with_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = run_main(["--shortcuts", "delete"], capsys)
    assert code == 1 and out == "" and len(err.splitlines()) == 1


@pytest.mark.parametrize("mark", ["'", "‘", "’", "‚", "‛"])
def test_the_powershell_text_doubles_every_kind_of_single_quote(
    tmp_path: Path, mark: str
) -> None:
    link = tmp_path / f"O{mark}Neil" / "NanoApp.lnk"
    script = shortcuts.powershell_script([link], FAKE, tmp_path / "NanoApp.ico")
    assert f"'{str(link).replace(mark, mark * 2)}'" in script


def test_remove_unlinks_a_symlinked_macos_app_and_keeps_what_it_points_at(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = one_system("macos", tmp_path, monkeypatch)
    shortcuts.make(system="macos", launcher=FAKE, folders=folders)
    bundle = folders.menu / "NanoApp.app"
    assert bundle.is_dir()
    real = tmp_path / "elsewhere" / bundle.name
    real.parent.mkdir()
    bundle.rename(real)
    bundle.symlink_to(real, target_is_directory=True)
    assert shortcuts.remove(system="macos", folders=folders) == [bundle]
    assert not bundle.is_symlink() and real.is_dir()


# --- AppImage -----------------------------------------------------------------------------------


def _appimage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An AppImage's mount (install.toml says appimage) and the .AppImage file it came from."""
    mount = tmp_path / ".mount_NanoApXYZ"
    (mount / "app" / "bin").mkdir(parents=True)
    (mount / "app" / "bin" / "nanoapp").write_text("", encoding="utf-8")
    (mount / "install.toml").write_text('kind = "appimage"\n', encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(mount / "app"))
    monkeypatch.setattr(sys, "executable", str(mount / "app" / "bin" / "python"))
    image = tmp_path / "Apps dir" / "NanoApp-1.0.0-x86_64.AppImage"
    image.parent.mkdir()
    image.write_bytes(b"")
    return image


def test_an_appimage_starts_its_icons_from_the_appimage_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = _appimage(tmp_path, monkeypatch)
    monkeypatch.setenv("APPIMAGE", str(image))
    assert shortcuts.refusal() is None
    assert shortcuts.launcher() == image
    folders = linux_folders(tmp_path)
    shortcuts.make(system="linux", launcher=shortcuts.launcher(), folders=folders)
    text = (folders.menu / "nanoapp.desktop").read_text(encoding="utf-8")
    exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
    assert exec_line == f'Exec="{image.as_posix()}"'
    assert ".mount_" not in exec_line


def test_an_unpacked_appimage_is_refused_like_a_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _appimage(tmp_path, monkeypatch)
    monkeypatch.delenv("APPIMAGE", raising=False)
    assert "AppImage" in (shortcuts.refusal() or "")


def test_an_appimage_variable_from_another_app_is_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "Terminal.AppImage"
    other.write_bytes(b"")
    monkeypatch.setenv("APPIMAGE", str(other))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "prefix"))
    monkeypatch.setattr(shortcuts.shutil, "which", lambda name: "/usr/bin/nanoapp")
    assert shortcuts.launcher() != other
