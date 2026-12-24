"""The guide's tooling: the checks of `scripts/guide.py` on tiny trees, then the real guide built and checked."""

import importlib.util
import json
import os
from xml.sax.saxutils import escape
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "guide.py"

spec = importlib.util.spec_from_file_location("guide_script", SCRIPT)
assert spec is not None and spec.loader is not None
guide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guide)

needs_zensical = pytest.mark.skipif(
    importlib.util.find_spec("zensical") is None,
    reason="zensical is not installed (uv sync installs it with the dev dependencies)",
)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def tiny_sources(root: Path) -> Path:
    """A guide source tree with two pages in both languages, ids matching."""
    for lang, title in (("en", "Instruments"), ("it", "Strumenti")):
        write(root / lang / "index.md", f"# {title}\n\n## One {{#one}}\n\ntext\n")
        write(
            root / lang / "use" / "instruments.md",
            f"# {title}\n\n## A {{#a}}\n\n### B {{#b}}\n",
        )
    return root


def tiny_site(root: Path) -> Path:
    """A built-site look-alike: a page with an id, a page linking to it, a picture."""
    write(
        root / "a.html",
        '<html><body><h2 id="top">t</h2><img src="p.png"></body></html>',
    )
    write(root / "p.png", "png")
    write(
        root / "sub" / "b.html",
        '<a href="../a.html#top">x</a> <a href="#here">y</a><p id="here"></p>'
        '<a href="https://example.org/x">outside</a>',
    )
    return root


# G2: the same pages and ids in both languages


def test_sources_with_matching_pages_and_ids_pass(tmp_path: Path) -> None:
    assert guide.check_sources(tiny_sources(tmp_path)) == []


def test_sources_missing_page_fails(tmp_path: Path) -> None:
    tiny_sources(tmp_path)
    (tmp_path / "it" / "use" / "instruments.md").unlink()
    problems = guide.check_sources(tmp_path)
    assert any("use/instruments.md" in p and "it" in p for p in problems)


def test_sources_heading_without_id_fails(tmp_path: Path) -> None:
    tiny_sources(tmp_path)
    write(
        tmp_path / "en" / "use" / "instruments.md",
        "# Instruments\n\n## A {#a}\n\n### B\n",
    )
    problems = guide.check_sources(tmp_path)
    assert any("en/use/instruments.md" in p and "B" in p for p in problems)


def test_sources_different_ids_fail(tmp_path: Path) -> None:
    tiny_sources(tmp_path)
    write(
        tmp_path / "it" / "use" / "instruments.md",
        "# Strumenti\n\n## A {#a}\n\n### B {#other}\n",
    )
    problems = guide.check_sources(tmp_path)
    assert any("use/instruments.md" in p and "other" in p for p in problems)


def test_sources_ignore_hashes_inside_code_blocks(tmp_path: Path) -> None:
    tiny_sources(tmp_path)
    for lang in ("en", "it"):
        write(
            tmp_path / lang / "use" / "instruments.md",
            "# T\n\n## A {#a}\n\n```toml\n## not a heading\n```\n",
        )
    assert guide.check_sources(tmp_path) == []


# G3: links and pictures land


def test_links_that_land_pass(tmp_path: Path) -> None:
    assert guide.check_links(tiny_site(tmp_path)) == []


@pytest.mark.parametrize(
    ("html", "missing"),
    [
        ('<a href="nowhere.html">x</a>', "nowhere.html"),
        ('<a href="a.html#absent">x</a>', "absent"),
        ('<img src="gone.png">', "gone.png"),
    ],
    ids=["file", "anchor", "picture"],
)
def test_link_or_picture_that_does_not_land_fails(
    tmp_path: Path, html: str, missing: str
) -> None:
    tiny_site(tmp_path)
    write(tmp_path / "c.html", html)
    assert any("c.html" in p and missing in p for p in guide.check_links(tmp_path))


# G1: nothing is loaded from outside


def test_page_loading_nothing_remote_passes(tmp_path: Path) -> None:
    assert guide.check_offline(tiny_site(tmp_path)) == []


@pytest.mark.parametrize(
    "tag",
    [
        '<script src="https://unpkg.com/x"></script>',
        '<link rel="stylesheet" href="http://example.org/a.css">',
        '<img src="//example.org/a.png">',
    ],
)
def test_remote_loads_fail(tmp_path: Path, tag: str) -> None:
    tiny_site(tmp_path)
    write(tmp_path / "c.html", tag)
    assert any("c.html" in p for p in guide.check_offline(tmp_path))


