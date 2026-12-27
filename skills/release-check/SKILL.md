---
name: release-check
description: "Audit a repository before tagging an open-source release: version consistency across pyproject.toml/package.json/__init__.py/CHANGELOG.md, required LICENSE/README/CI/.gitignore hygiene, unfinished changelog placeholders, sensitive or junk files (.env/.pem/.DS_Store), and oversized binaries. Use for 开源发版体检、版本号一致性、发版清单检查、release checklist, version sync, pre-release audit."
---

# ReleaseCheck

Catch version drift, missing changelog entries, stray `.env` files, and oversized binaries before tagging a public release.

1. Confirm the target repository directory and the intended release version (`--version 0.2.0`).
2. Run the offline pre-release audit:

   ```sh
   python "<skill>/scripts/release_check.py" audit "<repo-dir>" --version 0.2.0 --out "<report-dir>"
   ```

   Outputs: `release_inventory.csv`, `report.json`, `report.html`.
   Exit codes: `0` clean, `1` WARN only, `2` ERROR found or invalid input.
3. Fix ERROR findings first (`VERSION_MISMATCH`, `TARGET_VERSION_MISMATCH`, `CHANGELOG_MISSING_VERSION`, `MISSING_LICENSE`, `MISSING_README`, `SENSITIVE_OR_JUNK_FILE`).
4. Review WARN findings (`LARGE_FILE_IN_REPO`, `CHANGELOG_PLACEHOLDER`, `MISSING_CI_WORKFLOW`, `MISSING_GITIGNORE`). Never run git tag or push without explicit user approval.

See [the checklist reference](references/checklist.md).
