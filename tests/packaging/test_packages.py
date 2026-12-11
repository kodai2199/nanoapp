"""The installers and package manager files (M7 step 8b): templates, kind zips, the IExpress directive.

Quick and offline. The installers' real runs (R11) and the package managers' own checks (R13) are in CI's
`installers` and `packages-check` jobs; here only makepkg, where it exists, builds a small package.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest
from nanoapp_core import updates

REPO = Path(__file__).resolve().parent.parent.parent
SHA = "ab" * 32


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


installers = _load("build_installers")
manifests = _load("package_manifests")


def _zip(path: Path) -> Path:
    """A small zip shaped like the system's: an executable, a link, a folder and install.toml."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("nanoapp", (2026, 1, 2, 3, 4, 6))
        info.create_system = 3
        info.external_attr = (stat.S_IFREG | 0o755) << 16
        archive.writestr(info, "#!/bin/sh\necho NanoApp 9.9.9\n")
        info = zipfile.ZipInfo("app/", (2026, 1, 2, 3, 4, 6))
        info.create_system = 3
        info.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
        archive.writestr(info, b"")
        info = zipfile.ZipInfo("app/python", (2026, 1, 2, 3, 4, 6))
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "../nanoapp")
        info = zipfile.ZipInfo("app/data.txt", (2026, 1, 2, 3, 4, 6))
        info.create_system = 3
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, "data")
        info = zipfile.ZipInfo("install.toml", (2026, 1, 2, 3, 4, 6))
        info.create_system = 3
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, 'kind = "zip"\n')
    return path


# -- kind zips ----------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(installers.KINDS))
def test_kind_zip_changes_only_the_kind(tmp_path: Path, kind: str) -> None:
    source = _zip(tmp_path / "NanoApp-1.0.0-linux-x86_64.zip")
    target = tmp_path / installers.kind_zip_name(source.name, kind)
    installers.rewrite_kind(source, target, kind)
    assert target.name == f"NanoApp-1.0.0-linux-x86_64-{kind}.zip"
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(target) as after:
        assert [i.filename for i in after.infolist()] == [
            i.filename for i in before.infolist()
        ]
        assert after.read("install.toml").decode() == f'kind = "{kind}"\n'
        for old in before.infolist():
            new = after.getinfo(old.filename)
            assert new.external_attr == old.external_attr, old.filename
            assert new.create_system == old.create_system
            assert new.date_time == old.date_time
            if old.filename != "install.toml":
                assert after.read(old) == before.read(old)


