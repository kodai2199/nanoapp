"""Build and check the guide: Markdown under `guide/`, one Zensical site per language.

    uv run python scripts/guide.py build [--out DIR]       # both languages into DIR (default src/nanoapp/guide/)
    uv run python scripts/guide.py check                   # build to a temp folder, run every check; exit 1 on a problem
    uv run python scripts/guide.py pages --out DIR         # the site for GitHub Pages: master and every release tag
    uv run python scripts/guide.py pictures [--only NAME ...] [--check]  # remake pictures from guide/pictures.toml
    uv run python scripts/guide.py serve [--lang en]       # preview one language while writing

Each language is staged first (its Markdown, `guide/assets/` and its own pictures copied into one folder), because
a page cannot reach outside its docs folder. Zensical is a dev dependency: the app shows the built pages without it.
Checks (G2, G3, G1, G5 of the M6.2 spec) are functions returning a list of problems, empty when all is well.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import tomllib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

REPO = Path(__file__).resolve().parent.parent
GUIDE = REPO / "guide"
I18N = REPO / "src" / "nanoapp" / "i18n"
DEFAULT_OUT = REPO / "src" / "nanoapp" / "guide"
# The example plugins (the core package carries them); the author pages include their files.
EXAMPLES = REPO / "packages" / "nanoapp-core" / "src" / "nanoapp_core" / "examples"
SDK_PROJECT = REPO / "packages" / "nanoapp-sdk" / "pyproject.toml"
# The app's own mark and typefaces, staged into every language's assets so the guide looks like the app.
BRAND_FILES = {
    "assets/brand/mark.svg": REPO / "src" / "nanoapp" / "brand" / "mark.svg",
    **{
        f"assets/fonts/{name}": REPO / "src" / "nanoapp" / "fonts" / name
        for name in (
            "Inter-Regular.ttf",
            "Inter-Medium.ttf",
            "Inter-SemiBold.ttf",
            "LICENSE.txt",
            "SpaceGrotesk-Variable.ttf",
            "SpaceGrotesk-OFL.txt",
        )
    },
}
LANGUAGES = ("en", "it")
SOURCE_LANGUAGE = "en"
# Pages: the working tree is "master"; each tag `vX.Y.Z` is the version `X.Y.Z`; `latest` is the newest release.
DEVELOPMENT = "master"
LATEST = "latest"
RELEASE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
# what a staged config needs for the header's language switch and version selector (the mike protocol)
ALTERNATE_TABLES = """
[[project.extra.alternate]]
name = "English"
link = "../en/index.html"
lang = "en"

