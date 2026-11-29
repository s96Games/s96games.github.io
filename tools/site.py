#!/usr/bin/env python3
"""Org site tool (python3 stdlib only). Doc 20 §4.3.

This file holds the game.json checks. The `check` and `build` commands are added next.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import minischema  # noqa: E402

SCHEMA_PATH = os.path.join(ROOT, "schema", "game.schema.json")


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def validate_game_dir(folder):
    """Errors for one games/<slug>/ folder: game.json against the schema, and slug == folder name."""
    game_json = os.path.join(folder, "game.json")
    try:
        with open(game_json, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return [f"{game_json}: cannot read game.json: {e}"]
    errors = [f"{game_json}: {e}" for e in minischema.validate(data, load_schema())]
    slug = os.path.basename(os.path.normpath(folder))
    if isinstance(data, dict) and data.get("slug") != slug:
        errors.append(f"{game_json}: slug {data.get('slug')!r} must equal the folder name {slug!r}")
    return errors