def test_kind_zip_unzips_with_modes_and_links(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("symlinks need rights on Windows")
    source = _zip(tmp_path / "NanoApp-1.0.0-linux-x86_64.zip")
    target = tmp_path / "kind.zip"
    installers.rewrite_kind(source, target, "aur")
    build_zip = _load("build_zip")
    build_zip.extract(target, tmp_path / "out")
    out = tmp_path / "out"
    assert os.access(out / "nanoapp", os.X_OK)
    assert not os.access(out / "app" / "data.txt", os.X_OK)
    assert (out / "app" / "python").is_symlink()
    assert os.readlink(out / "app" / "python") == "../nanoapp"
    assert 'kind = "aur"' in (out / "install.toml").read_text()


def test_kind_zip_refuses_a_zip_without_install_toml(tmp_path: Path) -> None:
    source = tmp_path / "bare.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("nanoapp", "x")
    target = tmp_path / "bare-aur.zip"
    with pytest.raises(SystemExit):
        installers.rewrite_kind(source, target, "aur")
    assert not target.exists()


def test_kind_zip_refuses_an_unknown_kind(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        installers.rewrite_kind(_zip(tmp_path / "a.zip"), tmp_path / "b.zip", "snap")


def test_each_kind_takes_its_systems_zip() -> None:
    assert installers.KINDS == {"brew": "macos", "aur": "linux", "winget": "windows"}


# -- installers ---------------------------------------------------------------------------------


def test_command_installer_is_install_sh_with_the_version() -> None:
    text = (REPO / "install.sh").read_text(encoding="utf-8")
    out = installers.render_command(text, "1.2.3")
    lines = out.splitlines()
    assert lines[0] == "#!/bin/sh"
    assert "NANOAPP_VERSION=${NANOAPP_VERSION:-1.2.3}" in lines[:6]
    assert "# This file installs release 1.2.3, not the newest" in lines[1]
    assert "export NANOAPP_VERSION" in lines[:6]
    assert out.endswith(text.split("\n", 1)[1])


def test_command_installer_needs_a_shebang() -> None:
    with pytest.raises(ValueError):
        installers.render_command("echo hi\n", "1.2.3")


def test_scripts_are_written_executable(tmp_path: Path) -> None:
    command, archive, shell = installers.build_scripts(tmp_path, "1.2.3")
    assert [command.name, archive.name, shell.name] == [
        "Install NanoApp.command",
        "Install-NanoApp-macos.zip",
        "install-nanoapp.sh",
    ]
    for path in (command, shell):
        assert path.read_text(encoding="utf-8").startswith("#!/bin/sh\n")
        if sys.platform != "win32":
            assert os.access(path, os.X_OK)
    # a download loses the mode of the file itself: the zip keeps it
    with zipfile.ZipFile(archive) as zipped:
        (info,) = zipped.infolist()
        assert info.filename == command.name
        assert stat.S_IMODE(info.external_attr >> 16) == 0o755
        assert zipped.read(info) == command.read_bytes()


@pytest.mark.skipif(sys.platform == "win32", reason="runs a POSIX shell")
@pytest.mark.parametrize("override", [None, "9.9.9", "v9.9.9"])
def test_installer_asks_for_its_version_unless_told_otherwise(
    tmp_path: Path, override: str | None
) -> None:
    """Run the rendered script against a fake curl and uv: which release does it ask for?"""
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    calls = tmp_path / "calls.txt"
    bin_dir = tmp_path / "toolbin"
    bin_dir.mkdir()
    (stubs / "curl").write_text(
        f"""#!/bin/sh
url=
file=
while [ $# -gt 0 ]; do
    case $1 in
        -o) file=$2; shift ;;
        http*) url=$1 ;;
    esac
    shift
done
echo "curl $url" >> '{calls}'
case $url in
    */install-requirements.txt)
        printf 'nanoapp @ https://x/nanoapp-1-py3-none-any.whl\\nnanoapp-core @ https://x/c.whl\\nnanoapp-sdk @ https://x/s.whl\\n' > "$file" ;;
    *) : > "$file" ;;
esac
""",
        encoding="utf-8",
    )
    (stubs / "uv").write_text(
        f"""#!/bin/sh
case $1 in
    --version) echo "uv 0.9.0" ;;
    tool)
        case $2 in
            dir) echo '{bin_dir}' ;;
            install) echo "uv $*" >> '{calls}'; printf '#!/bin/sh\\n' > '{bin_dir}/nanoapp'; chmod +x '{bin_dir}/nanoapp' ;;
        esac ;;
esac
""",
        encoding="utf-8",
    )
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    script = installers.build_scripts(tmp_path / "out", "1.2.3")[2]
    env = {
        "PATH": f"{stubs}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "HOME": str(tmp_path / "home"),
        "TMPDIR": str(tmp_path),
        "NANOAPP_NO_START": "1",
        "NANOAPP_NO_SHORTCUTS": "1",
    }
    if override:
        env["NANOAPP_VERSION"] = override
    done = subprocess.run(
        ["sh", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    tag = "v" + (override or "1.2.3").removeprefix("v")
    text = calls.read_text(encoding="utf-8")
    assert f"/releases/download/{tag}/install-requirements.txt" in text
    assert f"/releases/download/{tag}/constraints.txt" in text
    assert "uv tool install" in text
    assert (bin_dir / "nanoapp").exists()


def test_windows_script_is_install_ps1_with_the_version() -> None:
    text = (REPO / "install.ps1").read_text(encoding="utf-8")
    out = installers.render_windows_script(text, "1.2.3")
    first = out.splitlines()[:2]
    assert first[0].startswith("# This file installs release 1.2.3, not the newest")
    assert (
        first[1] == "if (-not $env:NANOAPP_VERSION) { $env:NANOAPP_VERSION = '1.2.3' }"
    )
    assert out.endswith(text)
    out.encode(
        "ascii"
    )  # Windows PowerShell 5.1 reads a file without a byte-order mark as ANSI


def test_iexpress_directive_renders() -> None:
    template = (REPO / "packaging" / "windows" / "installer.sed").read_text(
        encoding="utf-8"
    )
    out = installers.render_sed(
        template,
        target=r"C:\out\NanoApp-Setup.exe",
        source=r"C:\work",
        version="1.2.3",
    )
    assert "@" not in out
    assert r"TargetName=C:\out\NanoApp-Setup.exe" in out
    assert 'FILE0="install.ps1"' in out
    assert "SourceFiles0=C:\\work\\\n" in out
    assert "FriendlyName=NanoApp 1.2.3" in out
    # double-click: a window of the script's own, kept open when it failed
    launched = next(
        line for line in out.splitlines() if line.startswith("AppLaunched=powershell")
    )
    assert "-ExecutionPolicy Bypass" in launched
    assert "Read-Host" in launched
    assert "%" not in launched
    # unattended (/Q): no prompt, the script's exit code
    quiet = [line for line in out.splitlines() if "QuietInstCmd=powershell" in line]
    assert len(quiet) == 2
    assert all(
        "-File install.ps1" in line and "Read-Host" not in line for line in quiet
    )
    out.encode("ascii")


def test_fill_refuses_a_name_without_a_value() -> None:
    with pytest.raises(ValueError, match="OTHER"):
        installers.fill("@ONE@ @OTHER@", {"ONE": "1"})


# -- Homebrew, AUR, winget ----------------------------------------------------------------------


def test_formula_renders() -> None:
    template = (REPO / "packaging" / "homebrew" / "nanoapp.rb").read_text(
        encoding="utf-8"
    )
    out = manifests.render_formula(template, "1.2.3", "https://x/y.zip", SHA)
    assert 'url "https://x/y.zip"' in out
    assert 'version "1.2.3"' in out
    assert f'sha256 "{SHA}"' in out
    assert "libexec" in out
    assert 'bin.install_symlink libexec/"NanoApp.command" => "nanoapp"' in out
    assert "nanoapp --shortcuts" in out
    assert 'license "GPL-3.0-or-later"' in out


def _aur(tmp_path: Path, url: str = "https://x/y.zip") -> Path:
    zipped = _zip(tmp_path / "y.zip")
    folder = tmp_path / "aur"
    folder.mkdir()
    manifests.write_aur(folder, "1.2.3", url, manifests.sha256(zipped))
    return folder


def test_aur_files_render(tmp_path: Path) -> None:
    folder = _aur(tmp_path)
    pkgbuild = (folder / "PKGBUILD").read_text(encoding="utf-8")
    srcinfo = (folder / ".SRCINFO").read_text(encoding="utf-8")
    assert "pkgname=nanoapp-bin" in pkgbuild
    assert "pkgver=1.2.3" in pkgbuild
    assert "license=('GPL-3.0-or-later')" in pkgbuild
    assert "/opt/nanoapp" in pkgbuild
    assert "/usr/bin/nanoapp" in pkgbuild
    assert "/usr/share/applications/nanoapp.desktop" in pkgbuild
    assert "/usr/share/icons/hicolor/scalable/apps/nanoapp.svg" in pkgbuild
    assert "pkgver = 1.2.3" in srcinfo
    assert "source = nanoapp-1.2.3.zip::https://x/y.zip" in srcinfo
    assert "@" not in pkgbuild.replace("$pkgdir", "")
    assert "@" not in srcinfo
    # the checksums of the files beside the PKGBUILD are those of the files
    for name in ("nanoapp.desktop", "nanoapp.svg", "LICENSE"):
        assert manifests.sha256(folder / name) in pkgbuild
        assert manifests.sha256(folder / name) in srcinfo
    assert (folder / "nanoapp.svg").read_bytes() == (
        REPO / "src" / "nanoapp" / "brand" / "mark.svg"
    ).read_bytes()


def test_winget_manifests_render() -> None:
    files = manifests.render_winget("1.2.3", "https://x/y.zip", SHA)
    pid = manifests.PACKAGE_ID
    assert pid == f"{manifests.PUBLISHER}.NanoApp"
    # the app's "update with" command names the same package
    assert updates.WINGET_ID == pid
    assert sorted(files) == [
        f"{pid}.installer.yaml",
        f"{pid}.locale.en-US.yaml",
        f"{pid}.yaml",
    ]
    installer = files[f"{pid}.installer.yaml"]
    assert "InstallerType: zip" in installer
    assert "NestedInstallerType: portable" in installer
    assert "RelativeFilePath: NanoApp.exe" in installer
    # NanoApp.exe finds its Python from its own path: winget puts the folder on PATH, no symlink alias.
    assert "ArchiveBinariesDependOnPath: true" in installer
    assert "PortableCommandAlias" not in installer
    assert "InstallerUrl: https://x/y.zip" in installer
    assert f"InstallerSha256: {SHA.upper()}" in installer
    for text in files.values():
        assert f"PackageIdentifier: {pid}" in text
        assert "PackageVersion: 1.2.3" in text
        assert "ManifestVersion: 1.28.0" in text
        assert "@" not in text
    assert "Publisher: " + manifests.PUBLISHER in files[f"{pid}.locale.en-US.yaml"]
    assert "ManifestType: version" in files[f"{pid}.yaml"]
    assert "DefaultLocale: en-US" in files[f"{pid}.yaml"]


def test_publisher_is_written_once() -> None:
    """The publisher is one constant: no template and no other script spells it out."""
    for template in (REPO / "packaging").rglob("*"):
        if template.is_file():
            assert "NanoApp.NanoApp" not in template.read_text(encoding="utf-8")
    for script in ("build_installers.py", "build_zip.py"):
        assert "PUBLISHER" not in (REPO / "scripts" / script).read_text(
            encoding="utf-8"
        )


def test_release_url_is_the_tags_asset() -> None:
    assert manifests.release_url("1.2.3", "a.zip") == (
        "https://github.com/kodai2199/nanoapp/releases/download/v1.2.3/a.zip"
    )


def test_sha256_of_a_file(tmp_path: Path) -> None:
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    assert manifests.sha256(path) == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


@pytest.mark.skipif(
    shutil.which("makepkg") is None
    or shutil.which("bsdtar") is None
    or shutil.which("fakeroot") is None
    or not hasattr(os, "geteuid")
    or os.geteuid() == 0,
    reason="needs makepkg, bsdtar and fakeroot, run by a user that is not root",
)
def test_makepkg_builds_the_package_from_the_zip(tmp_path: Path) -> None:
    zipped = tmp_path / "NanoApp-1.2.3-linux-x86_64-aur.zip"
    installers.rewrite_kind(_zip(tmp_path / "plain.zip"), zipped, "aur")
    folder = tmp_path / "aur"
    folder.mkdir()
    manifests.write_aur(folder, "1.2.3", zipped.as_uri(), manifests.sha256(zipped))
    env = {
        **os.environ,
        "HOME": str(tmp_path / "home"),
        "BUILDDIR": str(tmp_path / "build"),
        "PKGDEST": str(tmp_path / "pkg"),
        "SRCDEST": str(tmp_path / "src"),
        "SRCPKGDEST": str(tmp_path / "srcpkg"),
        "LOGDEST": str(tmp_path / "log"),
        "PACKAGER": "tests <tests@example.invalid>",
    }
    for key in ("BUILDDIR", "PKGDEST", "SRCDEST", "SRCPKGDEST", "LOGDEST"):
        Path(env[key]).mkdir()
    Path(env["HOME"]).mkdir()
    info = subprocess.run(
        ["makepkg", "--printsrcinfo"],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert info.returncode == 0, info.stderr
    assert info.stdout == (folder / ".SRCINFO").read_text(encoding="utf-8")
    # --nodeps: the Qt libraries it needs are the system's business, the package only names them
    built = subprocess.run(
        ["makepkg", "--nodeps", "--force", "--nocolor"],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    (package,) = (tmp_path / "pkg").glob("nanoapp-bin-1.2.3-1-x86_64.pkg.tar.*")
    listing = subprocess.run(
        ["bsdtar", "-tvf", str(package)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    names = {re.split(r"\s+", line, maxsplit=8)[-1] for line in listing.splitlines()}
    for wanted in (
        "opt/nanoapp/nanoapp",
        "opt/nanoapp/install.toml",
        "usr/bin/nanoapp -> /opt/nanoapp/nanoapp",
        "usr/share/applications/nanoapp.desktop",
        "usr/share/icons/hicolor/scalable/apps/nanoapp.svg",
        "usr/share/licenses/nanoapp-bin/LICENSE",
    ):
        assert wanted in names, wanted
    assert re.search(r"-rwxr-xr-x.* opt/nanoapp/nanoapp$", listing, re.MULTILINE)
