"""Tests for the org site tool (doc 20 §4). Standard library only.

    python3 tools/test_site.py
"""
import copy
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
