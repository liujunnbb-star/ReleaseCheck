"""ReleaseCheck | offline pre-release checklist & version consistency auditor.

Offline, Python 3.9+ standard library only. Audits a repository directory for
version consistency across pyproject.toml / package.json / __init__.py /
CHANGELOG.md, required release hygiene files (LICENSE, README, .gitignore, CI),
draft placeholders in release notes, and oversized binary files. Never runs
target code or modifies git state. Writes release_inventory.csv, report.json,
and report.html.
"""
import argparse
import csv
import io
import json
import re
import sys
from html import escape
from pathlib import Path

SEV_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", "dist", "build"}
SEMVER_RE = re.compile(r"\b(\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)\b")
INIT_VER_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
TOML_VER_RE = re.compile(r"""(?m)^\s*version\s*=\s*["']([^"']+)["']""")
CHANGELOG_VER_RE = re.compile(r"(?m)^##\s+\[?v?(\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)\]?")
PLACEHOLDER_RE = re.compile(r"(?i)(?:\b(?:" + "TO" + "DO|" + "TB" + r"D|XXX)\b|" + "待" + "补充)")
BINARY_EXTS = {".zip", ".tar", ".gz", ".7z", ".exe", ".dll", ".so", ".dylib", ".bin", ".pt", ".pth", ".ckpt", ".onnx", ".whl", ".pdf", ".mp4"}


def issue(severity, code, path=None, message="", hint=""):
    return {
        "severity": severity,
        "code": code,
        "path": path,
        "message": message,
        "hint": hint,
    }


def detect_versions(root):
    """Collect declared version strings from standard metadata files."""
    found = []  # list of (rel_path, version)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        m = TOML_VER_RE.search(pyproject.read_text(encoding="utf-8-sig", errors="replace"))
        if m:
            found.append(("pyproject.toml", m.group(1).strip()))

    pkg_json = root / "package.json"
    if pkg_json.is_file():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("version"), str) and data["version"].strip():
                found.append(("package.json", data["version"].strip()))
        except json.JSONDecodeError:
            pass

    for p in sorted(root.rglob("__init__.py")):
        rel_parts = p.relative_to(root).parts
        if any(part in SKIP_DIRS or part in {"tests", "demo"} for part in rel_parts[:-1]):
            continue
        m = INIT_VER_RE.search(p.read_text(encoding="utf-8-sig", errors="replace"))
        if m:
            found.append((p.relative_to(root).as_posix(), m.group(1).strip()))

    return found