[[project.extra.alternate]]
name = "Italiano"
link = "../it/index.html"
lang = "it"
"""
VERSION_TABLE = """
[project.extra.version]
provider = "mike"
default = "latest"
"""

HEADING = re.compile(r"^(#{2,3})[ \t]+(.*?)[ \t]*$")
HEADING_ID = re.compile(r"\{#([A-Za-z0-9_-]+)\}$")
# `**Name**{.ui}`, also `{ .ui }` and `{: .ui}`; UI_ANY finds every attribute list that mentions `.ui`
UI_NAME = re.compile(r"\*\*([^*\n]+)\*\*\{:?\s*\.ui\s*\}")
UI_ANY = re.compile(r"\{[^}\n]*\.ui\b[^}\n]*\}")
CODE = re.compile(r"^(```|~~~).*?^\1[^\n]*$|`[^`\n]*`", re.S | re.M)
# a network address in CSS (`url(...)`, `@import`) or in a script's text
# the language switch in a built page's header, and the head links the theme's script reads
LANGUAGE_LINK = re.compile(r'(<a href=")[^"]*(" hreflang="(\w+)")')
HEAD_ALTERNATE = re.compile(
    r'[ \t]*<link rel="alternate" href="[^"]*" hreflang="\w+">\n?'
)
CSS_REMOTE = re.compile(
    r"""(?:url\(\s*|@import\s+(?:url\(\s*)?)["']?\s*((?:https?:)?//[^\s"')]+)""", re.I
)

INDEX_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="0; url=en/index.html">
<title>NanoApp guide</title>
</head>
<body>
<p><a href="en/index.html">English</a> | <a href="it/index.html">Italiano</a></p>
</body>
</html>
"""
# on Pages the front page goes to the newest release
PAGES_INDEX_PAGE = INDEX_PAGE.replace("en/index.html", "en/latest/index.html").replace(
    "it/index.html", "it/latest/index.html"
)


class GuideError(Exception):
    """A build or picture step that cannot go on."""


# staging and building


def run_tool(
    command: list[str],
    cwd: Path | None = None,
    timeout: int = 300,
    what: str = "the tool",
) -> str:
    """Run `command`; its output (decoded as UTF-8, bad bytes replaced) on success, a GuideError otherwise."""
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise GuideError(f"{what} could not run: {error}") from error
    output = (done.stdout + done.stderr).strip()
    if done.returncode != 0:
        raise GuideError(f"{what} failed:\n{output}")
    return output


def doc_files(lang: str, guide_dir: Path = GUIDE) -> dict[str, Path]:
    """What a staged `docs/` holds: path inside it -> source file. The language's pages, the shared assets, its pictures, the app's mark and fonts."""
    if not (guide_dir / lang).is_dir():
        raise GuideError(f"no sources for {lang}: {guide_dir / lang} is missing")
    files = {
        p.relative_to(guide_dir / lang).as_posix(): p
        for p in (guide_dir / lang).rglob("*")
    }
    assets = guide_dir / "assets"
    for path in assets.rglob("*"):
        parts = path.relative_to(assets).parts
        if parts[0] == "pictures":
            if parts[1:2] == (lang,) and len(parts) > 2:
                files["assets/pictures/" + "/".join(parts[2:])] = path
        else:
            files["assets/" + "/".join(parts)] = path
    files.update(BRAND_FILES)
    return {name: path for name, path in files.items() if path.is_file()}


def sync_docs(lang: str, docs: Path, guide_dir: Path = GUIDE) -> None:
    """Make `docs/` hold exactly `doc_files`: copy what is new or changed, remove what the sources no longer have."""
    wanted = doc_files(lang, guide_dir)
    for name, source in wanted.items():
        target = docs / name
        if not target.is_file() or target.read_bytes() != source.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    for path in sorted(docs.rglob("*"), reverse=True):
        if path.is_file() and path.relative_to(docs).as_posix() not in wanted:
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def with_selectors(config: str) -> str:
    """`config` with the language switch and the version selector tables it lacks appended.

    A config from an old tag may predate them; a string append is enough, as both are tables of their own.
    """
    try:
        extra = tomllib.loads(config).get("project", {}).get("extra", {})
        if "alternate" not in extra:
            config += "\n" + ALTERNATE_TABLES
        if "version" not in extra:
            config += "\n" + VERSION_TABLE
        tomllib.loads(config)
    except tomllib.TOMLDecodeError as error:
        raise GuideError(
            f"the guide's config cannot take the selectors: {error}"
        ) from error
    return config


def stage(
    lang: str,
    dest: Path,
    guide_dir: Path = GUIDE,
    repo: Path = REPO,
    selectors: bool = False,
) -> Path:
    """Copy `lang`'s sources, the shared assets and its pictures into `dest/docs`; the config goes beside it."""
    sync_docs(lang, dest / "docs", guide_dir)
    config = (guide_dir / f"zensical-{lang}.toml").read_text(encoding="utf-8")
    if selectors:
        config = with_selectors(config)
    (dest / "zensical.toml").write_text(
        config.replace("@REPO@", repo.as_posix()), encoding="utf-8", newline="\n"
    )
    return dest


def zensical(stage_dir: Path, command: str, *args: str) -> list[str]:
    """Command line for `python -m zensical <command>` inside the staged folder."""
    return [
        sys.executable,
        "-m",
        "zensical",
        command,
        "-f",
        str(stage_dir / "zensical.toml"),
        *args,
    ]


def build_language(
    lang: str,
    out: Path,
    guide_dir: Path = GUIDE,
    repo: Path = REPO,
    selectors: bool = False,
) -> None:
    """Build one language into `out/<lang>/`; `selectors` makes sure the config has the language and version tables."""
    with tempfile.TemporaryDirectory(prefix=f"nanoapp-guide-{lang}-") as temp:
        staged = stage(lang, Path(temp) / "stage", guide_dir, repo, selectors)
        run_tool(
            zensical(staged, "build"), cwd=staged, what=f"zensical on the {lang} guide"
        )
        target = out / lang
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(staged / "site", target)


def link_languages(out: Path, version: str | None = None) -> None:
    """Point each page's language switch at the same page in the other language, or at its front page.

    With a `version`, the pages are those of `out/<lang>/<version>/` and the links stay inside that version.

    The config's `extra.alternate` links are one address for every page. Here each becomes a relative link,
    which works from disk and on the web alike. The head's `<link rel="alternate">` lines go: the theme's
    script would read them and, finding an empty sitemap, send every switch to the front page.
    """

    def root(lang: str) -> Path:
        return out / lang / version if version else out / lang

    for lang in LANGUAGES:
        for page in sorted(root(lang).rglob("*.html")):
            inside = page.relative_to(root(lang))

            def target(match: re.Match[str]) -> str:
                to = root(match.group(3))
                there = to / inside if (to / inside).is_file() else to / "index.html"
                return (
                    match.group(1)
                    + Path(os.path.relpath(there, page.parent)).as_posix()
                    + match.group(2)
                )

            text = page.read_text(encoding="utf-8")
            linked = HEAD_ALTERNATE.sub("", LANGUAGE_LINK.sub(target, text))
            if linked != text:
                page.write_text(linked, encoding="utf-8", newline="\n")


def build(out: Path = DEFAULT_OUT, guide_dir: Path = GUIDE, repo: Path = REPO) -> None:
    """Build every language into `out`, with the `index.html` that sends to the English one."""
    out.mkdir(parents=True, exist_ok=True)
    for lang in LANGUAGES:
        build_language(lang, out, guide_dir, repo)
    link_languages(out)
    (out / "index.html").write_text(INDEX_PAGE, encoding="utf-8", newline="\n")


# Pages: master and every release, one folder each

# `<lang>/<version>/` holds a version's pages and `<lang>/versions.json` lists them, which is what the theme's
# selector (the mike protocol) reads: it fetches `../versions.json` from the version's folder and links `../<version>/`.


def version_key(version: str) -> tuple[int, ...]:
    """`1.2.3` as `(1, 2, 3)`, so versions sort as numbers; `ValueError` for anything else."""
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isascii() and p.isdigit() for p in parts):
        raise ValueError(f"not a release version: {version!r}")
    return tuple(int(p) for p in parts)


def release_tags(repo: Path = REPO) -> dict[str, str]:
    """Version -> tag for every tag `vX.Y.Z` of `repo`, the newest first."""
    listed = run_tool(
        ["git", "tag", "--list", "v*"], cwd=repo, what="git tag"
    ).splitlines()
    found = {
        tag[1:]: tag
        for tag in (line.strip() for line in listed)
        if RELEASE_TAG.match(tag)
    }
    return {v: found[v] for v in sorted(found, key=version_key, reverse=True)}


def export_tag(tag: str, dest: Path, repo: Path = REPO) -> Path:
    """Extract the files of `tag` into the new folder `dest`: the sources that tag's guide was written against."""
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="nanoapp-guide-tar-") as temp:
        archive = Path(temp) / "tag.tar"
        run_tool(
            ["git", "archive", "--format=tar", "-o", str(archive), tag],
            cwd=repo,
            what=f"git archive {tag}",
        )
        with tarfile.open(archive) as tar:
            tar.extractall(dest, filter="data")
    return dest


