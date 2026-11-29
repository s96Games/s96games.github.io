# Deploy kit

`site-deploy.sh` is the script a game repository copies into `tools/ci/site-deploy.sh`. The
game's release workflow runs it with a GitHub App token. It clones this repo, replaces
`games/<slug>/` with the game's page data, and opens a pull request that auto-merges once
`site-check` passes.

- Version: `VERSION` (currently `1`). The script's second line (after the shebang) says `# site-deploy v1`.
- The game repo's copy must be byte-identical to this one (`cmp`).

## What a game repo needs

Secrets (Actions, secrets):

| Name | Value |
|---|---|
| `SITE_APP_PRIVATE_KEY` | the private key (`.pem`) of the `s96games-site-deployer` GitHub App |

Variables (Actions, variables):

| Name | Value |
|---|---|
| `SITE_APP_ID` | the App ID of `s96games-site-deployer` |

The App is installed on this repo only. Its token has Contents and Pull requests read/write.

## Environment the script reads

`GH_TOKEN`, `SITE_REPO` (`s96Games/s96games.github.io`), `SLUG`, `GAME_NAME`, `VERSION`,
`SRC` (the folder holding `games/<slug>/`). Optional: `SITE_REMOTE`, `GH_BIN`,
`SITE_DRY_RUN=1` (print the calls instead of making them), `GITHUB_STEP_SUMMARY`.

## Updating the kit

Change `site-deploy.sh`, bump the `# site-deploy vN` header and `VERSION`, then copy the file
into each game repo. A breaking `game.json` change bumps `schemaVersion`; the site keeps
accepting the old one until every game has moved.
