"""Nothing the app ships is left unused (M4.1, L13): components, tokens, icons and bridge members.

A thing counts as used when something outside its own definition, the gallery (`Dev/`) and the tests names
it: a screen, another component that is itself used, the Python of the app. The short allow-lists give the
reason for each thing kept without a user; an entry that has gained a user fails, so the list stays honest.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src" / "nanoapp"
QML = SRC / "qml" / "NanoApp"
CONTROLS = QML / "Controls"

# Allow-lists: name -> why it stays without a user.
COMPONENTS: dict[str, str] = {
    "AppProgress": "used by the run screens (M6 step 8 and 9)",
    "AppQueueRow": "used by the run screens (M6 step 8 and 9)",
}
TOKENS: dict[str, str] = {}
ICONS: dict[str, str] = {}
MEMBERS: dict[str, str] = {
    "PlotFeed.count": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.drawn": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.pending": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.worstMs": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.dropped": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.xRange": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.yRange": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.xTitle": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.yTitle": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.xTicks": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.yTicks": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.marks": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.xName": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.xUnit": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.yName": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.yUnit": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.logY": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.clear": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.autoXRange": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.flush": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.append": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.attach": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.setWidth": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.setXRange": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.reading": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
    "PlotFeed.nearestIndex": "PlotFeed is made in QML by the run screen (M6 step 8); its members are read by AppPlot and the run bridge",
}

for _member in ("exportCsv", "exportPng"):
    MEMBERS[f"Settings.{_member}"] = (
        "the settings screen reads the export switches (M6 step 9)"
    )

for _member in (
    "waiting on position total held holdAfter add addSeries seriesPreview "
    "move remove edit clear run setHoldAfter proceed"
).split():
    MEMBERS[f"Queue.{_member}"] = (
        "the queue card and the experiment page use the queue (step 9)"
    )

for _member in ("lastUsed pluginFolders reload open prepare cancelPrepare").split():
    MEMBERS[f"Experiments.{_member}"] = (
        "the experiments screen and page use it (step 9)"
    )

for _member in (
    "experiment values problems name sample notes folderName canStart blocker unavailable locked state "
    "busy runTitle runName points doneCount total progress elapsed remaining result "
    "awakeProblem noLimits simulated usedRoles plots plot leaving leaveFacts leaveCanForce "
    "leaveReason log ended defaults start runAgain leaveStay leaveConfirm leaveAnyway pause "
    "resume stop showFolder copyDetails setValue setName setSample setNotes useValues setPlot "
    "export"
).split():
    MEMBERS[f"Run.{_member}"] = (
        "the experiment page and the leaving question use it (step 9)"
    )


def words(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))


def app_qml() -> dict[Path, str]:
    """Every QML file of the app except the gallery."""
    return {
        path: path.read_text(encoding="utf-8")
        for path in sorted(QML.rglob("*.qml"))
        if "Dev" not in path.relative_to(QML).parts
    }


def app_python() -> dict[Path, str]:
    return {
        path: path.read_text(encoding="utf-8")
        for path in sorted(SRC.rglob("*.py"))
        if path.name != "shots.py"
    }


def qmldir_components() -> list[str]:
    names = []
    for line in (CONTROLS / "qmldir").read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] != "module":
            names.append(
                parts[1] if parts[0] in ("singleton", "internal") else parts[0]
            )
    return names


def used_components() -> set[str]:
    """The components reachable from the screens: a component only an unused one names is unused."""
    files = app_qml()
    names = set(qmldir_components())
    texts = {path.stem: text for path, text in files.items() if path.parent == CONTROLS}
    screens = " ".join(
        text for path, text in files.items() if path.parent.name == "Screens"
    )
    python = " ".join(app_python().values())
    found = (words(screens) | words(python)) & names
    queue = list(found)
    while queue:
        for name in words(texts.get(queue.pop(), "")) & names:
            if name not in found:
                found.add(name)
                queue.append(name)
    return found


def test_every_component_of_the_controls_is_used() -> None:
    unused = sorted(set(qmldir_components()) - used_components() - COMPONENTS.keys())
    assert unused == [], f"components nothing uses: {unused}"
    stale = sorted(COMPONENTS.keys() & used_components())
    assert stale == [], f"allow-listed components that are used now: {stale}"


def test_every_component_file_is_in_the_qmldir() -> None:
    files = {path.stem for path in CONTROLS.glob("*.qml")}
    assert files == set(qmldir_components())


def theme_tokens() -> dict[str, str]:
    """token name -> the line that defines it."""
    found = {}
    for line in (QML / "Theme" / "Theme.qml").read_text().splitlines():
        match = re.match(r"\s*(?:readonly )?property \w+ (\w+):", line)
        if match:
            found[match.group(1)] = line
    return found


def test_every_token_of_the_theme_is_read_somewhere() -> None:
    tokens = theme_tokens()
    texts = [text for path, text in app_qml().items() if path.name != "Theme.qml"]
    reads = set()
    for text in texts:
        reads |= set(re.findall(r"Theme\.(\w+)", text))
    # A token another token is made of (inside the theme, on another line).
    inner = {
        name
        for name, line in tokens.items()
        for other, other_line in tokens.items()
        if other != name and name in words(other_line.split(":", 1)[1])
    }
    unused = sorted(set(tokens) - reads - inner - TOKENS.keys())
    assert unused == [], f"tokens no QML reads: {unused}"
    stale = sorted(TOKENS.keys() & (reads | inner))
    assert stale == [], f"allow-listed tokens that are read now: {stale}"


def test_every_icon_file_is_named_by_some_qml_or_python() -> None:
    texts = list(app_qml().values()) + [
        text for path, text in app_python().items() if path.name != "icons.py"
    ]
    quoted = set()
    for text in texts:
        quoted |= set(re.findall(r"""["']([a-z0-9-]+)["']""", text))
    names = {path.stem for path in (SRC / "icons").glob("*.svg")}
    unused = sorted(names - quoted - ICONS.keys())
    assert unused == [], f"icon files no QML names: {unused}"
    stale = sorted(ICONS.keys() & quoted)
    assert stale == [], f"allow-listed icons that are named now: {stale}"


def bridge_members() -> list[tuple[str, str, str]]:
    """(singleton, kind, name) of every exported bridge, from the generated types; base members are on each."""
    text = (QML / "Bridge" / "bridge.qmltypes").read_text()
    blocks = re.split(r"(?m)^\s*Component \{$", text)[1:]
    parsed = {}
    for block in blocks:
        name = re.search(r'name: "(\w+)"', block).group(1)
        base = re.search(r'prototype: "(\w+)"', block)
        members = []
        for kind in ("Property", "Signal", "Method"):
            members += [
                (kind, found)
                for found in re.findall(rf'^\s*{kind} \{{ name: "(\w+)"', block, re.M)
                + re.findall(rf'^\s*{kind} \{{\n\s*name: "(\w+)"', block, re.M)
            ]
        notifiers = set(re.findall(r'notify: "(\w+)"', block))
        parsed[name] = (base.group(1) if base else "", members, notifiers)
    found = []
    for name, (base, members, notifiers) in parsed.items():
        if name == "Bridge":
            continue
        inherited = parsed.get(base, ("", [], set()))[1]
        for kind, member in members + inherited:
            if kind == "Signal" and member in notifiers:
                continue  # read through its property
            found.append((name, kind, member))
    return found


def python_calls(singleton: str, member: str) -> bool:
    """A Python file of the app, other than the bridge's own module, calls `member` on that bridge."""
    own = f"{singleton.lower()}.py"
    pattern = re.compile(rf"\b_?{singleton.lower()}\.{member}\b")
    return any(
        pattern.search(text)
        for path, text in app_python().items()
        if not (path.name == own and path.parent.name == "bridges")
    )


def test_every_bridge_member_has_a_caller() -> None:
    """Used means QML reads `<Bridge>.<member>` (or handles the signal), or other Python calls it on the bridge."""
    qml = "\n".join(app_qml().values())
    unused, stale = [], []
    for singleton, kind, member in bridge_members():
        key = f"{singleton}.{member}"
        if kind == "Signal":
            handler = "on" + member[0].upper() + member[1:]
            used = re.search(rf"\b{handler}\b", qml) is not None or python_calls(
                singleton, f"{member}\\.connect"
            )
        else:
            used = re.search(
                rf"\b{singleton}\.{member}\b", qml
            ) is not None or python_calls(singleton, member)
        if not used and key not in MEMBERS:
            unused.append(key)
        if used and key in MEMBERS:
            stale.append(key)
    assert unused == [], f"bridge members nothing calls: {unused}"
    assert stale == [], f"allow-listed members called now: {stale}"
