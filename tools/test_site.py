"""Tests for the org site tool (doc 20 §4). Standard library only.

    python3 tools/test_site.py
"""
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURE = os.path.join(HERE, "fixtures", "example", "games", "example")


def _load_site():
    # Loaded by path: "site" is also the name of a stdlib module.
    spec = importlib.util.spec_from_file_location("site_tool", os.path.join(HERE, "site.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


site = _load_site()
import minimd  # noqa: E402
import minischema  # noqa: E402

SCHEMA = site.load_schema()


def example():
    with open(os.path.join(FIXTURE, "game.json"), encoding="utf-8") as f:
        return json.load(f)


def errors_for(doc):
    return minischema.validate(doc, SCHEMA)


class SchemaTests(unittest.TestCase):
    def test_example_valid(self):
        self.assertEqual(errors_for(example()), [])
        self.assertEqual(site.validate_game_dir(FIXTURE), [])

    def test_example_without_release_is_valid(self):
        doc = example()
        doc["release"] = None
        self.assertEqual(errors_for(doc), [])

    def test_missing_required(self):
        for key in ("hero", "release", "history", "schemaVersion"):
            doc = example()
            del doc[key]
            errs = errors_for(doc)
            self.assertTrue(any(f"missing required property {key!r}" in e for e in errs), (key, errs))

    def test_missing_required_inside_release(self):
        doc = example()
        del doc["release"]["sha256"]
        self.assertTrue(any("'sha256'" in e for e in errors_for(doc)))

    def test_additional_property_rejected(self):
        doc = example()
        doc["extra"] = 1
        self.assertTrue(any("unexpected property 'extra'" in e for e in errors_for(doc)))
        doc = example()
        doc["features"][0]["link"] = "https://example.test"
        self.assertTrue(any("unexpected property 'link'" in e for e in errors_for(doc)))
        doc = example()
        doc["release"]["highlights"] = [{"section": "x", "title": "y", "body": "z", "extra": 1}]
        self.assertTrue(any("unexpected property 'extra'" in e for e in errors_for(doc)))

    def test_pattern_and_lengths(self):
        cases = [
            ("slug", "Bad_Slug"),
            ("slug", "x"),                      # shorter than 2
            ("slug", "example\n"),              # a trailing newline never matches
            ("accent", "#abc"),
            ("accent", "3f7a2e"),
            ("name", "n" * 41),
            ("tagline", "t" * 121),
            ("order", 1000),
            ("order", -1),
            ("order", True),                    # a boolean is not an integer
            ("platforms", ["symbian"]),
            ("platforms", ["android"] * 7),
            ("icon", "../icon.png"),
            ("icon", "shots/../../other/icon.png"),     # a path segment ".." anywhere
            ("icon", "a/../icon.png"),
            ("icon", "a//icon.png"),
            ("icon", "icon.svg"),
        ]
        for key, value in cases:
            doc = example()
            doc[key] = value
            self.assertTrue(errors_for(doc), (key, value))

    def test_nested_pattern_and_lengths(self):
        cases = [
            (("hero", "lead"), "l" * 401),
            (("features", 0, "body"), "b" * 401),
            (("features", 0, "emoji"), "e" * 9),
            (("promises",), ["p" * 41]),
            (("promises",), ["p"] * 7),
            (("screenshots", 0, "alt"), ""),
            (("screenshots", 0, "alt"), "a" * 161),
            (("screenshots", 0, "src"), "shots/1.svg"),
            (("screenshots", 0, "src"), "shots/../../../etc/x.png"),
            (("screenshots", 0, "w"), 0),
            (("screenshots", 0, "h"), 4001),
            (("install",), ["i"] * 7),
            (("privacy",), ["p" * 301]),
            (("history", 0, "version"), "1.1"),
            (("history", 0, "name"), "n" * 81),
            (("release", "name"), "n" * 81),
            (("release", "sha256"), "ABCDEF" + "0" * 58),        # upper case is refused
            (("release", "sha256"), "0" * 63),
            (("release", "date"), "2026-12-5"),
            (("release", "apkUrl"), "http://dl.example.test/example/apk/Example-v1.2.0.apk"),
            (("release", "apkUrl"), "https://dl.example.test/example/apk/Example-v1.2.0.apk?x=1"),
            (("release", "apkUrl"), "https://dl.example.test/example/Example-v1.2.0.apk"),
            (("release", "sizeBytes"), 0),
            (("release", "sizeBytes"), 134217729),
            (("release", "minAndroid"), 11),
            (("release", "highlights", 0, "body"), "b" * 501),
        ]
        for path, value in cases:
            doc = example()
            target = doc
            for part in path[:-1]:
                target = target[part]
            target[path[-1]] = value
            self.assertTrue(errors_for(doc), (path, value))

    def test_boundaries_accepted(self):
        doc = example()
        doc["slug"] = "ab"
        doc["order"] = 999
        doc["name"] = "n" * 40
        doc["screenshots"][0]["alt"] = "a" * 160
        doc["screenshots"][0]["w"] = 4000
        doc["release"]["sizeBytes"] = 134217728
        doc["release"]["name"] = ""                 # some CHANGELOG sections have no name
        doc["history"][0]["name"] = ""
        self.assertEqual(errors_for(doc), [])

    def test_html_is_just_text_to_the_schema(self):
        # The renderer escapes; the schema only bounds length and types.
        doc = example()
        doc["hero"]["lead"] = "<script>x</script>"
        self.assertEqual(errors_for(doc), [])

    def test_slug_must_match_folder(self):
        tmp = tempfile.mkdtemp()
        try:
            dest = os.path.join(tmp, "other")
            shutil.copytree(FIXTURE, dest)
            errs = site.validate_game_dir(dest)
            self.assertTrue(any("must equal the folder name 'other'" in e for e in errs), errs)
        finally:
            shutil.rmtree(tmp)

    def test_unreadable_game_json(self):
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, "broken"))
            with open(os.path.join(tmp, "broken", "game.json"), "w", encoding="utf-8") as f:
                f.write("{not json")
            self.assertTrue(site.validate_game_dir(os.path.join(tmp, "broken")))
        finally:
            shutil.rmtree(tmp)

    def test_schema_uses_only_supported_keywords(self):
        # Validating the example against every subschema would miss typos, so walk the schema.
        def walk(schema):
            unknown = set(schema) - minischema.KNOWN
            self.assertEqual(unknown, set())
            for sub in schema.get("properties", {}).values():  # property names are data, not keywords
                walk(sub)
            if "items" in schema:
                walk(schema["items"])
        walk(SCHEMA)

    def test_unknown_keyword_is_an_error(self):
        with self.assertRaises(minischema.SchemaError):
            minischema.validate({}, {"type": "object", "requird": ["x"]})


