#!/usr/bin/env python3
"""Org site tool (python3 stdlib only). Doc 20 §4.3.

    python3 tools/site.py check --root . [--base-sha SHA --head-ref REF --author LOGIN]
    python3 tools/site.py build --root . --out _site [--extra-games DIR]

check validates every games/<slug>/ folder: game.json against schema/game.schema.json,
slug == folder name, referenced files exist, and file names, types and sizes. With
--base-sha it also applies the path rules for pull requests (see check_site) and, for
each changed game with a release, asks the download server for the APK (the only network use).
Errors print as ::error annotations; exit status 1 when there are any.

build checks the sites first (so it renders only valid data), then writes the static site:
index.html, games.json, 404.html, static/, and per game <slug>/index.html, <slug>/accent.css,
<slug>/icon.png, <slug>/shots/*, plus <slug>/privacy/index.html when privacy.md exists.
--extra-games DIR adds DIR/games/* (for previews such as the game repo's release_data output).

moved.json (optional, at the root) renames a game's address: {"old-slug": "new-slug"}. build
writes <old>/index.html and <old>/privacy/index.html that forward to the new pages, so old links
keep working. check refuses an old slug that is still a games/ folder, a new slug that isn't one,
and chains (a new slug that is itself moved).
"""
import argparse
import html
import json
import os
import re
import shutil
import string
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import minimd  # noqa: E402
import minischema  # noqa: E402

SCHEMA_PATH = os.path.join(ROOT, "schema", "game.schema.json")
TEMPLATES = os.path.join(ROOT, "templates")
STATIC = os.path.join(ROOT, "static")
CSP = "default-src 'none'; img-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'"
BOT_LOGIN = "s96games-site-deployer[bot]"
DEPLOY_REF = re.compile(r"^deploy/([a-z0-9-]+)-v\d+\.\d+\.\d+$")
SLUG = re.compile(r"^[a-z0-9-]{2,32}$")
APK_URL = re.compile(r"^https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~%-]+)*"
                     r"/(?P<slug>[a-z0-9-]{2,32})/apk/[A-Za-z0-9][A-Za-z0-9._-]*-v(?P<version>\d+\.\d+\.\d+)\.apk\Z")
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
    rel = data.get("release")
    if isinstance(rel, dict) and isinstance(rel.get("apkUrl"), str) and isinstance(rel.get("version"), str):
        problem = apk_url_problem(rel["apkUrl"], slug, rel["version"])
        if problem:
            errors.append((game_json, f"release.apkUrl {problem}"))
    privacy = os.path.join(game_dir, "privacy.md")
    if os.path.isfile(privacy) and not os.path.islink(privacy):
        try:
            with open(privacy, encoding="utf-8") as f:
                minimd.to_html(f.read())
        except (OSError, ValueError) as e:
            errors.append((f"games/{slug}/privacy.md", f"does not render: {e}"))
    for ref in refs:
        if not _inside(game_dir, ref):
            errors.append((game_json, f"referenced file {ref!r} is outside games/{slug}/"))
        elif not os.path.isfile(os.path.join(game_dir, ref)):
            errors.append((game_json, f"referenced file {ref!r} is missing"))
    return data


def _inside(game_dir, ref):
    """True when ref is a plain relative path that stays inside game_dir (no "..", no symlink out)."""
    if os.path.isabs(ref) or "\\" in ref or any(part in ("", ".", "..") for part in ref.split("/")):
        return False
    base = os.path.realpath(game_dir)
    return os.path.realpath(os.path.join(game_dir, ref)).startswith(base + os.sep)


def apk_url_problem(url, slug, version):
    """None when url is the R2 key of this game's APK (doc 20 §3): https://<host>[/<path>]/<slug>/apk/<Name>-v<version>.apk,
    with no user info, port, query, fragment, "..", backslash or space. Otherwise what is wrong."""
    m = APK_URL.match(url)
    if not m or ".." in url:
        return (f"must look like https://<download host>/{slug}/apk/<Name>-v{version}.apk "
                "(no user info, port, query, fragment or \"..\")")
    if m.group("slug") != slug:
        return f"is under /{m.group('slug')}/, not this game's /{slug}/"
    if m.group("version") != version:
        return f"names v{m.group('version')}, but release.version is {version}"
    return None