def versions_listing(versions: list[str], development: bool) -> list[dict[str, object]]:
    """The `versions.json` entries: releases newest first, then master; `latest` goes to the newest release, or master."""
    entries: list[dict[str, object]] = [
        {"version": v, "title": v, "aliases": [LATEST] if i == 0 else []}
        for i, v in enumerate(versions)
    ]
    if development:
        entries.append(
            {
                "version": DEVELOPMENT,
                "title": DEVELOPMENT,
                "aliases": [] if versions else [LATEST],
            }
        )
    return entries


def publish(built: dict[str, Path], out: Path) -> None:
    """Lay built trees (version -> a folder holding `en/` and `it/`) out as `out/<lang>/<version>/` for Pages.

    Adds each language's `versions.json`, a `latest` copy of the newest release (master while there is none),
    language switches that stay inside a version, and the `index.html` that sends to `en/latest/`.
    """
    releases = sorted(
        (v for v in built if v != DEVELOPMENT), key=version_key, reverse=True
    )
    if not releases and DEVELOPMENT not in built:
        raise GuideError("no version to publish")
    latest = releases[0] if releases else DEVELOPMENT
    listing = json.dumps(
        versions_listing(releases, DEVELOPMENT in built), indent=2, ensure_ascii=False
    )
    shown = [*releases, *([DEVELOPMENT] if DEVELOPMENT in built else [])]
    out.mkdir(parents=True, exist_ok=True)
    for lang in LANGUAGES:
        shutil.rmtree(out / lang, ignore_errors=True)
        for version in shown:
            shutil.copytree(built[version] / lang, out / lang / version)
        shutil.copytree(built[latest] / lang, out / lang / LATEST)
        (out / lang / "versions.json").write_text(
            listing + "\n", encoding="utf-8", newline="\n"
        )
    for version in [*shown, LATEST]:
        link_languages(out, version)
    (out / "index.html").write_text(PAGES_INDEX_PAGE, encoding="utf-8", newline="\n")


