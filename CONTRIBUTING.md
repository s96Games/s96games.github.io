# Contributing

- `main` is protected. Nobody pushes to it directly, not even the owners. Every change goes
  through a pull request, and the `site-check` status check must pass before merge.
- Merge with squash.
- Before you open a PR, run `bash tools/dry-run.sh` and make sure it prints `SITE DRY RUN OK`.
- A PR from the deploy bot may only change `games/<slug>/`, where `<slug>` is the slug in its
  `deploy/<slug>-v<version>` branch. Other PRs may change any file. The rules live in
  `tools/site.py` (`check_site`) and are judged by the copy on `main`.
- Do not add JavaScript, web fonts, external scripts, SVG or HTML under `games/`, or
  dependencies. The site is python3 standard library and plain bash.
- Do not paste secrets, keys or tokens anywhere in the repository.
