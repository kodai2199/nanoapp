# Install and update

NanoApp installs with one line, or with a file you double-click, or from a zip you unpack anywhere (on Linux, also an AppImage). Pick the way that suits the
computer. None of them needs administrator rights, and none changes anything outside your own folders.

## One line {#one-line}

Open a terminal and paste the line for your system.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

macOS and Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

The line does five things, and prints a line for each one:

1. Installs **uv** in your folders if the computer has none (uv's own installer; it needs no administrator rights).
2. Chooses the version: the newest release, never the work in progress.
3. Installs NanoApp with its own Python. You do not need Python on the computer.
4. Makes the icon (see [The icons](#icons)).
5. Starts NanoApp.

If a step fails, the line says which step, why, and the line to run again. Running the same line a second time repairs a
broken install, and updates an old one to the newest release.

To install another version, name it first. Windows: `$env:NANOAPP_VERSION = "0.7.0"` and then the line. macOS and Linux:
`NANOAPP_VERSION=0.7.0` in front of `sh`, as in `curl -LsSf <address> | NANOAPP_VERSION=0.7.0 sh`.

## An installer you double-click {#installer}

If you would rather not paste a line, the [release page](https://github.com/kodai2199/nanoapp/releases/latest) has one file for
each system. Each one does the same as the line, for the release it comes from.

| System | File |
|---|---|
| Windows | `NanoApp-Setup.exe` |
| macOS | `Install-NanoApp-macos.zip`: unzip it, then open `Install NanoApp.command` |
| Linux | `install-nanoapp.sh`: run it from your file manager, or with `sh install-nanoapp.sh` |

These files are not signed, so the system asks you once to confirm that you trust them (see [The warnings](#warnings)).

## A zip, to unpack anywhere {#zip}

The release page also has a zip for each system: `NanoApp-<version>-windows.zip`, `-macos.zip` and `-linux.zip`. Unzip it
anywhere (a USB stick, a folder where you cannot install anything) and start it:

- Windows: `NanoApp.exe`.
- macOS: `NanoApp.command`.
- Linux: `nanoapp`.

The zip carries its own Python, NanoApp, uv and the plugins that ship with the app, already prepared, so it runs with no
network. It makes no icon (**Make the icons**{.ui} in [Doctor](settings.md#doctor) says so), and it keeps your settings in the
usual place, not in the zip. A new version is a new zip: the update line on the start screen points to the download instead of
updating in place. A plugin you add from Git still needs Git and the network.

## An AppImage, for Linux {#appimage}

The release page has one more file for Linux: `NanoApp-<version>-x86_64.AppImage`. It is the Linux zip packed as a single file.
Download it, make it executable (`chmod +x NanoApp-*-x86_64.AppImage`, or **Properties**, then **Allow executing as program** in
the file manager) and double-click it or run it.

It needs no installation rights and no network on the first start: Python, NanoApp and the environments of the plugins that ship
with the app are inside. It mounts itself with FUSE, which most desktops have. Without FUSE, run
`./NanoApp-<version>-x86_64.AppImage --appimage-extract-and-run`.

It behaves like the zip: a new version is a new file, taken from the release page (the update line links there), and a plugin
you add later gets its environment in `~/.local/share/nanoapp/envs`. Unlike the zip, it can make icons (see [The icons](#icons)).
The instrument drivers (VISA, GPIB) come from the computer, as with the zip.

## winget, Homebrew and the AUR {#managers}

If you use a package manager, it installs the same release as the zip:

| System | Command |
|---|---|
| Windows | `winget install kodai2199.NanoApp` |
| macOS | `brew install kodai2199/nanoapp/nanoapp`, then `nanoapp --shortcuts` for the icon |
| Arch Linux | the AUR package `nanoapp-bin`, with your AUR helper |

On Windows, winget takes each new version after Microsoft's review, usually within a few days. On macOS, a Homebrew install is not
quarantined, so macOS does not warn.

## The warnings {#warnings}

The installers and the zips are not signed, so your system may stop you the first time. This is expected, and it happens once.

- **Windows.** A blue window says **Windows protected your PC**. Press **More info**, then **Run anyway**.
- **macOS.** A file you downloaded does not open with a double-click. Right-click it (or hold <kbd>Ctrl</kbd> and click), choose
  **Open**, and confirm in the window that appears.
- **Linux.** Most systems ask nothing. If the file does not run, make it executable (`chmod +x install-nanoapp.sh`) or run it with `sh`.
  The AppImage needs `chmod +x` as well.

## The icons {#icons}

The install line makes the icon for you. To make it again, or if you installed with `winget`, `brew` or another way:

- Run `nanoapp --shortcuts` in a terminal, or
- open [Settings](settings.md#settings), choose **Doctor**{.ui} and press **Make the icons**{.ui} (see [Doctor](settings.md#doctor)).

The icon is a Start-menu entry and a desktop icon on Windows, an app in `~/Applications` on macOS, and an entry in the applications
menu on Linux. It starts NanoApp without a console window. `nanoapp --shortcuts remove` takes the icons away.

The AppImage makes its icon too: `<the AppImage> --shortcuts` writes a menu entry that starts that .AppImage file. If you move or
rename the file, the icon breaks: make the icons again.

## Update {#updating}

Once a day NanoApp asks GitHub whether a newer release is out. If it is, a quiet line on the start screen says
**NanoApp 0.8.0 is out. You have 0.7.0.** (the numbers are the versions), with **Update**{.ui}, **What is new**{.ui} and a cross
that hides the line until the next version.

Press **Update**{.ui}. It is off while a run is going or entries wait in the queue, because the update would end them. Otherwise
NanoApp asks the usual leaving question, closes, installs the new version and starts it again. **Update to 0.8.0** in [Settings, Updates](settings.md#updates) does the same.

What the line shows depends on how you installed:

- Installed with the line or an installer: **Update**{.ui}, as above.
- Installed from a zip, or as an AppImage: **Download**{.ui}, which opens the release page. Unzip the new zip, or download the
  new AppImage, and use it from then on.
- Installed with a package manager: the command to run (`winget upgrade kodai2199.NanoApp`, `brew upgrade nanoapp`, or your AUR helper on
  `nanoapp-bin`), in a box you can copy.

If an update fails, NanoApp puts the old version back and says so; **Show the log**{.ui} opens what happened. The same install
line always repairs.

The check can be turned off in [Settings, Updates](settings.md#updates). **Help**{.ui} always shows the version you have.

## Uninstall {#uninstall}

Two commands, in a terminal:

```sh
nanoapp --shortcuts remove
uv tool uninstall nanoapp
```

The first removes the icons; the second removes the app. For a zip, delete the folder; for an AppImage, delete the file (and run `<the AppImage> --shortcuts remove` first if you made icons); for a package manager, use its own
uninstall (`winget uninstall kodai2199.NanoApp`, `brew uninstall nanoapp`, `pacman -R nanoapp-bin`).

Your [data folder](settings.md#data-folder) is never touched: users, projects and runs stay where they are.