def pages(out: Path, guide_dir: Path = GUIDE, repo: Path = REPO) -> None:
    """Build the site for Pages into `out`: the working tree as master, each release tag from its own sources."""
    with tempfile.TemporaryDirectory(prefix="nanoapp-guide-pages-") as temp:
        work = Path(temp)
        built: dict[str, Path] = {}
        for version, tag in release_tags(repo).items():
            export = export_tag(tag, work / "src" / version, repo)
            if not (export / "guide" / SOURCE_LANGUAGE).is_dir():
                print(f"{tag} has no guide: left out", file=sys.stderr)
                continue
            built[version] = work / "built" / version
            for lang in LANGUAGES:
                build_language(
                    lang, built[version], export / "guide", export, selectors=True
                )
        built[DEVELOPMENT] = work / "built" / DEVELOPMENT
        for lang in LANGUAGES:
            build_language(lang, built[DEVELOPMENT], guide_dir, repo, selectors=True)
        publish(built, out)


# the checks


def _headings(page: Path) -> list[tuple[str, str]]:
    """The (text, id or "") of every h2 and h3 of a Markdown page, code blocks skipped."""
    found: list[tuple[str, str]] = []
    fence = ""
    for line in page.read_text(encoding="utf-8").splitlines():
        marker = line.lstrip()[:3]
        if marker in ("```", "~~~"):
            fence = "" if fence == marker else (fence or marker)
            continue
        match = None if fence else HEADING.match(line)
        if match:
            text = match.group(2)
            ident = HEADING_ID.search(text)
            found.append(
                (HEADING_ID.sub("", text).strip(), ident.group(1) if ident else "")
            )
    return found


def check_sources(guide_dir: Path = GUIDE) -> list[str]:
    """G2: the same pages in every language, every h2 and h3 with an explicit id, the same ids per page."""
    problems: list[str] = []
    pages: dict[str, dict[str, Path]] = {}
    for lang in LANGUAGES:
        root = guide_dir / lang
        if not root.is_dir():
            problems.append(f"{lang}: the folder {root} is missing")
            continue
        pages[lang] = {
            p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*.md"))
        }
    every = sorted({name for found in pages.values() for name in found})
    for name in every:
        for lang, found in pages.items():
            if name not in found:
                problems.append(f"{lang}/{name}: page missing in {lang}")
        ids: dict[str, set[str]] = {}
        for lang, found in pages.items():
            if name not in found:
                continue
            ids[lang] = set()
            for text, ident in _headings(found[name]):
                if ident in ids[lang]:
                    problems.append(f"{lang}/{name}: the id {ident!r} is used twice")
                elif ident:
                    ids[lang].add(ident)
                else:
                    problems.append(
                        f"{lang}/{name}: heading {text!r} has no explicit {{#id}}"
                    )
        if len(ids) == len(LANGUAGES) and len({frozenset(v) for v in ids.values()}) > 1:
            union = set().union(*ids.values())
            for lang, have in ids.items():
                lacking = sorted(union - have)
                if lacking:
                    problems.append(
                        f"{lang}/{name}: ids missing compared to the other language: {', '.join(lacking)}"
                    )
    return problems


def _nav_files(entries: object) -> list[str]:
    """The page paths of a Zensical `nav`, in order, whatever the nesting."""
    if isinstance(entries, str):
        return [entries]
    if isinstance(entries, dict):
        return [name for value in entries.values() for name in _nav_files(value)]
    if isinstance(entries, list):
        return [name for entry in entries for name in _nav_files(entry)]
    return []