# G5: marked names are the app's own


def tiny_i18n(root: Path) -> Path:
    for lang, source, translation in (
        ("en", "Start", "Start"),
        ("it", "Start", "&amp;Avvia"),
    ):
        write(
            root / f"app_{lang}.ts",
            '<?xml version="1.0" encoding="utf-8"?>\n<TS version="2.1" language="{0}">'
            "<context><name>Page</name><message><source>{1}</source>"
            "<translation>{2}</translation></message></context></TS>".format(
                lang, source, translation
            ),
        )
    return root


def test_ui_names_that_exist_pass(tmp_path: Path) -> None:
    sources = tmp_path / "guide"
    write(sources / "en" / "a.md", "Press **Start**{.ui}.\n")
    write(sources / "it" / "a.md", "Premi **Avvia**{.ui}.\n")
    assert guide.check_ui_names(sources, tiny_i18n(tmp_path / "i18n")) == []


def test_unknown_ui_name_fails(tmp_path: Path) -> None:
    sources = tmp_path / "guide"
    write(sources / "en" / "a.md", "Press **Go**{.ui}.\n")
    write(sources / "it" / "a.md", "Premi **Start**{.ui}.\n")
    problems = guide.check_ui_names(sources, tiny_i18n(tmp_path / "i18n"))
    assert any("en/a.md" in p and "Go" in p for p in problems)
    # the Italian page quotes the English source, which is not an Italian translation
    assert any("it/a.md" in p and "Start" in p for p in problems)


# the real guide


def test_real_sources_pass_their_checks() -> None:
    assert guide.check_sources(REPO / "guide") == []
    assert guide.check_ui_names(REPO / "guide", REPO / "src" / "nanoapp" / "i18n") == []


def test_the_example_asks_for_the_sdk_the_repository_has() -> None:
    assert guide.check_example_sdk_range() == []


@pytest.mark.parametrize(
    ("asked", "passes"),
    [
        ("nanoapp-sdk>=0.8,<0.9", True),
        ("nanoapp-sdk >= 0.8, < 0.9", True),
        ("nanoapp-sdk>=0.7,<0.8", False),
        ("nanoapp-sdk", False),
    ],
)
def test_an_example_range_that_drifted_from_the_sdk_fails(
    tmp_path: Path, asked: str, passes: bool
) -> None:
    sdk = write(tmp_path / "sdk.toml", '[project]\nversion = "0.8.1"\n')
    write(
        tmp_path / "ex" / "pyproject.toml",
        f'[project]\nname = "x"\ndependencies = ["{asked}"]\n',
    )
    problems = guide.check_example_sdk_range(tmp_path / "ex", sdk)
    assert (problems == []) is passes, problems
    if not passes:
        assert ">=0.8,<0.9" in problems[0]


