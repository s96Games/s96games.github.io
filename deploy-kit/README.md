# Deploy kit

`site-deploy.sh` is the script a game repository copies into `tools/ci/site-deploy.sh`. The
game's release workflow runs it with a GitHub App token. It clones this repo, replaces
`games/<slug>/` with the game's page data, and opens a pull request that auto-merges once
`site-check` passes.

- Version: `VERSION` (currently `1`). The script's second line (after the shebang) says `# site-deploy v1`.
- The game repo's copy must be byte-identical to this one: `cmp deploy-kit/site-deploy.sh <game repo>/tools/ci/site-deploy.sh`.
- Sunday Acre (formerly Harvest Haven, repo `s96Games/harvesthaven`) is the reference user: `tools/ci/release_data.py`
  writes the data, `.github/workflows/release-v2.yml` (job `site`) runs the script.

## What a game repo needs

The `s96games-site-deployer` GitHub App is installed once, on `s96games.github.io` only
(Contents and Pull requests read/write). A new game repo installs nothing; it only gets the
App's credentials:

| Kind | Name | Value |
|---|---|---|
| Secret | `SITE_APP_PRIVATE_KEY` | the App's private key (`.pem` content) |
| Variable | `SITE_APP_CLIENT_ID` | the App's Client ID (starts with `Iv`) |

It also needs its own download server for the APK (doc 20 §3: `R2_*` secrets and variables,
its own R2 token and its own `<slug>/` prefix in the bucket), because `game.json` links to the
APK there.

The token is minted in the job that runs the script, scoped to this repo:

```yaml
      - name: Create the site app token
        id: app
        uses: actions/create-github-app-token@f418cff399f7aef4c2f0ad47e25ca7a6abbdd6fc # v3.4.0
        with:
          client-id: ${{ vars.SITE_APP_CLIENT_ID }}
          private-key: ${{ secrets.SITE_APP_PRIVATE_KEY }}
          owner: s96Games
          repositories: s96games.github.io
          permission-contents: write
          permission-pull-requests: write

      - name: Open the page PR
        env:
          GH_TOKEN: ${{ steps.app.outputs.token }}
          SITE_REPO: s96Games/s96games.github.io
          SLUG: mygame
          GAME_NAME: My Game
          VERSION: ${{ needs.build.outputs.version }}
          SRC: out/site            # holds games/mygame/
        run: bash tools/ci/site-deploy.sh
```

## The data

`$SRC/games/<slug>/` must pass `site-check` (`python3 tools/site.py check` here):

- `game.json` valid against `schema/game.schema.json`, `slug` equal to the folder name;
- only `.json .png .webp .jpg .md` files, names `^[a-z0-9][a-z0-9._-]*$`, each ≤ 512 KB,
  the folder ≤ 6 MB, no symbolic links;
- `icon` and screenshot `src` are paths inside the folder (no `..`);
- `release` is `null` (the page says "Coming soon" and shows no download or install steps) or
  a release whose `apkUrl` is `https://<host>[/<path>]/<slug>/apk/<Name>-v<version>.apk` with
  `<version>` = `release.version`; for a changed game, `site-check` asks that URL for a 200
  and a `Content-Length` equal to `sizeBytes`, so upload the APK first;
- optional `privacy.md` (UTF-8; headings, paragraphs, `- ` lists, `**bold**`, https links).

Preview the page before a release with
`python3 tools/site.py build --root . --out /tmp/_site --extra-games <folder holding games/>`.

## What the script does

Environment: `GH_TOKEN`, `SITE_REPO`, `SLUG`, `GAME_NAME`, `VERSION`, `SRC`. Optional:
`SITE_REMOTE` (default `https://github.com/$SITE_REPO.git`), `GH_BIN` (default `gh`),
`SITE_DRY_RUN=1` (print the `gh` calls instead of making them), `GITHUB_STEP_SUMMARY`.

1. `gh auth setup-git` (the token never appears in a URL or on a command line), shallow clone
   of `main`, branch `deploy/<slug>-v<version>`.
2. Replace `games/<slug>/` with `$SRC/games/<slug>/`. No change → `::notice::page already up to date`, exit 0.
3. Commit as `s96games-site-deployer[bot]`, push with an explicit lease on the branch's current
   commit (from `git ls-remote`; a re-deploy of the same version replaces the branch).
4. Reuse the branch's PR only while it is open, else open a new one; enable auto-merge
   (squash). If auto-merge is unavailable, a notice asks the owner to merge after `site-check`.

## Updating the kit

Change `site-deploy.sh`, bump the `# site-deploy vN` header and `VERSION`, then copy the file
into each game repo. A breaking `game.json` change bumps `schemaVersion`; the site keeps
accepting the old one until every game has moved.
