"""Tests for the org site tool (doc 20 §4). Standard library only.

    python3 tools/test_site.py
"""
import copy
import importlib.util
import json
import os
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
            (("screenshots", 0, "w"), 0),
            (("screenshots", 0, "h"), 4001),
            (("install",), ["i"] * 7),
            (("privacy",), ["p" * 301]),
            (("history", 0, "version"), "1.1"),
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
        data["slug"] = "other"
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


if __name__ == "__main__":
    unittest.main()