def test_the_sample_has_one_copy() -> None:
    """The guide's IV curve is the example in the core package: there is no second copy of it."""
    examples = REPO / "packages" / "nanoapp-core" / "src" / "nanoapp_core" / "examples"
    # tracked files only: worktrees and environments hold copies of their own
    found = subprocess.run(
        ["git", "ls-files", ":(glob)**/iv_curve.py", "guide/code"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert found == [
        (examples / "iv-curve" / "iv_curve.py").relative_to(REPO).as_posix()
    ]
    for lang in ("en", "it"):
        page = (REPO / "guide" / lang / "write" / "first-experiment.md").read_text(
            encoding="utf-8"
        )
        included = re.findall(r'--8<-- "([^":]+)', page)
        assert included and all(
            path.startswith(examples.relative_to(REPO).as_posix()) for path in included
        ), included


# M10 R27: the author pages start from New plugin…, and their commands run as written

AUTHOR_PAGES = ("index", "first-experiment", "driver", "analysis")
NEW_PLUGIN = {"en": "New plugin…", "it": "Nuovo plugin…"}
FENCES = re.compile(r'^```(\w+)(?: title="([^"]+)")?\n(.*?)^```$', re.S | re.M)
NANOAPP = "import sys; from nanoapp.app import main; sys.exit(main())"


def author_fences(lang: str) -> list[tuple[str, str, str]]:
    """``(language, file name, text)`` of every fenced block of the author pages, in order."""
    pages = (REPO / "guide" / lang / "write" / f"{name}.md" for name in AUTHOR_PAGES)
    return [f for page in pages for f in FENCES.findall(page.read_text("utf-8"))]


@pytest.mark.parametrize("lang", guide.LANGUAGES)
def test_the_author_pages_start_from_new_plugin(lang: str) -> None:
    pages = [REPO / "guide" / lang / "write" / f"{name}.md" for name in AUTHOR_PAGES]
    text = {page.stem: page.read_text(encoding="utf-8") for page in pages}
    for name in ("index", "first-experiment"):
        assert NEW_PLUGIN[lang] in text[name], name
    whole = "".join(text.values())
    assert "mkdir" not in whole and 'git = "https' not in whole
    assert "-m nanoapp_sdk run" not in whole


def test_every_command_of_the_author_pages_runs(tmp_path: Path) -> None:
    """In page order, in one throwaway home: `nanoapp new` moves into the folder it made, as
    the reader does; a block with a file name is saved there under that name."""
    shown = [
        [t for k, _, t in author_fences(lang) if k == "sh"] for lang in ("en", "it")
    ]
    assert shown[0] == shown[1]
    home = tmp_path / "home"
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        env[name] = str(home)
    env["XDG_DATA_HOME"], env["PYTHONIOENCODING"] = str(home), "utf-8"
    cwd, run_folder, commands = tmp_path, "", []
    for kind, file, text in author_fences("en"):
        if file and kind == "toml":
            (cwd / file).write_text(text, encoding="utf-8")
        for line in text.splitlines() if kind == "sh" else ():
            words = shlex.split(line.replace("RUN_FOLDER", shlex.quote(run_folder)))
            program = {"nanoapp": [sys.executable, "-c", NANOAPP], "uv": ["uv"]}
            done = subprocess.run(
                program[words[0]] + words[1:],
                cwd=cwd,
                env=env,
                capture_output=True,
                encoding="utf-8",
                timeout=240,
            )
            assert done.returncode == 0, f"{line}\n{done.stdout}\n{done.stderr}"
            commands.append(" ".join(words[:2]))
            for said in done.stdout.splitlines():
                if said.startswith("created "):
                    cwd = Path(said[8:].rpartition("; ")[0])
                elif said.startswith("run folder: "):
                    run_folder = str((cwd / said[12:]).resolve())
    assert {"nanoapp new", "nanoapp run", "nanoapp plugins", "nanoapp analyse"} <= set(
        commands
    )


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if importlib.util.find_spec("zensical") is None:
        pytest.skip(
            "zensical is not installed (uv sync installs it with the dev dependencies)"
        )
    out = tmp_path_factory.mktemp("guide-site")
    guide.build(out)
    return out


@needs_zensical
@pytest.mark.xdist_group(
    "guide"
)  # one build per worker: CI's `--dist loadgroup` keeps them together
def test_the_real_guide_builds_and_passes_every_check(built: Path) -> None:
    assert (built / "index.html").is_file()
    assert (built / "en" / "index.html").is_file()
    assert (built / "it" / "use" / "instruments.html").is_file()
    assert guide.check_links(built) == []
    assert guide.check_offline(built) == []


LANGUAGE_LINK = re.compile(r'<a href="([^"]*)" hreflang="(\w+)"')


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_every_page_switches_to_the_same_page_in_the_other_language(
    built: Path,
) -> None:
    for lang, other in (("en", "it"), ("it", "en")):
        for page in sorted((built / lang).rglob("*.html")):
            if page.name == "404.html":
                continue
            links = dict(
                (to, href)
                for href, to in LANGUAGE_LINK.findall(page.read_text(encoding="utf-8"))
            )
            assert set(links) == {"en", "it"}, page
            same = built / other / page.relative_to(built / lang)
            assert (page.parent / links[other]).resolve() == same.resolve(), page
            assert (page.parent / links[lang]).resolve() == page.resolve(), page


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_pages_carry_no_head_alternate_for_the_theme_script_to_redirect(
    built: Path,
) -> None:
    # The theme's script would send a click to the other language's front page (its sitemap is empty).
    for page in built.rglob("*.html"):
        assert 'rel="alternate"' not in page.read_text(encoding="utf-8"), page


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_every_page_loads_the_local_mermaid_so_the_theme_fetches_none(
    built: Path,
) -> None:
    # The theme loads Mermaid from unpkg unless a `mermaid` global is already there.
    for page in [*built.glob("en/**/*.html"), *built.glob("it/**/*.html")]:
        if page.name == "404.html":
            continue
        found = re.search(
            r'<script src="([^"]*assets/vendor/mermaid/mermaid\.min\.js)"',
            page.read_text(encoding="utf-8"),
        )
        assert found, page
        assert (page.parent / found.group(1)).resolve().is_file(), page


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_the_guide_carries_the_app_mark_and_every_font_its_css_names(
    built: Path,
) -> None:
    for lang in ("en", "it"):
        assets = built / lang / "assets"
        page = (built / lang / "use" / "instruments.html").read_text(encoding="utf-8")
        assert 'src="../assets/brand/mark.svg"' in page
        assert (assets / "brand" / "mark.svg").is_file()
        css = (assets / "guide.css").read_text(encoding="utf-8")
        fonts = re.findall(r'url\("([^"]+)"\)', css)
        assert fonts
        for font in fonts:
            assert (assets / font).is_file(), font


def test_language_links_fall_back_to_the_front_page(tmp_path: Path) -> None:
    switch = (
        '<a href="/en/" hreflang="en" class="md-select__link">English</a>'
        '<a href="/it/" hreflang="it" class="md-select__link">Italiano</a>'
    )
    head = '<link rel="alternate" href="/en/" hreflang="en">\n'
    for lang in ("en", "it"):
        write(tmp_path / lang / "index.html", head + switch)
    write(tmp_path / "en" / "use" / "only.html", head + switch)
    guide.link_languages(tmp_path)
    page = (tmp_path / "en" / "use" / "only.html").read_text(encoding="utf-8")
    assert dict((to, href) for href, to in LANGUAGE_LINK.findall(page)) == {
        "en": "only.html",
        "it": "../../it/index.html",
    }
    assert "rel=" not in page


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_built_pages_use_the_local_shim_and_not_unpkg(built: Path) -> None:
    pages = list(built.rglob("*.html"))
    assert pages
    assert not [p for p in pages if "unpkg" in p.read_text(encoding="utf-8")]
    page = (built / "en" / "use" / "instruments.html").read_text(encoding="utf-8")
    shim = re.search(r'src="([^"]*iframe-worker[^"]*)"', page)
    assert shim, "the page does not load the iframe-worker shim"
    assert (built / "en" / "use" / shim.group(1)).resolve().is_file()


@needs_zensical
@pytest.mark.xdist_group("guide")
@pytest.mark.parametrize("language", guide.LANGUAGES)
def test_the_app_finds_every_page_of_the_built_guide(
    built: Path, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    """The shell's idea of the guide's layout is the build's: a rename on either side fails here."""
    from types import SimpleNamespace

    from nanoapp.bridges import shell as shell_module

    assert shell_module.GUIDE_FILE.name == "index.html"
    assert (built / shell_module.GUIDE_FILE.name).is_file()
    # the shell's own lookup, on the real build laid out like the package's `guide/` folder
    monkeypatch.setattr(
        shell_module, "GUIDE_FILE", built / shell_module.GUIDE_FILE.name
    )
    shell = SimpleNamespace(_context=SimpleNamespace(language=language))
    for page in shell_module.GUIDE_PAGES:
        expected = built / language / "use" / f"{page}.html"
        assert expected.is_file(), expected
        assert shell_module.Shell._guide_page(shell, page) == expected
    assert shell_module.Shell._guide_page(shell, "") == built / language / "index.html"


@needs_zensical
def test_a_missing_snippet_fails_the_build(tmp_path: Path) -> None:
    sources = tmp_path / "guide"
    shutil.copytree(REPO / "guide", sources)
    page = sources / "en" / "index.md"
    page.write_text(
        page.read_text(encoding="utf-8") + '\n--8<-- "no/such/file.py:part"\n',
        encoding="utf-8",
    )
    with pytest.raises(guide.GuideError, match="no/such/file.py"):
        guide.build(tmp_path / "out", guide_dir=sources)


# G7: one picture is remade from the picture tool


def test_pictures_remakes_one_picture_in_each_language(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    guide.pictures(["start"], dest=tmp_path)
    for lang in guide.LANGUAGES:
        assert (tmp_path / lang / "start.png").stat().st_size > 1000


def test_pictures_made_twice_are_the_same_file(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    guide.pictures(["settings-plugins"], dest=tmp_path / "first")
    assert guide.check_pictures(["settings-plugins"], tmp_path / "first") == []
    (tmp_path / "first" / "en" / "settings-plugins.png").write_bytes(b"old")
    (tmp_path / "first" / "it" / "settings-plugins.png").unlink()
    stale = guide.check_pictures(["settings-plugins"], tmp_path / "first")
    assert [line.split(": ")[1] for line in stale] == [
        "differs from a fresh picture",
        "is not tracked",
    ]


def test_pictures_refuses_an_unknown_name(tmp_path: Path) -> None:
    with pytest.raises(guide.GuideError, match="nope"):
        guide.pictures(["nope"], dest=tmp_path)


# review fixes: tools, offline, nav, links, names, main, serve


def test_run_tool_survives_output_that_is_not_utf8() -> None:
    code = "import sys; sys.stdout.buffer.write(b'caf\\xe9 \\xff')"
    assert "caf" in guide.run_tool([sys.executable, "-c", code], what="a tool")


def test_run_tool_failure_is_a_guide_error() -> None:
    code = "import sys; print('boom'); sys.exit(3)"
    with pytest.raises(guide.GuideError, match="(?s)a tool.*boom"):
        guide.run_tool([sys.executable, "-c", code], what="a tool")


def test_run_tool_that_cannot_start_is_a_guide_error() -> None:
    with pytest.raises(guide.GuideError, match="a tool"):
        guide.run_tool(["/no/such/program-for-guide"], what="a tool")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("x.css", '@import url("https://fonts.googleapis.com/css?family=Inter");'),
        ("x.css", '@import "https://fonts.example.org/a.css";'),
        ("x.css", "a { background: url( 'http://example.org/a.png' ) }"),
        ("x.js", 'el.style = "url(https://example.org/a.png)";'),
    ],
)
def test_remote_css_and_js_fail(tmp_path: Path, name: str, text: str) -> None:
    tiny_site(tmp_path)
    write(tmp_path / "assets" / name, text)
    assert any(f"assets/{name}" in p for p in guide.check_offline(tmp_path))


def test_local_and_data_urls_in_css_pass(tmp_path: Path) -> None:
    tiny_site(tmp_path)
    write(
        tmp_path / "x.css",
        '@import "other.css"; a { background: url(p.png) } b { background: url(data:image/png;base64,AA) }',
    )
    assert guide.check_offline(tmp_path) == []


@pytest.mark.parametrize(
    "tag",
    [
        '<img src="p.png" srcset="p.png 1x, https://example.org/b.png 2x">',
        '<video poster="https://example.org/p.png"></video>',
        '<object data="https://example.org/o.svg"></object>',
        '<iframe src="https://example.org/"></iframe>',
        '<video><source src="http://example.org/v.mp4"></video>',
        '<meta http-equiv="refresh" content="0; url=https://example.org/">',
    ],
)
def test_more_remote_loads_fail(tmp_path: Path, tag: str) -> None:
    tiny_site(tmp_path)
    write(tmp_path / "c.html", tag)
    assert any("c.html" in p for p in guide.check_offline(tmp_path))


def test_local_srcset_and_refresh_pass(tmp_path: Path) -> None:
    tiny_site(tmp_path)
    write(
        tmp_path / "c.html",
        '<img srcset="p.png 1x, p.png 2x"><meta http-equiv="refresh" content="0; url=a.html">',
    )
    assert guide.check_offline(tmp_path) == []
    assert guide.check_links(tmp_path) == []


def test_link_resolving_outside_the_site_fails(tmp_path: Path) -> None:
    write(tmp_path / "outside.html", "<p>x</p>")
    site = tiny_site(tmp_path / "site")
    write(site / "c.html", '<a href="../outside.html">x</a>')
    assert any("c.html" in p and "outside" in p for p in guide.check_links(site))


def test_link_anchor_with_escapes_is_unquoted(tmp_path: Path) -> None:
    tiny_site(tmp_path)
    write(tmp_path / "d.html", '<h2 id="café">x</h2>')
    write(tmp_path / "c.html", '<a href="d.html#caf%C3%A9">x</a>')
    assert guide.check_links(tmp_path) == []


def test_duplicate_ids_in_a_page_fail(tmp_path: Path) -> None:
    tiny_sources(tmp_path)
    write(
        tmp_path / "en" / "use" / "instruments.md", "# T\n\n## A {#a}\n\n### B {#a}\n"
    )
    write(
        tmp_path / "it" / "use" / "instruments.md", "# T\n\n## A {#a}\n\n### B {#b}\n"
    )
    problems = guide.check_sources(tmp_path)
    assert any(
        "en/use/instruments.md" in p and "'a'" in p and "twice" in p for p in problems
    )


NAV = 'nav = [ {{ "Home" = "index.md" }}, {{ "Use" = [ {{ "Instruments" = "{instruments}" }} ] }} ]\n'


def tiny_nav(
    root: Path, en: str = "use/instruments.md", it: str = "use/instruments.md"
) -> Path:
    tiny_sources(root)
    write(root / "zensical-en.toml", "[project]\n" + NAV.format(instruments=en))
    write(root / "zensical-it.toml", "[project]\n" + NAV.format(instruments=it))
    return root


def test_matching_navs_pass(tmp_path: Path) -> None:
    assert guide.check_nav(tiny_nav(tmp_path)) == []


def test_navs_that_differ_fail(tmp_path: Path) -> None:
    tiny_nav(tmp_path, it="use/other.md")
    write(tmp_path / "it" / "use" / "other.md", "# T\n")
    problems = guide.check_nav(tmp_path)
    assert any("zensical-it.toml" in p and "differs" in p for p in problems)


def test_nav_file_that_does_not_exist_fails(tmp_path: Path) -> None:
    tiny_nav(tmp_path, en="use/gone.md", it="use/gone.md")
    problems = guide.check_nav(tmp_path)
    assert any("en" in p and "use/gone.md" in p for p in problems)


def test_page_outside_the_nav_fails(tmp_path: Path) -> None:
    tiny_nav(tmp_path)
    for lang in ("en", "it"):
        write(tmp_path / lang / "use" / "extra.md", "# T\n")
    problems = guide.check_nav(tmp_path)
    assert any("use/extra.md" in p and "not in the nav" in p for p in problems)


def write_ts(root: Path, lang: str, messages: list[tuple[str, str, str]]) -> None:
    body = "".join(
        f"<message><source>{escape(s)}</source><translation{' type=' + chr(34) + t + chr(34) if t else ''}>{escape(tr)}</translation></message>"
        for s, tr, t in messages
    )
    write(
        root / f"app_{lang}.ts",
        f'<?xml version="1.0"?><TS version="2.1"><context><name>P</name>{body}</context></TS>',
    )


def ui_problems(
    tmp_path: Path, en: str, it: str, messages: list[tuple[str, str, str]]
) -> list[str]:
    write(tmp_path / "guide" / "en" / "a.md", en)
    write(tmp_path / "guide" / "it" / "a.md", it)
    for lang in ("en", "it"):
        write_ts(tmp_path / "i18n", lang, messages)
    return guide.check_ui_names(tmp_path / "guide", tmp_path / "i18n")


@pytest.mark.parametrize("mark", ["{.ui}", "{ .ui }", "{: .ui}", "{:.ui}"])
def test_ui_mark_forms_are_all_read(tmp_path: Path, mark: str) -> None:
    messages = [("Start", "Avvia", "")]
    problems = ui_problems(tmp_path, f"**Go**{mark}\n", f"**Avvia**{mark}\n", messages)
    assert [p for p in problems if "Go" in p] and not [
        p for p in problems if "Avvia" in p
    ]


@pytest.mark.parametrize(
    "text",
    ["**Start**{.ui .wide}", "**Start**{#x .ui}", "Start{.ui}", "**Start** {.ui}"],
)
def test_ui_mark_the_check_cannot_read_is_flagged(tmp_path: Path, text: str) -> None:
    problems = ui_problems(tmp_path, f"{text}\n", "x\n", [("Start", "Avvia", "")])
    assert any("en/a.md" in p and ".ui" in p for p in problems)


def test_ui_mark_in_code_is_not_flagged(tmp_path: Path) -> None:
    text = "Write `**Name**{.ui .x}`.\n\n```\nStart{.ui}\n```\n"
    assert ui_problems(tmp_path, text, text, [("Start", "Avvia", "")]) == []


def test_ampersand_is_a_mnemonic_only_before_a_letter(tmp_path: Path) -> None:
    messages = [("&Open", "A&pri", ""), ("Save && Close", "Salva && Chiudi", "")]
    en = "**Open** and **Save & Close**{.ui}\n".replace("**Open**", "**Open**{.ui}")
    it = "**Apri**{.ui} e **Salva & Chiudi**{.ui}\n"
    assert ui_problems(tmp_path, en, it, messages) == []
    bad = ui_problems(tmp_path, "**&Open**{.ui} **Save && Close**{.ui}\n", it, messages)
    assert len([p for p in bad if "en/a.md" in p]) == 2


def test_unfinished_and_empty_translations_are_not_a_source_of_truth(
    tmp_path: Path,
) -> None:
    messages = [("One", "Uno", "unfinished"), ("Two", "", ""), ("Three", "Tre", "")]
    problems = ui_problems(
        tmp_path, "**One**{.ui}\n", "**Uno**{.ui} **Tre**{.ui}\n", messages
    )
    assert [p for p in problems if "it/a.md" in p and "Uno" in p]
    assert not [p for p in problems if "Tre" in p]
    assert not [p for p in problems if "en/a.md" in p]


def test_main_check_fails_when_one_check_fails(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(guide, "build", lambda out, *a, **k: None)
    monkeypatch.setattr(
        guide, "check_sources", lambda *a, **k: ["en/x.md: a made-up problem"]
    )
    assert guide.main(["check"]) == 1
    assert "a made-up problem" in capsys.readouterr().err


@needs_zensical
def test_main_check_passes_on_the_real_guide(capsys) -> None:
    assert guide.main(["check"]) == 0
    assert "passed" in capsys.readouterr().out


def snapshot(*roots: Path) -> dict[str, int]:
    return {
        str(p): p.stat().st_mtime_ns for r in roots if r.exists() for p in r.rglob("*")
    }


@needs_zensical
def test_build_writes_nothing_outside_out(tmp_path: Path) -> None:
    out = tmp_path / "out"
    watched = (REPO / "guide", REPO / "src" / "nanoapp" / "guide")
    before = snapshot(*watched)
    guide.build(out)
    assert snapshot(*watched) == before
    assert [p.name for p in tmp_path.iterdir()] == ["out"]


@needs_zensical
def test_a_missing_snippet_section_fails_the_build(tmp_path: Path) -> None:
    sources = tmp_path / "guide"
    shutil.copytree(REPO / "guide", sources)
    page = sources / "en" / "index.md"
    page.write_text(
        page.read_text(encoding="utf-8") + '\n--8<-- "pyproject.toml:nosuchsection"\n',
        encoding="utf-8",
    )
    with pytest.raises(guide.GuideError, match="nosuchsection"):
        guide.build(tmp_path / "out", guide_dir=sources)


def test_sync_follows_deletions_and_picture_changes(tmp_path: Path) -> None:
    sources = tmp_path / "guide"
    write(sources / "en" / "index.md", "# One\n")
    write(sources / "en" / "old.md", "# Old\n")
    write(sources / "assets" / "guide.css", "a {}")
    write(sources / "assets" / "pictures" / "en" / "p.png", "v1")
    write(sources / "assets" / "pictures" / "it" / "p.png", "italian")
    docs = tmp_path / "docs"
    guide.sync_docs("en", docs, sources)
    assert (docs / "assets" / "pictures" / "p.png").read_text() == "v1"
    assert not (docs / "assets" / "pictures" / "it").exists()
    (sources / "en" / "old.md").unlink()
    write(sources / "assets" / "pictures" / "en" / "p.png", "version two")
    guide.sync_docs("en", docs, sources)
    assert not (docs / "old.md").exists()
    assert (docs / "assets" / "pictures" / "p.png").read_text() == "version two"
    assert (docs / "index.md").is_file()


@needs_zensical
@pytest.mark.xdist_group("guide")
def test_the_api_reference_documents_the_sdks_public_names(built: Path) -> None:
    import nanoapp_sdk

    names = ("Param", "Settings", "Roles", "Layout", "Aborted", "LimitError")
    assert set(names) <= set(nanoapp_sdk.__all__)
    for lang in ("en", "it"):
        page = (built / lang / "write" / "api.html").read_text(encoding="utf-8")
        for name in names:
            assert f'id="nanoapp_sdk.{name}"' in page, (lang, name)
        for decorator in ("experiment", "driver", "analysis"):
            assert f'id="nanoapp_sdk.declare.{decorator}.{decorator}"' in page, (
                lang,
                decorator,
            )


# Pages: one folder per version, a versions.json, a latest alias

SWITCH = (
    '<a href="/en/" hreflang="en" class="md-select__link">English</a>'
    '<a href="/it/" hreflang="it" class="md-select__link">Italiano</a>'
)


def fake_version(root: Path, label: str) -> Path:
    """A built tree as `build_language` leaves it: `en/` and `it/`, each with a front page and a sub page."""
    for lang in ("en", "it"):
        for name in ("index.html", "use/instruments.html"):
            write(root / lang / name, f"<p>{label} {lang} {name}</p>" + SWITCH)
    return root


def published(tmp_path: Path, versions: list[str]) -> Path:
    built = {v: fake_version(tmp_path / "built" / v, v) for v in versions}
    out = tmp_path / "site"
    guide.publish(built, out)
    return out


def listing(out: Path, lang: str = "en") -> list[dict]:
    return json.loads((out / lang / "versions.json").read_text(encoding="utf-8"))


def test_releases_sort_as_numbers() -> None:
    assert guide.version_key("0.10.0") > guide.version_key("0.9.2")
    with pytest.raises(ValueError):
        guide.version_key("1.0")


def test_versions_json_lists_releases_newest_first_then_master(tmp_path: Path) -> None:
    out = published(tmp_path, ["0.9.0", "master", "0.10.0", "0.2.1"])
    expected = [
        {"version": "0.10.0", "title": "0.10.0", "aliases": ["latest"]},
        {"version": "0.9.0", "title": "0.9.0", "aliases": []},
        {"version": "0.2.1", "title": "0.2.1", "aliases": []},
        {"version": "master", "title": "master", "aliases": []},
    ]
    assert listing(out, "en") == expected
    assert listing(out, "it") == expected


def test_latest_is_a_copy_of_the_newest_release(tmp_path: Path) -> None:
    out = published(tmp_path, ["0.9.0", "0.10.0", "master"])
    page = out / "en" / "latest" / "use" / "instruments.html"
    assert "0.10.0 en use/instruments.html" in page.read_text(encoding="utf-8")
    assert (out / "it" / "latest" / "index.html").is_file()
    assert "master en index.html" in (out / "en" / "master" / "index.html").read_text(
        encoding="utf-8"
    )


def test_latest_is_master_while_no_release_exists(tmp_path: Path) -> None:
    out = published(tmp_path, ["master"])
    assert listing(out) == [
        {"version": "master", "title": "master", "aliases": ["latest"]}
    ]
    page = out / "it" / "latest" / "index.html"
    assert "master it index.html" in page.read_text(encoding="utf-8")


def test_language_links_stay_inside_their_version(tmp_path: Path) -> None:
    out = published(tmp_path, ["0.1.0", "master"])
    for version in ("0.1.0", "master", "latest"):
        for lang, other in (("en", "it"), ("it", "en")):
            page = out / lang / version / "use" / "instruments.html"
            links = {
                to: href
                for href, to in LANGUAGE_LINK.findall(page.read_text(encoding="utf-8"))
            }
            same = out / other / version / "use" / "instruments.html"
            assert (page.parent / links[other]).resolve() == same.resolve()
            assert (page.parent / links[lang]).resolve() == page.resolve()


def test_the_front_page_goes_to_the_latest_english_guide(tmp_path: Path) -> None:
    out = published(tmp_path, ["0.1.0", "master"])
    text = (out / "index.html").read_text(encoding="utf-8")
    assert 'url=en/latest/index.html"' in text
    assert 'href="it/latest/index.html"' in text
    assert (out / "en" / "latest" / "index.html").is_file()


def test_publishing_again_drops_versions_that_are_gone(tmp_path: Path) -> None:
    out = published(tmp_path, ["0.1.0", "master"])
    guide.publish({"master": fake_version(tmp_path / "again", "again")}, out)
    assert not (out / "en" / "0.1.0").exists()
    assert [entry["version"] for entry in listing(out)] == ["master"]


def test_old_config_gets_the_selectors_appended() -> None:
    import tomllib

    old = '[project]\nsite_name = "x"\n\n[project.extra]\npolyfills = []\n'
    extra = tomllib.loads(guide.with_selectors(old))["project"]["extra"]
    assert [a["lang"] for a in extra["alternate"]] == ["en", "it"]
    assert extra["version"] == {"provider": "mike", "default": "latest"}
    assert guide.with_selectors(guide.with_selectors(old)) == guide.with_selectors(old)


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def test_release_tags_and_their_export_come_from_git(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    write(repo / "guide" / "en" / "index.md", "old\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    for tag in ("v0.2.0", "v0.10.0", "v1.0.0-rc1", "other"):
        git(repo, "tag", tag)
    write(repo / "guide" / "en" / "index.md", "new\n")
    git(repo, "commit", "-qam", "two")
    assert list(guide.release_tags(repo)) == ["0.10.0", "0.2.0"]
    export = guide.export_tag("v0.2.0", tmp_path / "export", repo)
    assert (export / "guide" / "en" / "index.md").read_text() == "old\n"