def audit_release(target, expected_version=None, max_file_mb=5.0):
    root = Path(target)
    if not root.exists() or not root.is_dir():
        raise ValueError(f"repository directory not found: {root}")

    issues = []
    versions = detect_versions(root)

    # 1. Version consistency & expected version check
    unique_vers = sorted({v for _, v in versions})
    if not versions:
        issues.append(issue(
            "WARN", "NO_VERSION_DECLARED", root.name,
            "no version found in pyproject.toml, package.json, or package __init__.py",
            "Declare an explicit semantic version before tagging a release.",
        ))
    elif len(unique_vers) > 1:
        detail = ", ".join(f"{p}={v}" for p, v in versions)
        issues.append(issue(
            "ERROR", "VERSION_MISMATCH", "version",
            f"conflicting versions declared across files: {detail}",
            "Align version strings across pyproject.toml, package.json, and __init__.py.",
        ))

    target_ver = expected_version.lstrip("v").strip() if expected_version else (unique_vers[0] if len(unique_vers) == 1 else None)
    if expected_version:
        for path, ver in versions:
            if ver != target_ver:
                issues.append(issue(
                    "ERROR", "TARGET_VERSION_MISMATCH", path,
                    f"{path} declares version '{ver}', expected '{target_ver}'",
                    f"Bump {path} to '{target_ver}' before tagging v{target_ver}.",
                ))

    # 2. Required hygiene files
    if not (root / "README.md").is_file():
        issues.append(issue("ERROR", "MISSING_README", "README.md", "missing README.md", "Add README.md with usage and install instructions."))
    if not any((root / n).is_file() for n in ("LICENSE", "LICENSE.md", "LICENSE.txt")):
        issues.append(issue("ERROR", "MISSING_LICENSE", "LICENSE", "missing LICENSE file", "Add an OSI-approved license (e.g. MIT)."))
    if not (root / ".gitignore").is_file():
        issues.append(issue("WARN", "MISSING_GITIGNORE", ".gitignore", "missing .gitignore", "Add .gitignore to keep build/cache artifacts out of git."))

    workflows_dir = root / ".github" / "workflows"
    workflows = sorted(workflows_dir.glob("*.yml")) + sorted(workflows_dir.glob("*.yaml")) if workflows_dir.is_dir() else []
    if not workflows:
        issues.append(issue("WARN", "MISSING_CI_WORKFLOW", ".github/workflows", "no GitHub Actions workflow found", "Add CI tests to verify releases automatically."))

    # 3. CHANGELOG check
    changelog = root / "CHANGELOG.md"
    changelog_versions = []
    if not changelog.is_file():
        issues.append(issue("WARN", "MISSING_CHANGELOG", "CHANGELOG.md", "missing CHANGELOG.md", "Document notable changes per release."))
    else:
        cl_text = changelog.read_text(encoding="utf-8-sig", errors="replace")
        changelog_versions = CHANGELOG_VER_RE.findall(cl_text)
        if target_ver and target_ver not in changelog_versions:
            issues.append(issue(
                "ERROR", "CHANGELOG_MISSING_VERSION", "CHANGELOG.md",
                f"CHANGELOG.md has no section for version '{target_ver}'",
                f"Add a '## [{target_ver}]' entry summarizing release changes.",
            ))
        if PLACEHOLDER_RE.search(cl_text):
            issues.append(issue(
                "WARN", "CHANGELOG_PLACEHOLDER", "CHANGELOG.md",
                "CHANGELOG.md contains unfinished draft placeholder markers",
                "Complete all release note entries before publishing.",
            ))

    # 4. Oversized files & accidental artifact files
    max_bytes = int(max_file_mb * 1024 * 1024)
    large_files = []
    file_count = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        file_count += 1
        rel = p.relative_to(root).as_posix()
        size = p.stat().st_size
        if size > max_bytes:
            large_files.append((rel, size))
            issues.append(issue(
                "WARN", "LARGE_FILE_IN_REPO", rel,
                f"file '{rel}' is {size / (1024*1024):.2f} MB (exceeds {max_file_mb:.1f} MB limit)",
                "Attach large archives/weights to GitHub Releases instead of committing them to git.",
            ))
        if p.name in {".env", ".DS_Store", "Thumbs.db"} or p.suffix.lower() in {".pem", ".key"}:
            issues.append(issue(
                "ERROR", "SENSITIVE_OR_JUNK_FILE", rel,
                f"file '{rel}' should not be committed in a public release",
                "Remove from git and add to .gitignore.",
            ))
        if p.suffix.lower() in BINARY_EXTS and size > 100 * 1024 and not any(part == "demo" for part in rel_parts):
            issues.append(issue(
                "INFO", "BINARY_ARTIFACT_PRESENT", rel,
                f"binary artifact '{rel}' ({size / 1024:.1f} KB) present in repository",
                "Confirm this binary is intentionally versioned.",
            ))

    issues.sort(key=lambda item: (SEV_ORDER[item["severity"]], item.get("path") or "", item["code"]))
    counts = {sev: sum(1 for i in issues if i["severity"] == sev) for sev in SEV_ORDER}
    return {
        "summary": {
            "repo": root.name,
            "target_version": target_ver or "unknown",
            "files_scanned": file_count,
            "version_sources": len(versions),
            "workflows": len(workflows),
            "errors": counts["ERROR"],
            "warnings": counts["WARN"],
            "infos": counts["INFO"],
        },
        "versions": [{"path": p, "version": v} for p, v in versions],
        "changelog_versions": changelog_versions,
        "issues": issues,
    }


def render_csv(report):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["severity", "code", "path", "message", "hint"])
    for i in report["issues"]:
        writer.writerow([i["severity"], i["code"], i.get("path") or "", i["message"], i["hint"]])
    return buf.getvalue()