def fetch_apk_head(url):
    """(status, Content-Length) from a HEAD request with curl. Raises OSError if curl cannot run."""
    proc = subprocess.run(["curl", "-fsSI", "--max-time", "20", "--proto", "=https", url],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise OSError(f"curl exit {proc.returncode}")
    statuses = re.findall(r"^HTTP/\S+ (\d{3})", proc.stdout, re.M)
    lengths = re.findall(r"^content-length:\s*(\d+)\s*$", proc.stdout, re.M | re.I)
    return (int(statuses[-1]) if statuses else None, int(lengths[-1]) if lengths else None)


def _changed_paths(root, base_sha):
    # -z: paths come unquoted, exactly as committed (git would quote unusual names otherwise).
    proc = subprocess.run(["git", "-C", root, "diff", "-z", "--name-only", "--no-renames", f"{base_sha}...HEAD"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git diff against {base_sha} failed: {proc.stderr.strip()}")
    return [p for p in proc.stdout.split("\0") if p]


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
    if os.path.islink(games_dir):
        errors.append(("games", "games/ must be a folder, not a symbolic link"))
    elif os.path.isdir(games_dir):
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
        before = len(errors)
        _check_files(root, slug, game_dir, errors)
        data = _check_game(root, slug, game_dir, errors)
        # The download server is asked only about valid data, so no unchecked text reaches curl.
        datas[slug] = data if len(errors) == before else None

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
    errors += check_moved(root, set(slugs))
    return errors


# --- build ----------------------------------------------------------------------------------

class BuildError(Exception):
    pass


def esc(text):
    return html.escape(str(text), quote=True)


def rich(text):
    """Escaped text with **bold** (only used in hero.lead and feature/highlight bodies)."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(text))


def _template(name):
    with open(os.path.join(TEMPLATES, name + ".html"), encoding="utf-8") as f:
        return string.Template(f.read())


def _page(title, description, root, body, footer_nav="", extra_head=""):
    return _template("base").substitute(
        csp=CSP,  # a constant with quotes but no markup, emitted as the spec writes it
        title=esc(title),
        description=esc(description),
        root=root,
        brand_href=root or "./",
        head_extra=extra_head,
        body=body,
        footer_nav=footer_nav,
    )


def _luminance(hex_color):
    channels = []
    for i in (1, 3, 5):
        c = int(hex_color[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def accent_css(accent):
    """The game's accent as a stylesheet (the CSP forbids inline styles). Text on it is white or near-black, whichever has the higher contrast."""
    lum = _luminance(accent)
    white = 1.05 / (lum + 0.05)
    black = (lum + 0.05) / 0.05
    on = "#ffffff" if white >= black else "#111111"
    return f":root {{ --accent: {accent}; --on-accent: {on}; }}\n"


def _download(rel):
    if rel is None:
        return ('<p class="soon"><strong>Coming soon.</strong> '
                'The download appears here with the first release.</p>')
    mb = f"{rel['sizeBytes'] / 1048576:.1f} MB"
    return (
        f'<p><a class="btn" href="{esc(rel["apkUrl"])}" download>'
        f'<span>Download for Android</span>'
        f'<span class="btn-sub">v{esc(rel["version"])} · {mb}</span></a></p>'
        f'<p class="meta">Android {rel["minAndroid"]}+ · SHA-256 {esc(rel["sha256"][:16])}…</p>'
        f'<details class="hash"><summary>Full SHA-256</summary>'
        f'<p><code>{esc(rel["sha256"])}</code></p></details>'
    )


def _whats_new(rel):
    if rel is None:
        return ""
    sections = {}
    for card in rel["highlights"]:
        sections.setdefault(card["section"], []).append(card)
    title = f'What\'s new in {esc(rel["version"])}' + (f': {esc(rel["name"])}' if rel["name"].strip() else "")
    parts = [f'<section aria-labelledby="news-h"><h2 id="news-h">{title}</h2>']
    for section, cards in sections.items():
        parts.append(f"<h3>{esc(section)}</h3><ul class=\"cards\">")
        for card in cards:
            parts.append(f'<li class="card"><h4>{esc(card["title"])}</h4>'
                         f'<p>{rich(card["body"])}</p></li>')
        parts.append("</ul>")
    parts.append("</section>")
    return "".join(parts)


def _features(features):
    if not features:
        return ""
    cards = "".join(
        f'<li class="card"><p class="emoji" aria-hidden="true">{esc(f["emoji"])}</p>'
        f'<h3>{esc(f["title"])}</h3><p>{rich(f["body"])}</p></li>'
        for f in features)
    return (f'<section aria-labelledby="features-h"><h2 id="features-h">Features</h2>'
            f'<ul class="cards features">{cards}</ul></section>')


def _screenshots(shots):
    if not shots:
        return ""
    items = "".join(
        f'<li><img src="{esc(s["src"])}" width="{s["w"]}" height="{s["h"]}" '
        f'loading="lazy" alt="{esc(s["alt"])}"></li>' for s in shots)
    return (f'<section aria-labelledby="shots-h"><h2 id="shots-h">Screenshots</h2>'
            f'<ul class="shots" tabindex="0" aria-label="Screenshots, scroll sideways">{items}</ul></section>')


def _list_section(heading_id, title, tag, items, extra=""):
    if not items:
        return ""
    lis = "".join(f"<li>{esc(i)}</li>" for i in items)
    return (f'<section aria-labelledby="{heading_id}"><h2 id="{heading_id}">{title}</h2>'
            f'<{tag} class="plain">{lis}</{tag}>{extra}</section>')


def _version_key(version):
    return tuple(int(part) for part in version.split("."))


def _history(history, rel):
    """Earlier versions: the release on the page is not one of them. An empty name shows the version alone."""
    if rel is not None:
        current = _version_key(rel["version"])
        history = [h for h in history if _version_key(h["version"]) < current]
    if not history:
        return ""
    items = "".join(
        f"<li>v{esc(h['version'])}{(': ' + esc(h['name'])) if h['name'].strip() else ''}</li>" for h in history)
    return (f'<section aria-labelledby="hist-h"><h2 id="hist-h">Earlier versions</h2>'
            f'<ul class="plain">{items}</ul></section>')


def render_game(data, has_privacy):
    rel = data["release"]
    hero = data["hero"]
    promises = ""
    if data["promises"]:
        promises = '<ul class="chips">' + "".join(f"<li>{esc(p)}</li>" for p in data["promises"]) + "</ul>"
    privacy_link = '<p><a href="privacy/">Full privacy policy</a></p>' if has_privacy else ""
    body = _template("game").substitute(
        icon=esc(data["icon"]),
        icon_alt=esc(f'{data["name"]} icon'),
        hero_title=esc(hero["title"]),
        tagline=esc(data["tagline"]),
        lead=rich(hero["lead"]),
        download=_download(rel),
        promises=promises,
        whats_new=_whats_new(rel),
        features=_features(data["features"]),
        screenshots=_screenshots(data["screenshots"]),
        # Install steps name the APK of a release ("Download …-v1.2.0.apk below"): none without one.
        install=_list_section("install-h", "Install", "ol", data["install"]) if rel else "",
        privacy=_list_section("privacy-h", "Privacy", "ul", data["privacy"], privacy_link),
        history=_history(data["history"], rel),
    )
    return _page(
        title=f'{data["name"]} · s96games',
        description=data["tagline"],
        root="../",
        body=body,
        footer_nav='<p><a href="../">All games</a></p>',
        extra_head='<link rel="stylesheet" href="accent.css">',
    )


def render_privacy(data, markdown):
    body = _template("page").substitute(
        game_href="../",
        game_name=esc(data["name"]),
        body=minimd.to_html(markdown),
    )
    return _page(
        title=f'Privacy · {data["name"]} · s96games',
        description=f'Privacy policy for {data["name"]}',
        root="../../",
        body=body,
        footer_nav='<p><a href="../../">All games</a></p>',
        extra_head='<link rel="stylesheet" href="../accent.css">',
    )


def render_index(ordered):
    cards = []
    for slug, data in ordered:
        status = f"v{esc(data['release']['version'])}" if data["release"] else "Coming soon"
        cards.append(
            f'<li><a href="{esc(slug)}/"><img src="{esc(slug)}/{esc(data["icon"])}" width="64" height="64" '
            f'alt="{esc(data["name"])} icon"><span class="name">{esc(data["name"])}</span>'
            f'<span class="tagline">{esc(data["tagline"])}</span>'
            f'<span class="status">{status}</span></a></li>')
    if not cards:
        cards.append('<li class="empty">No games are listed yet.</li>')
    body = _template("index").substitute(cards="".join(cards))
    return _page(
        title="s96games",
        description="Games by s96Games. No cookies, no tracking.",
        root="",
        body=body,
    )


def _sorted(items):
    """(slug, (folder, data)) pairs in page order: order, then name, then slug."""
    return sorted(items, key=lambda item: (item[1][1]["order"], item[1][1]["name"].casefold(), item[0]))


def _load_games(bases):
    games = {}
    for base in bases:
        gdir = os.path.join(base, "games")
        if not os.path.isdir(gdir):
            continue
        for slug in sorted(os.listdir(gdir)):
            folder = os.path.join(gdir, slug)
            if not os.path.isdir(folder):
                continue
            if slug in games:
                raise BuildError(f"game {slug!r} is in more than one source")
            with open(os.path.join(folder, "game.json"), encoding="utf-8") as f:
                games[slug] = (folder, json.load(f))
    return games


def _copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


def load_moved(root):
    """moved.json as {old: new}, or {} when there is none. Raises ValueError when unreadable."""
    path = os.path.join(root, "moved.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError("moved.json must be an object of slug strings")
    return data


def check_moved(root, slugs):
    """Problems with moved.json, given the game folders that exist."""
    errors = []
    try:
        moved = load_moved(root)
    except (OSError, ValueError) as e:
        return [("moved.json", f"unreadable: {e}")]
    for old, new in moved.items():
        if not SLUG.match(old) or not SLUG.match(new):
            errors.append(("moved.json", f"{old!r} -> {new!r}: slugs must match {SLUG.pattern}"))
        elif old in slugs:
            errors.append(("moved.json", f"{old!r} still has games/{old}/; remove the folder when it moves"))
        elif new not in slugs:
            errors.append(("moved.json", f"{old!r} moves to {new!r}, but there is no games/{new}/"))
        elif new in moved:
            errors.append(("moved.json", f"{old!r} moves to {new!r}, which moves again; point it at the end"))
    return errors


def render_moved(old, new, name, privacy):
    """A page at /<old>/ (or /<old>/privacy/) that forwards to /<new>/ (or its privacy page)."""
    target = f"../../{new}/privacy/" if privacy else f"../{new}/"
    root = "../../" if privacy else "../"
    body = (f'<h1>{esc(name)} has moved</h1>\n'
            f'<p>This page is now at <a href="{target}">s96games.github.io/{esc(new)}/{"privacy/" if privacy else ""}</a>.</p>')
    return _page(
        title=f"{name} has moved · s96games",
        description=f"{name} has a new address",
        root=root,
        body=body,
        extra_head=f'<meta http-equiv="refresh" content="0; url={target}">\n<link rel="canonical" href="https://s96games.github.io/{esc(new)}/{"privacy/" if privacy else ""}">',
    )


def build(root, out, extra_games=()):
    bases = [root, *extra_games]
    problems = []
    for base in bases:
        problems += [f"{f or base}: {m}" for f, m in check_site(base)]
    if problems:
        raise BuildError("\n".join(problems))
    games = _load_games(bases)
    ordered = _sorted(list(games.items()))  # (slug, (folder, data)) in page order

    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    listing = []
    for slug, (folder, data) in ordered:
        gdir = os.path.join(out, slug)
        os.makedirs(gdir)
        _copy(os.path.join(folder, data["icon"]), os.path.join(gdir, data["icon"]))
        for shot in data["screenshots"]:
            _copy(os.path.join(folder, shot["src"]), os.path.join(gdir, shot["src"]))
        with open(os.path.join(gdir, "accent.css"), "w", encoding="utf-8") as f:
            f.write(accent_css(data["accent"]))
        has_privacy = os.path.isfile(os.path.join(folder, "privacy.md"))
        with open(os.path.join(gdir, "index.html"), "w", encoding="utf-8") as f:
            f.write(render_game(data, has_privacy))
        if has_privacy:
            with open(os.path.join(folder, "privacy.md"), encoding="utf-8") as f:
                markdown = f.read()
            os.makedirs(os.path.join(gdir, "privacy"))
            with open(os.path.join(gdir, "privacy", "index.html"), "w", encoding="utf-8") as f:
                f.write(render_privacy(data, markdown))
        listing.append({
            "slug": slug,
            "name": data["name"],
            "tagline": data["tagline"],
            "url": f"{slug}/",
            "version": data["release"]["version"] if data["release"] else None,
        })

    for old, new in load_moved(root).items():
        _, data = games[new]
        for privacy in (False, True):
            folder = os.path.join(out, old, "privacy") if privacy else os.path.join(out, old)
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
                f.write(render_moved(old, new, data["name"], privacy))

    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(render_index([(slug, data) for slug, (_, data) in ordered]))
    with open(os.path.join(out, "games.json"), "w", encoding="utf-8") as f:
        json.dump(listing, f, ensure_ascii=False, indent=1)
        f.write("\n")
    _copy(os.path.join(ROOT, "404.html"), os.path.join(out, "404.html"))
    shutil.copytree(STATIC, os.path.join(out, "static"))
    return len(ordered)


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
    b = sub.add_parser("build", help="render the static site into --out")
    b.add_argument("--root", default=".")
    b.add_argument("--out", default="_site")
    b.add_argument("--extra-games", action="append", default=[], metavar="DIR")
    args = parser.parse_args(argv)
    if args.cmd == "check":
        errors = check_site(args.root, args.base_sha, args.head_ref, args.author)
        for file, message in errors:
            print(annotation(file, message))
        if errors:
            return 1
        games = os.listdir(os.path.join(args.root, "games")) if os.path.isdir(os.path.join(args.root, "games")) else []
        print(f"site check OK: {len(games)} game folder(s)")
    elif args.cmd == "build":
        try:
            count = build(args.root, args.out, args.extra_games)
        except BuildError as e:
            for line in str(e).splitlines():
                print(annotation(None, line))
            return 1
        print(f"built {count} game page(s) into {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