def check_nav(guide_dir: Path = GUIDE) -> list[str]:
    """G2: the two configs list the same pages in the same order, each page exists, none is left out."""
    problems: list[str] = []
    navs: dict[str, list[str]] = {}
    for lang in LANGUAGES:
        config = guide_dir / f"zensical-{lang}.toml"
        try:
            nav = tomllib.loads(config.read_text(encoding="utf-8"))["project"]["nav"]
        except (OSError, KeyError, tomllib.TOMLDecodeError) as error:
            problems.append(f"{config.name}: no readable [project] nav ({error!r})")
            continue
        navs[lang] = _nav_files(nav)
        root = guide_dir / lang
        for name in navs[lang]:
            if not (root / name).is_file():
                problems.append(
                    f"{config.name}: {name} is in the nav but {lang}/{name} does not exist"
                )
        for page in sorted(root.rglob("*.md")):
            if page.relative_to(root).as_posix() not in navs[lang]:
                problems.append(
                    f"{lang}/{page.relative_to(root).as_posix()}: page is not in the nav of {config.name}"
                )
    if len(navs) == len(LANGUAGES) and navs["en"] != navs["it"]:
        problems.append(
            "zensical-it.toml: the nav differs from zensical-en.toml (pages or order)"
        )
    return problems


class _Refs(HTMLParser):
    """The ids of a page and its references: (tag, attribute, value)."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.refs: list[tuple[str, str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value for name, value in attrs if value is not None}
        for name, value in values.items():
            if name == "id" or (tag == "a" and name == "name"):
                self.ids.add(value)
            elif name in ("href", "src", "poster") or (
                tag == "object" and name == "data"
            ):
                self.refs.append((tag, name, value))
            elif name == "srcset":
                for candidate in value.split(","):
                    if candidate.split():
                        self.refs.append((tag, name, candidate.split()[0]))
        if tag == "meta" and values.get("http-equiv", "").lower() == "refresh":
            target = re.search(
                r"url\s*=\s*['\"]?([^'\";]+)", values.get("content", ""), re.I
            )
            if target:
                self.refs.append((tag, "refresh", target.group(1).strip()))


def _parse(page: Path) -> _Refs:
    parser = _Refs()
    parser.feed(page.read_text(encoding="utf-8"))
    return parser


def _is_remote(value: str) -> bool:
    return value.lower().startswith(("http://", "https://", "//"))


def check_links(site: Path) -> list[str]:
    """G3: every local reference names a file of the site that exists and, with `#anchor`, an id in it."""
    problems: list[str] = []
    parsed: dict[Path, _Refs] = {}
    root = site.resolve()

    def refs(page: Path) -> _Refs:
        if page not in parsed:
            parsed[page] = _parse(page)
        return parsed[page]

    for page in sorted(site.rglob("*.html")):
        if page.name == "404.html":
            continue  # for a web server: its links start at the site root, and nobody opens it from disk
        shown = page.relative_to(site).as_posix()
        for tag, attribute, value in refs(page).refs:
            split = urlsplit(value)
            if _is_remote(value) or split.scheme:
                continue
            if split.path:
                target = (page.parent / unquote(split.path)).resolve()
                if target.is_dir():
                    target = target / "index.html"
            else:
                target = page.resolve()
            what = f"<{tag} {attribute}={value!r}>"
            if not target.is_relative_to(root):
                problems.append(f"{shown}: {what} leads outside the site")
            elif not target.is_file():
                problems.append(f"{shown}: {what} names a file that does not exist")
            elif split.fragment and target.suffix == ".html":
                if unquote(split.fragment) not in refs(target).ids:
                    problems.append(
                        f"{shown}: {what} names an anchor that does not exist"
                    )
    return problems


def check_offline(site: Path) -> list[str]:
    """G1: nothing is loaded from the network. Only a link (`<a href>`) may lead to an outside page.

    Every other reference (script, stylesheet, picture, srcset, poster, object, frame, redirect) and every
    `url(...)` or `@import` in a stylesheet or script must be local.
    """
    problems: list[str] = []
    for page in sorted(site.rglob("*.html")):
        shown = page.relative_to(site).as_posix()
        for tag, attribute, value in _parse(page).refs:
            if _is_remote(value) and (tag, attribute) != ("a", "href"):
                problems.append(
                    f"{shown}: <{tag} {attribute}={value!r}> loads from the network"
                )
    for asset in sorted([*site.rglob("*.css"), *site.rglob("*.js")]):
        shown = asset.relative_to(site).as_posix()
        for address in sorted(
            set(CSS_REMOTE.findall(asset.read_text(encoding="utf-8", errors="replace")))
        ):
            problems.append(f"{shown}: reaches {address!r} on the network")
    return problems


def _mnemonic(text: str) -> str:
    """A Qt label without its mnemonic: `&Open` is `Open`, `&&` is a literal `&`."""
    return re.sub(r"&(&|\w)", r"\1", text)


def _ts_texts(ts: Path, element: str) -> set[str]:
    """The `<source>` or `<translation>` texts of a .ts file, mnemonics removed.

    A translation counts only when it is finished and not empty: the guide may not quote a text the app lacks.
    """
    texts: set[str] = set()
    for message in ElementTree.parse(ts).getroot().iter("message"):
        node = message.find(element)
        if node is None or not node.text:
            continue
        if element == "translation" and node.get("type") in (
            "unfinished",
            "obsolete",
            "vanished",
        ):
            continue
        texts.add(_mnemonic(node.text))
    return texts


def check_ui_names(guide_dir: Path = GUIDE, i18n_dir: Path = I18N) -> list[str]:
    """G5: each `**Name**{.ui}` is a text of the app in that language (read-only use of the .ts files)."""
    problems: list[str] = []
    for lang in LANGUAGES:
        ts = i18n_dir / f"app_{lang}.ts"
        known = _ts_texts(ts, "source" if lang == SOURCE_LANGUAGE else "translation")
        for page in sorted((guide_dir / lang).rglob("*.md")):
            shown = page.relative_to(guide_dir).as_posix()
            text = CODE.sub("", page.read_text(encoding="utf-8"))
            marked = [(m.group(1), m.end()) for m in UI_NAME.finditer(text)]
            for name, _ in marked:
                if name not in known:
                    problems.append(
                        f"{shown}: {name!r} is not a text of the app in {ts.name}"
                    )
            ends = {end for _, end in marked}
            for found in UI_ANY.finditer(text):
                if found.end() not in ends:
                    problems.append(
                        f"{shown}: {found.group(0)!r} is not a **Name**{{.ui}} mark the check can read"
                    )
    return problems


def check_example_sdk_range(
    example: Path = EXAMPLES / "iv-curve", sdk_project: Path = SDK_PROJECT
) -> list[str]:
    """The example plugin asks for the SDK's own minor line: `>=X.Y,<X.(Y+1)` for the SDK at X.Y.Z."""
    sdk = tomllib.loads(sdk_project.read_text(encoding="utf-8"))["project"]["version"]
    major, minor = (int(part) for part in sdk.split(".")[:2])
    want = f"nanoapp-sdk>={major}.{minor},<{major}.{minor + 1}"
    project = tomllib.loads((example / "pyproject.toml").read_text(encoding="utf-8"))
    have = [
        dep.replace(" ", "")
        for dep in project["project"].get("dependencies", [])
        if dep.replace(" ", "").startswith("nanoapp-sdk")
    ]
    if have == [want]:
        return []
    return [
        f"{example.name}/pyproject.toml: the SDK is {sdk}, so the range must be "
        f"{want!r}; it has {have}. Change it there; the page includes the file."
    ]