def render_html(report):
    def h(val):
        return escape(str(val), quote=True)

    s = report["summary"]
    rows = "".join(
        f'<tr><td><span class="badge {h(i["severity"])}">{h(i["severity"])}</span></td>'
        f'<td><code>{h(i["code"])}</code></td><td><code>{h(i.get("path") or "—")}</code></td>'
        f'<td>{h(i["message"])}</td><td>{h(i["hint"])}</td></tr>'
        for i in report["issues"]
    ) or '<tr><td colspan="5">Release checklist passed with zero findings.</td></tr>'
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>ReleaseCheck · Pre-Release Report</title><style>"
        "*{box-sizing:border-box}body{margin:0 auto;padding:5vw 4vw;max-width:1040px;"
        "font:15px/1.55 system-ui,sans-serif;color:#1e2a2d;background:#faf8f2}"
        "header{font:bold 13px/1.2 ui-monospace,Consolas,monospace;letter-spacing:2.4px;color:#0b6158}"
        "h1{font:normal clamp(28px,5vw,44px) Georgia,serif;margin:18px 0 6px}p{color:#58686b}"
        ".cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:22px 0}"
        ".card{background:#fff;border:1px solid #e2ded2;border-radius:10px;padding:14px 16px}"
        ".card b{display:block;font:700 26px/1.1 Georgia,serif;margin-bottom:4px}"
        ".card span{font:600 11px ui-monospace,Consolas,monospace;color:#6a787a}"
        ".card.ERROR b{color:#b23a2a}.card.WARN b{color:#9a6a00}section{margin:30px 0}"
        "h2{font:normal 24px Georgia,serif}"
        "table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2ded2;font-size:14px}"
        "th,td{padding:9px;border-bottom:1px solid #ece8dc;text-align:left;vertical-align:top}"
        "th{background:#f1eee4;font:600 11px ui-monospace,Consolas,monospace;text-transform:uppercase;color:#526265}"
        ".badge{display:inline-block;padding:2px 7px;border-radius:999px;font:700 11px ui-monospace,Consolas,monospace}"
        ".badge.ERROR{background:#f7dfd9;color:#9c2f20}.badge.WARN{background:#f6ecd0;color:#7c5600}"
        ".badge.INFO{background:#e1ebf5;color:#275278}"
        "code{font-family:ui-monospace,Consolas,monospace}"
        ".note{background:#fff;border-left:3px solid #0b6158;padding:12px 16px;margin:18px 0;color:#4c5c5f}"
        ".table-wrap{overflow-x:auto}</style>"
        "<header>◩ &nbsp; RELEASE CHECK &nbsp; / &nbsp; PRE-RELEASE AUDIT</header>"
        "<h1>Is this repository ready to tag and publish?</h1>"
        f"<p>Repo <b>{h(s['repo'])}</b> · target version <b>{h(s['target_version'])}</b> · files <b>{s['files_scanned']}</b></p>"
        f'<div class="cards"><div class="card ERROR"><b>{s["errors"]}</b><span>ERROR</span></div>'
        f'<div class="card WARN"><b>{s["warnings"]}</b><span>WARN</span></div>'
        f'<div class="card"><b>{s["version_sources"]}</b><span>VERSION FILES</span></div>'
        f'<div class="card"><b>{s["workflows"]}</b><span>CI WORKFLOWS</span></div></div>'
        '<section><h2>Findings</h2><div class="table-wrap"><table><thead><tr>'
        "<th>Severity</th><th>Code</th><th>Path</th><th>Finding</th><th>Fix Hint</th>"
        f"</tr></thead><tbody>{rows}</tbody></table></div></section>"
        '<div class="note">Static pre-release hygiene audit only; always run tests and review git diff before tagging.'
        "<br><br>仅做发版前静态卫生检查；打标签前请照常运行完整测试并复核 git diff。</div></html>"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    aud_p = sub.add_parser("audit", help="audit a repository for release readiness")
    aud_p.add_argument("repo", type=Path, help="repository directory")
    aud_p.add_argument("--version", default=None, help="expected release version (e.g. 0.2.0 or v0.2.0)")
    aud_p.add_argument("--max-file-mb", type=float, default=5.0, help="warn on files larger than N MB (default 5.0)")
    aud_p.add_argument("--out", type=Path, default=Path("out"), help="output report directory")
    args = parser.parse_args(argv)
    try:
        report = audit_release(args.repo, expected_version=args.version, max_file_mb=args.max_file_mb)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "release_inventory.csv").write_text(render_csv(report), encoding="utf-8")
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.out / "report.html").write_text(render_html(report), encoding="utf-8")
        s = report["summary"]
        print(f"REPO {s['repo']}  VERSION {s['target_version']}  ERROR {s['errors']}  WARN {s['warnings']}  INFO {s['infos']}")
        for item in report["issues"]:
            print(f"  {item['severity']:<5} {item['code']} {item.get('path') or '-'} — {item['message']}")
        if s["errors"]:
            return 2
        if s["warnings"]:
            return 1
        return 0
    except (OSError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
