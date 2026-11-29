#!/usr/bin/env python3
"""Org site tool (python3 stdlib only). Doc 20 §4.3.

    python3 tools/site.py check --root . [--base-sha SHA --head-ref REF --author LOGIN]

check validates every games/<slug>/ folder: game.json against schema/game.schema.json,
slug == folder name, referenced files exist, and file names, types and sizes. With
--base-sha it also applies the path rules for pull requests (see check_site) and, for
each changed game with a release, asks the download server for the APK (the only network use).
Errors print as ::error annotations; exit status 1 when there are any.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import minischema  # noqa: E402

SCHEMA_PATH = os.path.join(ROOT, "schema", "game.schema.json")
BOT_LOGIN = "s96games-site-deployer[bot]"
DEPLOY_REF = re.compile(r"^deploy/([a-z0-9-]+)-v\d+\.\d+\.\d+$")
SLUG = re.compile(r"^[a-z0-9-]{2,32}$")
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
ALLOWED_EXT = {".json", ".png", ".webp", ".jpg", ".md"}
FORBIDDEN_EXT = {".svg", ".html", ".htm", ".js"}
MAX_FILE = 512 * 1024
MAX_GAME = 6 * 1024 * 1024


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def validate_game_dir(folder):
    """Messages for one games/<slug>/ folder: game.json against the schema, and slug == folder name."""
    game_json = os.path.join(folder, "game.json")
    try:
        with open(game_json, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return [f"cannot read game.json: {e}"]
    errors = minischema.validate(data, load_schema())
    slug = os.path.basename(os.path.normpath(folder))
    if isinstance(data, dict) and data.get("slug") != slug:
        errors.append(f"slug {data.get('slug')!r} must equal the folder name {slug!r}")
    return errors


def _game_files(root, game_dir):
    """Every file under game_dir as (relative path, absolute path), symlinks reported separately."""
    files, links = [], []
    for dirpath, dirnames, filenames in os.walk(game_dir):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                links.append(rel)
            elif name in filenames:
                files.append((rel, full))
    return files, links


def _check_files(root, slug, game_dir, errors):
    files, links = _game_files(root, game_dir)
    rel_game = f"games/{slug}"
    for rel in links:
        errors.append((rel, "symbolic links are not allowed in games/"))
    total = 0
    for rel, full in sorted(files):
        name = os.path.basename(rel)
        ext = os.path.splitext(name)[1].lower()
        if ext in FORBIDDEN_EXT:
            errors.append((rel, f"{ext} files are not allowed (scripts could ride in them)"))
            continue
        if ext not in ALLOWED_EXT:
            errors.append((rel, f"file type {ext or '(none)'} is not allowed under games/"))
        for part in rel[len(rel_game) + 1:].split("/"):
            if not NAME.match(part):
                errors.append((rel, f"name {part!r} must match {NAME.pattern}"))
                break
        size = os.path.getsize(full)
        total += size
        if size > MAX_FILE:
            errors.append((rel, f"{size} bytes is over the 512 KB file limit"))
    if total > MAX_GAME:
        errors.append((rel_game, f"{total} bytes is over the 6 MB limit for one game"))


def _check_game(root, slug, game_dir, errors):
    game_json = f"games/{slug}/game.json"
    for msg in validate_game_dir(game_dir):
        errors.append((game_json, msg))
    try:
        with open(os.path.join(game_dir, "game.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    refs = []
    if isinstance(data.get("icon"), str):
        refs.append(data["icon"])
    for shot in data.get("screenshots") or []:
        if isinstance(shot, dict) and isinstance(shot.get("src"), str):
            refs.append(shot["src"])
    for ref in refs:
        if not os.path.isfile(os.path.join(game_dir, ref)):
            errors.append((game_json, f"referenced file {ref!r} is missing"))
    return data


def fetch_apk_head(url):
    """(status, Content-Length) from a HEAD request with curl. Raises OSError if curl cannot run."""
    proc = subprocess.run(["curl", "-fsSI", "--max-time", "20", url],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise OSError(f"curl exit {proc.returncode}")
    statuses = re.findall(r"^HTTP/\S+ (\d{3})", proc.stdout, re.M)
    lengths = re.findall(r"^content-length:\s*(\d+)\s*$", proc.stdout, re.M | re.I)
    return (int(statuses[-1]) if statuses else None, int(lengths[-1]) if lengths else None)


def _changed_paths(root, base_sha):
    proc = subprocess.run(["git", "-C", root, "diff", "--name-only", "--no-renames", f"{base_sha}...HEAD"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git diff against {base_sha} failed: {proc.stderr.strip()}")
    return [p for p in proc.stdout.splitlines() if p]


def check_site(root, base_sha=None, head_ref=None, author=None, head_apk=fetch_apk_head):
    """All problems as (file or None, message). An empty list means the site checks pass.

    Pull requests from the deploy bot, and any PR whose branch starts with deploy/, may
    only change games/<slug>/ where <slug> is the one named by the deploy branch
    (deploy/<slug>-v<x.y.z>). Other pull requests may change any path. Every game is
    validated either way.
    """
    errors = []
    games_dir = os.path.join(root, "games")
    slugs = []
    if os.path.isdir(games_dir):
        for name in sorted(os.listdir(games_dir)):
            full = os.path.join(games_dir, name)
            if not os.path.isdir(full) or os.path.islink(full):
                errors.append((f"games/{name}", "games/ holds only game folders"))
                continue
            if not SLUG.match(name):
                errors.append((f"games/{name}", f"folder name must match {SLUG.pattern}"))
                continue
            slugs.append(name)
    datas = {}
    for slug in slugs:
        game_dir = os.path.join(games_dir, slug)
        _check_files(root, slug, game_dir, errors)
        datas[slug] = _check_game(root, slug, game_dir, errors)

    if base_sha:
        changed = _changed_paths(root, base_sha)
        if author == BOT_LOGIN or (head_ref or "").startswith("deploy/"):
            m = DEPLOY_REF.match(head_ref or "")
            if not m:
                errors.append((None, f"branch {head_ref!r} must match deploy/<slug>-v<x.y.z>"))
            else:
                prefix = f"games/{m.group(1)}/"
                outside = [p for p in changed if not p.startswith(prefix)]
                if outside:
                    errors.append((None, f"a deploy for {m.group(1)} may only change {prefix}; "
                                         f"also changed: {', '.join(outside)}"))
        changed_games = sorted({p.split("/")[1] for p in changed if p.startswith("games/") and len(p.split("/")) >= 3})
        for slug in changed_games:
            data = datas.get(slug)
            if not isinstance(data, dict) or not isinstance(data.get("release"), dict):
                continue
            rel = data["release"]
            url, size = rel.get("apkUrl"), rel.get("sizeBytes")
            try:
                status, length = head_apk(url)
            except (OSError, subprocess.TimeoutExpired) as e:
                errors.append((f"games/{slug}/game.json", f"APK check: could not reach {url}: {e}"))
                continue
            if status != 200:
                errors.append((f"games/{slug}/game.json", f"APK {url} answered {status}, expected 200"))
            elif length != size:
                errors.append((f"games/{slug}/game.json",
                               f"APK Content-Length {length} does not match sizeBytes {size}"))
    return errors


def _escape(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotation(file, message):
    where = f" file={_escape(file)}" if file else ""
    return f"::error{where}::{_escape(message)}"


def main(argv):
    parser = argparse.ArgumentParser(prog="site.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="validate games/ (and a pull request's paths)")
    c.add_argument("--root", default=".")
    c.add_argument("--base-sha")
    c.add_argument("--head-ref")
    c.add_argument("--author")
    args = parser.parse_args(argv)
    if args.cmd == "check":
        errors = check_site(args.root, args.base_sha, args.head_ref, args.author)
        for file, message in errors:
            print(annotation(file, message))
        if errors:
            return 1
        games = os.listdir(os.path.join(args.root, "games")) if os.path.isdir(os.path.join(args.root, "games")) else []
        print(f"site check OK: {len(games)} game folder(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
