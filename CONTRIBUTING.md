# Contributing

- `main` is protected. Nobody pushes to it directly, not even the owners. Every change goes
  through a pull request, and the `site-check` status check must pass before merge.
- Merge with squash.
- Before you open a PR, run `bash tools/dry-run.sh` and make sure it prints `SITE DRY RUN OK`.
- A PR from the deploy bot, or on any `deploy/` branch, may only change `games/<slug>/`,
  where `<slug>` is the slug in its `deploy/<slug>-v<version>` branch. Other PRs may change
  any file. The rules live in `tools/site.py` (`check_site`) and `schema/`, and `site-check`
  runs the copy on `main`: a PR that changes them is still judged by the old rules, and the
  new ones apply from the next PR after it merges.
- `site-check` runs the workflow file from the PR itself, so review every change to
  `.github/workflows/` by hand before merging (the deploy App cannot change workflows).
- Do not add JavaScript, web fonts, external scripts, SVG or HTML under `games/`, or
  dependencies. The site is python3 standard library and plain bash.
- Do not paste secrets, keys or tokens anywhere in the repository.