def check() -> list[str]:
    """Every check, on the sources and on a fresh build."""
    problems = check_sources() + check_nav() + check_ui_names()
    for example in sorted(EXAMPLES.glob("*/pyproject.toml")):
        problems += check_example_sdk_range(example.parent)
    with tempfile.TemporaryDirectory(prefix="nanoapp-guide-check-") as temp:
        build(Path(temp))
        problems += check_links(Path(temp)) + check_offline(Path(temp))
    return problems


# pictures


def pictures(
    names: list[str] | None = None, dest: Path = GUIDE / "assets" / "pictures"
) -> None:
    """Remake pictures from `guide/pictures.toml` (name -> picture-tool view): the light file of each language."""
    table = tomllib.loads((GUIDE / "pictures.toml").read_text(encoding="utf-8"))
    unknown = [name for name in names or [] if name not in table]
    if unknown:
        raise GuideError(f"not in guide/pictures.toml: {', '.join(unknown)}")
    chosen = {name: table[name] for name in (names or table)}
    with tempfile.TemporaryDirectory(prefix="nanoapp-shots-") as temp:
        views = sorted(set(chosen.values()))
        run_tool(
            [sys.executable, "-m", "tools.shots", temp, "--steady", "--only", *views],
            cwd=REPO,
            timeout=600,
            what="the picture tool",
        )
        for name, view in chosen.items():
            for lang in LANGUAGES:
                target = dest / lang / f"{name}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(temp) / f"{view}-light-{lang}.png", target)


