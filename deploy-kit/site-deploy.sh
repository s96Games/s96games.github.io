#!/usr/bin/env bash
# site-deploy v1
# Opens the game page update as a pull request on the site repo (doc 20 §4.5). The release
# workflow runs it with the GitHub App token; the game's own data is in SRC, so the token job
# runs only this reviewed script. Canonical copy: deploy-kit/site-deploy.sh in the site repo.
#   env (required): GH_TOKEN SITE_REPO SLUG GAME_NAME VERSION SRC
#   env (optional): SITE_REMOTE (default https://github.com/$SITE_REPO.git), GH_BIN (gh),
#                   SITE_DRY_RUN=1 (print the gh calls instead of making them), GITHUB_STEP_SUMMARY
set -euo pipefail

fail() { echo "::error title=Page deploy::$*"; exit 1; }
for name in GH_TOKEN SITE_REPO SLUG GAME_NAME VERSION SRC; do
  [ -n "${!name:-}" ] || fail "$name is not set"
done
[[ "$SLUG" =~ ^[a-z0-9-]{2,32}$ ]] || fail "SLUG '$SLUG' is not a game slug"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "VERSION '$VERSION' is not x.y.z"
[ -f "$SRC/games/$SLUG/game.json" ] || fail "$SRC/games/$SLUG/game.json is missing"
SRC="$(cd "$SRC" && pwd)" # absolute: the script works inside its clone of the site repo below
SITE_REMOTE="${SITE_REMOTE:-https://github.com/$SITE_REPO.git}"
GH_BIN="${GH_BIN:-gh}"
BRANCH="deploy/$SLUG-v$VERSION"

gh_run() { # prints the call in a dry run, otherwise makes it
  if [ "${SITE_DRY_RUN:-}" = "1" ]; then
    echo "[dry run] gh $*"
    return 0
  fi
  "$GH_BIN" "$@"
}

W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT

gh_run auth setup-git
git clone -q --depth 1 --branch main "$SITE_REMOTE" "$W/site"
cd "$W/site"
git switch -q -c "$BRANCH"
# A re-deploy of the same version replaces the branch. The lease names the commit the branch
# has now ("" = it must not exist yet): the single-branch clone has no tracking ref for it, so
# a bare --force-with-lease would always refuse ("stale info").
LEASE="$(git ls-remote origin "refs/heads/$BRANCH" | cut -f1)"

rm -rf "games/$SLUG"
mkdir -p games
cp -R "$SRC/games/$SLUG" games/
if [ -z "$(git status --porcelain)" ]; then
  echo "::notice::page already up to date"
  exit 0
fi
git add -A games
GIT_AUTHOR_NAME="s96games-site-deployer[bot]" \
GIT_AUTHOR_EMAIL="s96games-site-deployer[bot]@users.noreply.github.com" \
GIT_COMMITTER_NAME="s96games-site-deployer[bot]" \
GIT_COMMITTER_EMAIL="s96games-site-deployer[bot]@users.noreply.github.com" \
  git commit -q -m "Deploy $GAME_NAME v$VERSION"
git push -q --force-with-lease="refs/heads/$BRANCH:$LEASE" origin "HEAD:refs/heads/$BRANCH"

if [ "${SITE_DRY_RUN:-}" = "1" ]; then
  echo "[dry run] would open or reuse the PR for $BRANCH and enable auto-merge"
  exit 0
fi
# Reuse an open PR only: `gh pr view BRANCH` also finds a merged or closed one (a redeploy of
# the same version), which can't take the new push or auto-merge.
URL="$("$GH_BIN" pr view "$BRANCH" -R "$SITE_REPO" --json url,state \
  -q 'select(.state == "OPEN") | .url' 2>/dev/null || true)"
if [ -z "$URL" ]; then
  URL="$("$GH_BIN" pr create -R "$SITE_REPO" --base main --head "$BRANCH" \
    --title "Deploy $GAME_NAME v$VERSION" \
    --body "Automated page update from the $GAME_NAME release workflow. Touches games/$SLUG/ only.")"
fi
if ! "$GH_BIN" pr merge "$URL" --auto --squash >/dev/null 2>&1; then
  echo "::notice::Auto-merge unavailable; merge $URL by hand after site-check passes."
fi
echo "Page PR: $URL"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "- Page PR for $GAME_NAME v$VERSION: $URL" >> "$GITHUB_STEP_SUMMARY"
fi