def retarget(data, slug):
    """The example's data for another slug: its APK lives under /<slug>/apk/ on the server."""
    data["slug"] = slug
    if data.get("release"):
        data["release"]["apkUrl"] = data["release"]["apkUrl"].replace("/example/apk/", f"/{slug}/apk/")


OK_HEAD = lambda url: (200, 1048576)  # the example's sizeBytes
BOT = "s96games-site-deployer[bot]"


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@example.test",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True)


class SiteRepo:
    """A temporary git repo with games/example and games/other, committed as the base."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "site")
        os.makedirs(os.path.join(self.root, "games"))
        shutil.copytree(FIXTURE, os.path.join(self.root, "games", "example"))
        shutil.copytree(FIXTURE, os.path.join(self.root, "games", "other"))
        other = os.path.join(self.root, "games", "other", "game.json")
        with open(other, encoding="utf-8") as f:
            data = json.load(f)
        retarget(data, "other")
        with open(other, "w", encoding="utf-8") as f:
            json.dump(data, f)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.base = subprocess.run(["git", "-C", self.root, "rev-parse", "HEAD"],
                                   capture_output=True, text=True, check=True).stdout.strip()

    def branch(self, name, changes):
        """Reset to base, apply changes (path -> bytes/str, or None to delete), commit on a branch."""
        git(self.root, "checkout", "-q", "-B", name, self.base)
        for rel, content in changes.items():
            full = os.path.join(self.root, rel)
            if content is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            mode = "wb" if isinstance(content, bytes) else "w"
            with open(full, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as f:
                f.write(content)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", f"change on {name}", "--allow-empty")

    def check(self, ref, author, head=OK_HEAD):
        return site.check_site(self.root, self.base, ref, author, head_apk=head)

    def close(self):
        shutil.rmtree(self.tmp)


def _tagline(text):
    with open(os.path.join(FIXTURE, "game.json"), encoding="utf-8") as f:
        data = json.load(f)
    data["tagline"] = text
    return json.dumps(data)


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.repo = SiteRepo()
        self.addCleanup(self.repo.close)

    def test_clean_site_passes(self):
        self.assertEqual(site.check_site(self.repo.root), [])

    def test_bot_pr_only_own_game(self):
        self.repo.branch("deploy/example-v1.2.0", {"games/example/game.json": _tagline("New tagline.")})
        self.assertEqual(self.repo.check("deploy/example-v1.2.0", BOT), [])

        self.repo.branch("deploy/example-v1.2.0", {
            "games/example/game.json": _tagline("New tagline."),
            "games/other/game.json": _tagline("Sneaky."),
        })
        errs = self.repo.check("deploy/example-v1.2.0", BOT)
        self.assertTrue(any("may only change games/example/" in m and "games/other/game.json" in m
                            for _, m in errs), errs)

        self.repo.branch("deploy/example-v1.2.0", {"README.md": "changed\n"})
        errs = self.repo.check("deploy/example-v1.2.0", BOT)
        self.assertTrue(any("README.md" in m for _, m in errs), errs)

    def test_branch_name_must_match_slug(self):
        change = {"games/example/game.json": _tagline("Name test.")}
        self.repo.branch("deploy/example-v1.2.0", change)
        self.assertEqual(self.repo.check("deploy/example-v1.2.0", BOT), [])
        for ref in ["deploy/Example-v1.2.0", "deploy/example", "deploy/example-v1.2",
                    "deploy/example-v1.2.0-rc1", "feature/example"]:
            self.repo.branch(ref, change)
            errs = self.repo.check(ref, BOT)
            self.assertTrue(any("must match deploy/<slug>-v<x.y.z>" in m for _, m in errs), (ref, errs))
        self.repo.branch("deploy/other-v1.2.0", change)
        errs = self.repo.check("deploy/other-v1.2.0", BOT)
        self.assertTrue(any("may only change games/other/" in m for _, m in errs), errs)

    def test_human_pr_any_path(self):
        self.repo.branch("docs/readme", {"README.md": "docs\n", "games/example/game.json": _tagline("Human.")})
        self.assertEqual(self.repo.check("docs/readme", "someone"), [])
        self.repo.branch("docs/readme", {"README.md": "docs\n"})
        self.assertEqual(self.repo.check("docs/readme", "someone"), [])
        # A human PR on a deploy/ branch is held to the bot rule.
        self.repo.branch("deploy/example-v1.2.0", {"README.md": "docs\n"})
        self.assertTrue(self.repo.check("deploy/example-v1.2.0", "someone"))

    def test_file_types_and_sizes(self):
        cases = {
            "txt": ({"games/example/notes.txt": "x"}, "file type .txt is not allowed"),
            "name": ({"games/example/shots/Shot.webp": b"x"}, "must match"),
            "big-file": ({"games/example/big.png": b"0" * (600 * 1024)}, "over the 512 KB file limit"),
            "big-game": ({f"games/example/extra/f{i}.webp": b"0" * 500000 for i in range(13)},
                         "over the 6 MB limit for one game"),
        }
        for label, (changes, expect) in cases.items():
            with self.subTest(label):
                self.repo.branch(f"case-{label}", changes)
                errs = self.repo.check(f"case-{label}", "someone")
                self.assertTrue(any(expect in m for _, m in errs), errs)
                git(self.repo.root, "checkout", "-q", "main")

    def test_svg_rejected(self):
        for ext in ("svg", "html", "js"):
            with self.subTest(ext):
                self.repo.branch(f"case-{ext}", {f"games/example/shots/x.{ext}": "<x/>"})
                errs = self.repo.check(f"case-{ext}", "someone")
                self.assertTrue(any(f".{ext} files are not allowed" in m for _, m in errs), errs)

    def test_symlink_rejected(self):
        link = os.path.join(self.repo.root, "games", "example", "shots", "link.webp")
        os.symlink("/etc/hostname", link)
        errs = site.check_site(self.repo.root)
        self.assertTrue(any("symbolic links are not allowed" in m for _, m in errs), errs)

    def test_path_traversal_refused(self):
        # Even if the schema let a ".." through, the checker keeps references in the game folder.
        self.assertFalse(site._inside(os.path.join(self.repo.root, "games", "example"), "shots/../../other/icon.png"))
        self.assertFalse(site._inside(os.path.join(self.repo.root, "games", "example"), "/etc/passwd"))
        self.assertTrue(site._inside(os.path.join(self.repo.root, "games", "example"), "shots/1.webp"))
        path = os.path.join(self.repo.root, "games", "example", "game.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["icon"] = "shots/../../other/icon.png"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        errs = site.check_site(self.repo.root)
        self.assertTrue(any("$.icon: does not match" in m for _, m in errs), errs)
        self.assertTrue(any("is outside games/example/" in m for _, m in errs), errs)

    def test_games_folder_symlink_rejected(self):
        games = os.path.join(self.repo.root, "games")
        os.rename(games, os.path.join(self.repo.tmp, "elsewhere"))
        os.symlink(os.path.join(self.repo.tmp, "elsewhere"), games)
        errs = site.check_site(self.repo.root)
        self.assertIn(("games", "games/ must be a folder, not a symbolic link"), errs)

    def test_privacy_md_must_render(self):
        with open(os.path.join(self.repo.root, "games", "example", "privacy.md"), "wb") as f:
            f.write(b"# Privacy\n\n\xff\xfe not UTF-8\n")
        errs = site.check_site(self.repo.root)
        self.assertTrue(any(f == "games/example/privacy.md" and "does not render" in m for f, m in errs), errs)

    def test_changed_paths_are_exact(self):
        # Unusual names reach the path rules unquoted (git diff -z), as they were committed.
        self.repo.branch("deploy/example-v1.2.0", {"games/example/caf\u00e9 \"x\".png": b"x"})
        self.assertEqual(site._changed_paths(self.repo.root, self.repo.base),
                         ["games/example/caf\u00e9 \"x\".png"])
        errs = self.repo.check("deploy/example-v1.2.0", BOT)
        self.assertFalse(any("may only change" in m for _, m in errs), errs)
        self.assertTrue(any("must match" in m for _, m in errs), errs)  # the name rule still applies

    def test_missing_referenced_file(self):
        os.remove(os.path.join(self.repo.root, "games", "example", "shots", "1.webp"))
        errs = site.check_site(self.repo.root)
        self.assertTrue(any("referenced file 'shots/1.webp' is missing" in m for _, m in errs), errs)

    def test_apk_checked_only_for_changed_games(self):
        calls = []

        def head(url):
            calls.append(url)
            return (200, 1048576)

        self.repo.branch("deploy/example-v1.2.0", {"games/example/game.json": _tagline("Head.")})
        self.assertEqual(self.repo.check("deploy/example-v1.2.0", BOT, head=head), [])
        self.assertEqual(calls, ["https://dl.example.test/example/apk/Example-v1.2.0.apk"])

    def test_apk_answers_must_match(self):
        self.repo.branch("deploy/example-v1.2.0", {"games/example/game.json": _tagline("Head.")})
        errs = self.repo.check("deploy/example-v1.2.0", BOT, head=lambda u: (404, None))
        self.assertTrue(any("answered 404, expected 200" in m for _, m in errs), errs)
        errs = self.repo.check("deploy/example-v1.2.0", BOT, head=lambda u: (200, 999))
        self.assertTrue(any("does not match sizeBytes 1048576" in m for _, m in errs), errs)

    def test_apk_url_must_be_this_games_r2_key(self):
        ok = "https://dl.example.test/example/apk/Example-v1.2.0.apk"
        self.assertIsNone(site.apk_url_problem(ok, "example", "1.2.0"))
        self.assertIsNone(site.apk_url_problem("https://pub-0a1b.r2.dev/example/apk/Example-v1.2.0.apk", "example", "1.2.0"))
        self.assertIsNone(site.apk_url_problem("https://cdn.example.test/dl/example/apk/Example-v1.2.0.apk", "example", "1.2.0"))
        bad = {
            "https://dl.example.test/other/apk/Example-v1.2.0.apk": "not this game's /example/",
            "https://dl.example.test/example/apk/Example-v1.1.0.apk": "but release.version is 1.2.0",
            "https://dl.example.test/example/apk/Example.apk": "must look like",
            "https://good.test@evil.test/example/apk/Example-v1.2.0.apk": "must look like",
            "https://dl.example.test:8443/example/apk/Example-v1.2.0.apk": "must look like",
            "https://dl.example.test/x/../example/apk/Example-v1.2.0.apk": "must look like",
            "https://dl.example.test/example/apk/Example-v1.2.0.apk\n": "must look like",
            "http://dl.example.test/example/apk/Example-v1.2.0.apk": "must look like",
        }
        for url, expect in bad.items():
            with self.subTest(url=url):
                self.assertIn(expect, site.apk_url_problem(url, "example", "1.2.0") or "")
        # In the checker: a game that points at another game's APK fails.
        path = os.path.join(self.repo.root, "games", "other", "game.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["release"]["apkUrl"] = ok
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        errs = site.check_site(self.repo.root)
        self.assertIn(("games/other/game.json", "release.apkUrl is under /example/, not this game's /other/"), errs)

    def test_no_apk_request_for_invalid_data(self):
        # Data that fails the checks never reaches curl (no unchecked argument on its command line).
        def no_head(url):
            raise AssertionError(f"asked the server about invalid data: {url}")
        with open(os.path.join(FIXTURE, "game.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["release"]["apkUrl"] = "--config=/etc/passwd"
        self.repo.branch("deploy/example-v1.2.0", {"games/example/game.json": json.dumps(data)})
        errs = self.repo.check("deploy/example-v1.2.0", BOT, head=no_head)
        self.assertTrue(any("release.apkUrl" in m for _, m in errs), errs)

    def test_fetch_apk_head_https_only(self):
        fake = subprocess.CompletedProcess([], 0, "HTTP/2 200\r\n\r\n", "")
        with mock.patch.object(site.subprocess, "run", return_value=fake) as run:
            site.fetch_apk_head("https://x.test/a.apk")
        argv = run.call_args[0][0]
        self.assertEqual(argv[argv.index("--proto") + 1], "=https")
        self.assertEqual(argv[-1], "https://x.test/a.apk")

    def test_no_network_without_base(self):
        def no_head(url):
            raise AssertionError("no APK request without --base-sha")
        self.assertEqual(site.check_site(self.repo.root, head_apk=no_head), [])

    def test_fetch_apk_head_parses_curl(self):
        fake = subprocess.CompletedProcess([], 0, "HTTP/2 200\r\ncontent-length: 1048576\r\n\r\n", "")
        with mock.patch.object(site.subprocess, "run", return_value=fake):
            self.assertEqual(site.fetch_apk_head("https://x.test/a.apk"), (200, 1048576))

    def test_annotation_escaping(self):
        self.assertEqual(site.annotation("games/x/game.json", "a\nb%"),
                         "::error file=games/x/game.json::a%0Ab%25")
        self.assertEqual(site.annotation(None, "plain"), "::error::plain")


def set_path(doc, dotted, value):
    parts = dotted.split(".")
    node = doc
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.site = os.path.join(self.tmp, "site")
        os.makedirs(os.path.join(self.site, "games"))
        self.out = os.path.join(self.tmp, "_site")

    def add_game(self, slug, changes=None, privacy=None, base=None):
        base = base or self.site
        dest = os.path.join(base, "games", slug)
        shutil.copytree(FIXTURE, dest)
        with open(os.path.join(dest, "game.json"), encoding="utf-8") as f:
            data = json.load(f)
        retarget(data, slug)
        for dotted, value in (changes or {}).items():
            set_path(data, dotted, value)
        with open(os.path.join(dest, "game.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        if privacy is not None:
            with open(os.path.join(dest, "privacy.md"), "w", encoding="utf-8") as f:
                f.write(privacy)
        return data

    def build(self, extra=()):
        return site.build(self.site, self.out, extra)

    def read(self, rel):
        with open(os.path.join(self.out, rel), encoding="utf-8") as f:
            return f.read()

    def all_pages(self):
        found = []
        for dirpath, _, names in os.walk(self.out):
            for name in names:
                if name.endswith(".html"):
                    found.append(os.path.join(dirpath, name))
        return found

    def test_escapes_html(self):
        self.add_game("example", {
            "tagline": "<script>alert(1)</script>",
            "name": 'A & B "q"',
            "features": [{"emoji": "<b>", "title": "<img src=x onerror=1>", "body": "x <i>y</i>"}],
            "screenshots": [{"src": "shots/1.webp", "alt": 'He said "hi" <b>', "w": 540, "h": 1080}],
        })
        self.build()
        page = self.read("example/index.html")
        self.assertNotIn("<script", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("A &amp; B &quot;q&quot;", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;img src=x onerror=1&gt;", page)
        self.assertIn('alt="He said &quot;hi&quot; &lt;b&gt;"', page)
        index = self.read("index.html")
        self.assertNotIn("<script", index)
        self.assertIn("&lt;script&gt;", index)

    def test_bold_only_in_body(self):
        self.add_game("example", {
            "hero.title": "Plain **title**",
            "hero.lead": "Grow **crops** now.",
            "tagline": "Tag **not bold**",
            "features": [{"emoji": "🌾", "title": "**T**", "body": "Body **bold**"}],
        })
        self.build()
        page = self.read("example/index.html")
        self.assertIn("<h1 id=\"hero-h\">Plain **title**</h1>", page)
        self.assertIn("<strong>crops</strong>", page)
        self.assertIn("Tag **not bold**", page)
        self.assertIn("<h3>**T**</h3>", page)
        self.assertIn("Body <strong>bold</strong>", page)

    def test_index_sorted(self):
        self.add_game("zed", {"name": "Zed Farm", "order": 5})
        self.add_game("beta", {"name": "beta farm", "order": 5})
        self.add_game("alpha", {"name": "Alpha", "order": 1})
        self.build()
        index = self.read("index.html")
        positions = [index.index(f'href="{slug}/"') for slug in ("alpha", "beta", "zed")]
        self.assertEqual(positions, sorted(positions))
        listing = json.loads(self.read("games.json"))
        self.assertEqual([g["slug"] for g in listing], ["alpha", "beta", "zed"])

    def test_index_uses_the_game_icon_path(self):
        self.add_game("example", {"icon": "img/logo.webp"})
        os.makedirs(os.path.join(self.site, "games", "example", "img"))
        shutil.copyfile(os.path.join(FIXTURE, "shots", "1.webp"),
                        os.path.join(self.site, "games", "example", "img", "logo.webp"))
        self.build()
        index = self.read("index.html")
        self.assertIn('src="example/img/logo.webp"', index)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "example", "img", "logo.webp")))

    def test_coming_soon_without_release(self):
        self.add_game("example", {"release": None})
        self.build()
        page = self.read("example/index.html")
        self.assertIn("Coming soon", page)
        self.assertNotIn("Download for Android", page)
        self.assertIn("Coming soon", self.read("index.html"))
        self.assertIsNone(json.loads(self.read("games.json"))[0]["version"])

    def test_coming_soon_hides_install_steps(self):
        # The game repo writes the steps for a version; without a release it fills in x.y.z.
        steps = ["Download Example-vx.y.z.apk below on your phone.", "Open it.", "Tap Install."]
        self.add_game("example", {"release": None, "install": steps})
        self.build()
        page = self.read("example/index.html")
        self.assertNotIn("x.y.z", page)
        self.assertNotIn("apk below", page)
        self.assertNotIn('id="install-h"', page)
        self.assertIn("Coming soon", page)
        self.add_game("released", {"install": [s.replace("x.y.z", "1.2.0") for s in steps]})
        self.build()
        page = self.read("released/index.html")
        self.assertIn('<h2 id="install-h">Install</h2>', page)
        self.assertIn("Download Example-v1.2.0.apk below on your phone.", page)

    def test_seeded_games_coming_soon_has_no_placeholder(self):
        # The real games/ folder: a page without a release shows no x.y.z anywhere.
        out = os.path.join(self.tmp, "real")
        site.build(ROOT, out)
        for slug in os.listdir(os.path.join(ROOT, "games")):
            with open(os.path.join(ROOT, "games", slug, "game.json"), encoding="utf-8") as f:
                data = json.load(f)
            with open(os.path.join(out, slug, "index.html"), encoding="utf-8") as f:
                page = f.read()
            if data["release"] is None:
                self.assertNotIn("x.y.z", page, slug)
                self.assertNotIn('id="install-h"', page, slug)

    def test_empty_release_and_history_names(self):
        self.add_game("example", {
            "release.name": "",
            "history": [{"version": "1.2.0", "name": "Spring Update"},
                        {"version": "1.1.0", "name": ""},
                        {"version": "1.0.0", "name": "First"}],
        })
        self.build()
        page = self.read("example/index.html")
        self.assertIn('<h2 id="news-h">What\'s new in 1.2.0</h2>', page)
        self.assertNotIn("1.2.0: <", page)
        self.assertIn("<li>v1.1.0</li>", page)
        self.assertIn("<li>v1.0.0: First</li>", page)
        # The release on the page is not an earlier version.
        self.assertNotIn("<li>v1.2.0", page)

    def test_download_with_release(self):
        self.add_game("example")
        self.build()
        page = self.read("example/index.html")
        self.assertIn('href="https://dl.example.test/example/apk/Example-v1.2.0.apk"', page)
        self.assertIn("Download for Android", page)
        self.assertIn("v1.2.0 · 1.0 MB", page)
        self.assertIn("SHA-256 ", page)
        self.assertIn("What's new in 1.2.0: Spring Update", page)
        self.assertEqual(json.loads(self.read("games.json"))[0]["version"], "1.2.0")

    def test_csp_on_every_page(self):
        self.add_game("example", privacy="# Privacy\n\nNo tracking.\n")
        self.add_game("plain", {"release": None})
        self.build()
        pages = self.all_pages()
        self.assertEqual(len(pages), 5)  # index, 404, example, example/privacy, plain
        meta = f'<meta http-equiv="Content-Security-Policy" content="{site.CSP}">'
        self.assertEqual(site.CSP, "default-src 'none'; img-src 'self'; style-src 'self'; "
                                   "base-uri 'none'; form-action 'none'")
        for path in pages:
            with self.subTest(path=path):
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                self.assertIn(meta, text)
                self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1">', text)
                self.assertIn('<html lang="en">', text)
                self.assertNotIn("<script", text)
                self.assertNotIn(" style=", text)

    def test_privacy_page_optional(self):
        self.add_game("example", privacy="# Privacy policy\n\n- **Offline.** Yes.\n\n[Contact](https://s96games.github.io/)\n")
        self.add_game("plain", {"release": None})
        self.build()
        self.assertTrue(os.path.isfile(os.path.join(self.out, "example", "privacy", "index.html")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "plain", "privacy")))
        self.assertIn('href="privacy/"', self.read("example/index.html"))
        self.assertNotIn('href="privacy/"', self.read("plain/index.html"))
        privacy = self.read("example/privacy/index.html")
        self.assertIn("<h1>Privacy policy</h1>", privacy)
        self.assertIn("<strong>Offline.</strong>", privacy)
        self.assertIn('<a href="https://s96games.github.io/">Contact</a>', privacy)
        self.assertIn('href="../accent.css"', privacy)
        self.assertFalse(os.path.exists(os.path.join(self.out, "example", "privacy.md")))

    def test_alt_text_and_only_the_apk_leaves_the_site(self):
        self.add_game("example")
        self.add_game("plain", {"release": None})
        self.build()
        for path in self.all_pages():
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for alt in re.findall(r"<img [^>]*>", text):
                self.assertRegex(alt, r'alt="[^"]+"', (path, alt))
            links = re.findall(r'(?:href|src)="(https?://[^"]+)"', text)
            for link in links:
                self.assertEqual(link, "https://dl.example.test/example/apk/Example-v1.2.0.apk", path)

    def test_moved_game_forwards_its_pages(self):
        self.add_game("newname", {"name": "New Name"})
        with open(os.path.join(self.site, "moved.json"), "w", encoding="utf-8") as f:
            json.dump({"oldname": "newname"}, f)
        self.build()
        page = self.read("oldname/index.html")
        self.assertIn('<meta http-equiv="refresh" content="0; url=../newname/">', page)
        self.assertIn('href="https://s96games.github.io/newname/"', page)
        self.assertIn("New Name has moved", page)
        privacy = self.read("oldname/privacy/index.html")
        self.assertIn('url=../../newname/privacy/', privacy)
        self.assertNotIn("oldname", self.read("games.json"), "the old slug is not listed as a game")

    def test_moved_rules(self):
        self.add_game("newname")
        self.add_game("still")
        cases = [
            ({"still": "newname"}, "still has games/still/"),
            ({"gone": "missing"}, "there is no games/missing/"),
            ({"Bad Slug": "newname"}, "slugs must match"),
            ({"a1": "newname", "newname": "still"}, "still has games/newname/"),
        ]
        for moved, want in cases:
            with open(os.path.join(self.site, "moved.json"), "w", encoding="utf-8") as f:
                json.dump(moved, f)
            errors = [m for _, m in site.check_site(self.site)]
            self.assertTrue(any(want in m for m in errors), f"{moved}: {errors}")
            with self.assertRaises(site.BuildError):
                self.build()
        with open(os.path.join(self.site, "moved.json"), "w", encoding="utf-8") as f:
            f.write("[1]")
        self.assertTrue(any("unreadable" in m for _, m in site.check_site(self.site)))

    def test_accent_css(self):
        self.assertIn("--accent: #3f7a2e; --on-accent: #ffffff;", site.accent_css("#3f7a2e"))
        self.assertIn("--on-accent: #111111;", site.accent_css("#f0e68c"))
        self.add_game("example", {"accent": "#f0e68c"})
        self.build()
        self.assertIn("--on-accent: #111111", self.read("example/accent.css"))

    def test_build_refuses_invalid_data(self):
        self.add_game("example", {"order": 1000})
        with self.assertRaises(site.BuildError) as ctx:
            self.build()
        self.assertIn("above maximum 999", str(ctx.exception))

    def test_extra_games_preview_and_collisions(self):
        extra = os.path.join(self.tmp, "extra")
        self.add_game("example", base=extra)
        self.add_game("example", base=self.site)
        with self.assertRaises(site.BuildError):
            self.build(extra=[extra])
        shutil.rmtree(os.path.join(self.site, "games", "example"))
        self.add_game("preview", base=extra)
        self.build(extra=[extra])
        self.assertTrue(os.path.isfile(os.path.join(self.out, "preview", "index.html")))

    def test_home_page_without_games(self):
        self.build()
        self.assertIn("No games are listed yet.", self.read("index.html"))
        self.assertEqual(json.loads(self.read("games.json")), [])

    def test_static_files_and_404(self):
        self.build()
        self.assertTrue(os.path.isfile(os.path.join(self.out, "static", "site.css")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "static", "favicon.svg")))
        self.assertIn("Page not found", self.read("404.html"))


class MinimdTests(unittest.TestCase):
    def test_escapes_and_links(self):
        out = minimd.to_html("<b>x</b> **bold** [site](https://s96games.github.io/)\n[bad](javascript:alert(1))")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", out)
        self.assertIn("<strong>bold</strong>", out)
        self.assertIn('<a href="https://s96games.github.io/">site</a>', out)
        self.assertNotIn("href=\"javascript", out)
        self.assertIn("[bad](javascript:alert(1))", out)

    def test_bold_and_links_nest(self):
        # Before: "**[a](https://x.test/**)" gave <strong><a href="https://x.test/</strong>">.
        cases = {
            "**[a](https://x.test/**)": '**<a href="https://x.test/**">a</a>',
            "**a [b**](https://x.test)": '**a <a href="https://x.test">b**</a>',
            "[**b** c](https://x.test/)": '<a href="https://x.test/"><strong>b</strong> c</a>',
            "[a](https://x.test/?a=1&b=2)": '<a href="https://x.test/?a=1&amp;b=2">a</a>',
            '[a](https://x.test/a"b)': "[a](https://x.test/a&quot;b)",
            "[a](https://x.test/<b>)": "[a](https://x.test/&lt;b&gt;)",
            "[a](http://x.test/)": "[a](http://x.test/)",
            "[a](//x.test/)": "[a](//x.test/)",
        }
        for src, expect in cases.items():
            with self.subTest(src=src):
                out = minimd.inline(src)
                self.assertEqual(out, expect)
                stack = []
                for tag in re.findall(r"<(/?)(strong|a)\b", out):
                    if tag[0]:
                        self.assertEqual(stack.pop(), tag[1], out)
                    else:
                        stack.append(tag[1])
                self.assertEqual(stack, [], out)
                self.assertNotRegex(out, r'href="[^"]*<', out)

    def test_blocks(self):
        out = minimd.to_html("# A\n\n## B\n\n### C\n\nline one\nline two\n\n- one\n- **two**\n\n#### not a heading")
        self.assertIn("<h1>A</h1>", out)
        self.assertIn("<h2>B</h2>", out)
        self.assertIn("<h3>C</h3>", out)
        self.assertIn("<p>line one line two</p>", out)
        self.assertIn("<ul><li>one</li><li><strong>two</strong></li></ul>", out)
        self.assertIn("<p>#### not a heading</p>", out)
        self.assertEqual(minimd.to_html(""), "")


WORKFLOWS = os.path.join(ROOT, ".github", "workflows")


class WorkflowTests(unittest.TestCase):
    """Text checks on the workflows (stdlib only, no YAML parser needed)."""

    def read_workflows(self):
        texts = {}
        for name in sorted(os.listdir(WORKFLOWS)):
            with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
                texts[name] = f.read()
        return texts

    def test_every_action_is_sha_pinned_with_a_version_comment(self):
        uses = re.compile(r"^\s*(?:- )?uses: (\S+)(.*)$", re.M)
        found = 0
        for name, text in self.read_workflows().items():
            for target, rest in uses.findall(text):
                found += 1
                self.assertRegex(target, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", (name, target))
                self.assertRegex(rest, r"^\s*# v\d+\.\d+\.\d+\s*$", (name, target, rest))
        self.assertGreaterEqual(found, 5)

    def test_no_scheduled_jobs(self):
        for name, text in self.read_workflows().items():
            self.assertNotIn("schedule:", text, name)

    def test_check_job_is_named_site_check(self):
        text = self.read_workflows()["check.yml"]
        self.assertRegex(text, r"(?m)^  site-check:\n    name: site-check$")

    def test_pages_deploys_only_from_main(self):
        text = self.read_workflows()["pages.yml"]
        self.assertRegex(text, r"(?m)^on:\n  push:\n    branches: \[main\]\n  workflow_dispatch:\n")
        jobs = text.split("\njobs:\n", 1)[1]
        for job in ("build", "deploy"):
            block = re.search(rf"(?ms)^  {job}:\n(.*?)(?=^  \S|\Z)", jobs).group(1)
            self.assertIn("    if: github.ref == 'refs/heads/main'\n", block, job)
        deploy = re.search(r"(?ms)^  deploy:\n(.*)", jobs).group(1)
        self.assertIn("    permissions:\n      pages: write\n      id-token: write\n", deploy)
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\n")

    def test_check_runs_on_pull_request_with_mains_tools(self):
        text = self.read_workflows()["check.yml"]
        self.assertNotIn("pull_request_target", text)
        self.assertRegex(text, r"(?m)^on:\n  pull_request:\n    branches: \[main\]\n")
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\n")
        self.assertNotRegex(text, r"(?m)^ +permissions:")       # no job widens it
        self.assertEqual(text.count("persist-credentials: false"), 2)
        self.assertIn("TOOLS=base/tools\n", text)
        self.assertIn("[ -f base/tools/site.py ] || TOOLS=pr/tools\n", text)
        # Event data reaches the script through env only, never interpolated into run:
        runs = re.findall(r"(?ms)run: \|\n(.*?)(?=^\s*- name:|\Z)", text)
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertNotIn("${{", run)

    def test_deploy_kit_header_and_version(self):
        with open(os.path.join(ROOT, "deploy-kit", "VERSION"), encoding="utf-8") as f:
            version = f.read().strip()
        self.assertEqual(version, "1")
        with open(os.path.join(ROOT, "deploy-kit", "site-deploy.sh"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env bash")
        self.assertEqual(lines[1], f"# site-deploy v{version}")

    def test_deploy_kit_is_the_reviewed_script(self):
        # The copy reviewed in the game repo: an explicit lease from ls-remote (the shallow
        # single-branch clone has no tracking ref) and only an OPEN pull request is reused.
        path = os.path.join(ROOT, "deploy-kit", "site-deploy.sh")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('LEASE="$(git ls-remote origin "refs/heads/$BRANCH" | cut -f1)"', text)
        self.assertIn('--force-with-lease="refs/heads/$BRANCH:$LEASE" origin "HEAD:refs/heads/$BRANCH"', text)
        self.assertIn("select(.state == \"OPEN\") | .url", text)
        self.assertNotRegex(text, r"--force-with-lease origin HEAD")
        self.assertTrue(os.access(path, os.X_OK))
        subprocess.run(["bash", "-n", path], check=True)


if __name__ == "__main__":
    unittest.main()
