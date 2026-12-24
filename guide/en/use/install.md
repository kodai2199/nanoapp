# Install and update

!!! abstract "At a glance"
    NanoApp installs into the user account: no administrator rights, and no Python of your own needed. Seven ways, by how the
    computer is meant to install and update:

    | Method | Systems | Updates |
    |---|---|---|
    | [Install line](#one-line): one command in a terminal | Windows, macOS, Linux | from the app, **Update**{.ui} |
    | [Installer](#installer): download, double-click | Windows, macOS, Linux | from the app, **Update**{.ui} |
    | [winget](#managers) | Windows | `winget upgrade kodai2199.NanoApp` |
    | [Homebrew](#managers) | macOS | `brew upgrade nanoapp` |
    | [AUR](#managers), `nanoapp-bin` | Arch Linux | the AUR helper |
    | [Portable zip](#zip): unzip and run, nothing installed | Windows, macOS, Linux | download the next zip |
    | [AppImage](#appimage): one file, nothing installed | Linux | download the next AppImage |

## The install line {#one-line}

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

macOS and Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

It installs uv if the computer has none, then the newest release with its own Python, makes the icon and starts NanoApp. Run it
again to repair a broken install or to update an old one.

For another version, name it first. Windows: `$env:NANOAPP_VERSION = "0.7.0"`, then the line. macOS and Linux:
`curl -LsSf <address> | NANOAPP_VERSION=0.7.0 sh`.

??? note "Details: what the line prints, and the switches"
    One line per step; at the first failure it names the step, the reason and the line to run again.

    1. uv 0.9 or newer: the one already on the path, or else uv's own installer, which writes only in the user's folders.
    2. The version: `NANOAPP_VERSION`, or the newest release. Never the work in progress.
    3. The release's list of built packages and the versions it was tested with.
    4. NanoApp, installed with its own Python.
    5. The icon (see [The icons](#icons)).
    6. NanoApp starts.

    `NANOAPP_NO_SHORTCUTS=1` skips the icon and `NANOAPP_NO_START=1` skips the start, for installing on many computers. `UV` names
    the uv to use.

## An installer to double-click {#installer}

The [release page](https://github.com/kodai2199/nanoapp/releases/latest) has one file per system. Each does what the line does,
for the release it comes from.

| System | File |
|---|---|
| Windows | `NanoApp-Setup.exe` |
| macOS | `Install-NanoApp-macos.zip`: unzip it, then open `Install NanoApp.command` |
| Linux | `install-nanoapp.sh`: run it from the file manager, or with `sh install-nanoapp.sh` |

The files are not signed: see [The first start](#warnings).

## A zip to unpack anywhere {#zip}

The release page also has a zip per system: `NanoApp-<version>-windows.zip`, `-macos.zip` and `-linux.zip`. Unzip it anywhere (a
USB stick, a folder where nothing can be installed) and start:

- Windows: `NanoApp.exe`.
- macOS: `NanoApp.command`.
- Linux: `nanoapp`.

The zip carries its own Python, NanoApp, uv and the plugins that ship with the app, already prepared, so it runs offline. It
makes no icon (**Make the icons**{.ui} in [Doctor](settings.md#doctor) says so) and keeps its settings in the usual place, not in
the zip. A new version is a new zip: the update line links to the download. A plugin added from Git still needs Git and a network.

## An AppImage, on Linux {#appimage}

`NanoApp-<version>-x86_64.AppImage` on the release page is the Linux zip in one file. Make it executable
(`chmod +x NanoApp-*-x86_64.AppImage`, or **Properties**, **Allow executing program** in the file manager) and run it.

It needs no installation rights and no network at first start. It mounts itself through FUSE; without FUSE, run
`./NanoApp-<version>-x86_64.AppImage --appimage-extract-and-run`.

It behaves like the zip: a new version is a new file, and a plugin added later gets its environment in
`~/.local/share/nanoapp/envs`. Unlike the zip, it can make icons (see [The icons](#icons)). Instrument drivers (VISA, GPIB) come
from the computer, as with the zip.

## winget, Homebrew and AUR {#managers}

A package manager installs the same release as the zip.

| System | Command |
|---|---|
| Windows | `winget install kodai2199.NanoApp` |
| macOS | `brew install kodai2199/nanoapp/nanoapp`, then `nanoapp --shortcuts` for the icon |
| Arch Linux | the AUR package `nanoapp-bin`, with the AUR helper |

## The nanoapp command {#command}

NanoApp has a command for the terminal: `nanoapp new`, `nanoapp run`, `nanoapp plugins` and others;
`nanoapp --help` lists them. No window opens. How you type it depends on the install:

| Installed with | Type |
|---|---|
| install line, installer, Homebrew, AUR | `nanoapp`, in a new terminal |
| winget | in PowerShell, `& "$(Split-Path (Get-Command NanoApp).Source)\python\Scripts\nanoapp.exe"` |
| zip on Windows | `.\python\Scripts\nanoapp.exe`, in the unzipped folder, or its full path |
| zip on macOS | `./NanoApp.command`, in the unzipped folder, or its full path |
| zip on Linux | `./nanoapp`, in the unzipped folder, or its full path |
| AppImage | `./NanoApp-<version>-x86_64.AppImage` |

On Windows `NanoApp.exe` is the program with the window: in a terminal it prints nothing, so do not use it
for commands.

## The first start {#warnings}

The installers and zips are not signed, so the system asks once.

- **Windows.** The blue window says **Windows protected your PC**. Press **More info**, then **Run anyway**.
- **macOS.** Right-click the file (or hold <kbd>Ctrl</kbd> and click), choose **Open** and confirm. Homebrew installs are exempt.
- **Linux.** Most systems ask nothing. If the file does not run, make it executable (`chmod +x install-nanoapp.sh`) or run it
  with `sh`. The AppImage needs `chmod +x` as well.

## The icons {#icons}

The install line makes the icon. To make it again, or after any other install:

- run `nanoapp --shortcuts` in a terminal, or
- open [Settings](settings.md#settings), choose **Health**{.ui} and press **Make the icons**{.ui} (see [Health](settings.md#health)).

The icon starts NanoApp without a console window. `nanoapp --shortcuts remove` takes the icons away.

??? note "Details: where the icons go on each system"
    - Windows: a Start-menu entry and a desktop icon.
    - macOS: an app in `~/Applications`.
    - Linux: an entry in the applications menu.

    The AppImage writes its own menu entry with `<the AppImage> --shortcuts`; it points at that file, so moving or renaming
    the file breaks the icon: make the icons again.

## Update {#updating}

NanoApp asks GitHub once a day whether a newer release is out. If so, a quiet line on the start screen says **NanoApp 0.8.0 is out.
You have 0.7.0.**, with **Update**{.ui}, **What is new**{.ui} and a cross that hides the line until the next version.

What the line offers depends on the install:

| Installed with | The start screen offers |
|---|---|
| install line, installer | **Update**{.ui}: closes, installs, restarts |
| zip, AppImage | **Download**{.ui}: the release page |
| winget, Homebrew, AUR | the command, ready to copy |

A failed update puts the old version back; **Show the log**{.ui} says why. The install line always repairs. The check can be
turned off in [Settings, Updates](settings.md#updates), where **Update to 0.8.0** does the same as the button. **Help**{.ui}
shows the version in use.

??? note "Details: when Update is off, and what it closes"
    **Update**{.ui} is off while a run is going or entries wait in the queue, since restarting would end them. Otherwise NanoApp
    asks the usual leaving question, closes, installs the new version and starts again.

## Uninstall {#uninstall}

```sh
nanoapp --shortcuts remove
uv tool uninstall nanoapp
```

The first command removes the icons, the second the app. The [data folder](settings.md#data-folder) is never touched: users,
projects and runs stay where they are.

??? note "Details: uninstalling each method"
    - Install line, installer: the two commands above.
    - Zip: delete the folder.
    - AppImage: run `<the AppImage> --shortcuts remove` if icons were made, then delete the file.
    - winget: `winget uninstall kodai2199.NanoApp`.
    - Homebrew: `brew uninstall nanoapp`.
    - AUR: `pacman -R nanoapp-bin`.