def check_pictures(
    names: list[str] | None = None, tracked: Path = GUIDE / "assets" / "pictures"
) -> list[str]:
    """Remake the pictures into a temp folder and name each one that differs from the file in `tracked`."""
    with tempfile.TemporaryDirectory(prefix="nanoapp-pictures-") as temp:
        pictures(names, Path(temp))
        made = sorted(p.relative_to(temp) for p in Path(temp).rglob("*.png"))
        return [
            f"{tracked / rel}: "
            + (
                "is not tracked"
                if not (tracked / rel).is_file()
                else "differs from a fresh picture"
            )
            for rel in made
            if not (tracked / rel).is_file()
            or (tracked / rel).read_bytes() != (Path(temp) / rel).read_bytes()
        ]


# serve


def _sync(sources: Path, staged: Path, lang: str, stop: threading.Event) -> None:
    """Copy the sources again into the staged folder whenever one changed, so `zensical serve` rebuilds."""

    def stamp() -> list[tuple[str, int]]:
        return [
            (str(p), p.stat().st_mtime_ns)
            for p in sorted(sources.rglob("*"))
            if p.is_file()
        ]

    seen = stamp()
    while not stop.wait(1.0):
        now = stamp()
        if now != seen:
            seen = now
            sync_docs(lang, staged / "docs", sources)


def serve(lang: str) -> int:
    """`zensical serve` on one language, following changes in `guide/`."""
    with tempfile.TemporaryDirectory(prefix=f"nanoapp-guide-{lang}-") as temp:
        staged = stage(lang, Path(temp) / "stage")
        stop = threading.Event()
        threading.Thread(
            target=_sync, args=(GUIDE, staged, lang, stop), daemon=True
        ).start()
        try:
            return subprocess.run(
                zensical(staged, "serve"), cwd=staged, check=False
            ).returncode
        except KeyboardInterrupt:
            return 0
        finally:
            stop.set()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="build both languages")
    build_parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="default: src/nanoapp/guide"
    )
    pages_parser = commands.add_parser(
        "pages", help="build master and every release for GitHub Pages"
    )
    pages_parser.add_argument("--out", type=Path, required=True)
    commands.add_parser("check", help="build to a temp folder and run every check")
    pictures_parser = commands.add_parser(
        "pictures", help="remake pictures from guide/pictures.toml"
    )
    pictures_parser.add_argument("--only", nargs="+", metavar="NAME")
    pictures_parser.add_argument(
        "--check",
        action="store_true",
        help="remake into a temp folder and fail if one differs from the tracked picture",
    )
    serve_parser = commands.add_parser("serve", help="preview one language")
    serve_parser.add_argument("--lang", choices=LANGUAGES, default=SOURCE_LANGUAGE)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            build(args.out.resolve())
            print(f"guide built into {args.out}")
        elif args.command == "pages":
            pages(args.out.resolve())
            print(f"guide for Pages built into {args.out}")
        elif args.command == "check":
            problems = check()
            for problem in problems:
                print(problem, file=sys.stderr)
            if problems:
                print(f"{len(problems)} problem(s) in the guide", file=sys.stderr)
                return 1
            print("guide checks passed")
        elif args.command == "pictures":
            if args.check:
                stale = check_pictures(args.only)
                for line in stale:
                    print(line, file=sys.stderr)
                if stale:
                    print(
                        f"{len(stale)} picture(s) differ: run `scripts/guide.py pictures` and commit them",
                        file=sys.stderr,
                    )
                    return 1
                print("pictures match")
            else:
                pictures(args.only)
        else:
            return serve(args.lang)
    except GuideError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
