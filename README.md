# ReleaseCheck

**Tagging a release with mismatched `pyproject.toml` / `__init__.py` versions, a missing changelog entry, or a stray `.env` file is easy to catch offline.**

ReleaseCheck is an agent skill and offline Python pre-release auditor that verifies semantic version consistency across `pyproject.toml`, `package.json`, `__init__.py`, and `CHANGELOG.md`, checks hygiene files (`LICENSE`, `README.md`, `.gitignore`, CI workflows), flags draft changelog placeholders, detects sensitive/junk files, and alerts on oversized binaries.

## Try it locally

```sh
python skills/release-check/scripts/release_check.py audit demo/repo --version 0.2.0 --out demo/preview
```

The synthetic repo (`demo/repo/`) deliberately plants conflicting versions (`0.2.0` vs `0.1.9`), a missing `0.2.0` changelog section with a placeholder, a missing `LICENSE`, `.gitignore`, and CI workflow, and a stray `.env` file. It reports **5 ERROR, 3 WARN** and exits with code `2`. Outputs: `release_inventory.csv`, `report.json`, `report.html`.

## Use with an agent

Copy `skills/release-check` into `$CODEX_HOME/skills`, `~/.codex/skills`, or `.claude/skills`. Then:

> Use $release-check to audit this repository for version consistency, changelog coverage, hygiene files, and oversized binaries before tagging v0.2.0.

## Scope and limitations

- Offline, Python 3.9+ standard library only; never executes repo code or tags/pushes git commits.
- Complements unit tests and manual `git diff` review before publishing.

## License

MIT. All files in `demo/` are synthetic.
