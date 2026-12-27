"""Tests for ReleaseCheck pre-release repository auditor."""
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "release-check" / "scripts" / "release_check.py"
spec = importlib.util.spec_from_file_location("release_check", SCRIPT)
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = rc.main(args)
    return code, out.getvalue(), err.getvalue()


def write(root, rel, content):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        p.write_bytes(content)
    else:
        p.write_text(content, encoding="utf-8")
    return p


class ReleaseCheckTests(unittest.TestCase):
    def test_clean_repo_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", '[project]\nname = "a"\nversion = "1.2.0"\n')
            write(root, "pkg/__init__.py", '__version__ = "1.2.0"\n')
            write(root, "README.md", "# A\n")
            write(root, "LICENSE", "MIT\n")
            write(root, ".gitignore", "__pycache__/\n")
            write(root, "CHANGELOG.md", "# Changelog\n\n## [1.2.0] - 2026-12-28\n- Added feature.\n")
            write(root, ".github/workflows/ci.yml", "name: CI\n")
            out = root / "out"
            code, stdout, _ = run(["audit", str(root), "--version", "v1.2.0", "--out", str(out)])
            self.assertEqual(code, 0, stdout)
            for fname in ("release_inventory.csv", "report.json", "report.html"):
                self.assertTrue((out / fname).exists(), fname)

    def test_version_mismatch_across_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", 'version = "1.0.0"\n')
            write(root, "package.json", '{"version": "1.0.1"}')
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            rep = rc.audit_release(root)
            self.assertIn("VERSION_MISMATCH", [i["code"] for i in rep["issues"]])

    def test_target_version_and_changelog_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", 'version = "0.1.0"\n')
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            write(root, "CHANGELOG.md", "## [0.1.0]\n- init\n")
            rep = rc.audit_release(root, expected_version="0.2.0")
            codes = {i["code"] for i in rep["issues"]}
            self.assertIn("TARGET_VERSION_MISMATCH", codes)
            self.assertIn("CHANGELOG_MISSING_VERSION", codes)

    def test_missing_license_readme_and_sensitive_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, ".env", "KEY=1\n")
            write(root, "priv.pem", "x\n")
            rep = rc.audit_release(root)
            codes = {i["code"] for i in rep["issues"]}
            self.assertIn("MISSING_README", codes)
            self.assertIn("MISSING_LICENSE", codes)
            self.assertIn("SENSITIVE_OR_JUNK_FILE", codes)

    def test_large_file_warning_exit_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", 'version = "0.1.0"\n')
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            write(root, ".gitignore", "out/\n")
            write(root, "CHANGELOG.md", "## [0.1.0]\n- ok\n")
            write(root, ".github/workflows/ci.yml", "name: CI\n")
            write(root, "weights.bin", b"0" * 2048)
            code, stdout, _ = run(["audit", str(root), "--max-file-mb", "0.001", "--out", str(root / "out")])
            self.assertEqual(code, 1, stdout)
            rep = json.loads((root / "out" / "report.json").read_text(encoding="utf-8"))
            self.assertIn("LARGE_FILE_IN_REPO", [i["code"] for i in rep["issues"]])

    def test_changelog_placeholder_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = "TO" + "DO"
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            write(root, "CHANGELOG.md", f"## [0.1.0]\n- {marker} write notes\n")
            rep = rc.audit_release(root)
            self.assertIn("CHANGELOG_PLACEHOLDER", [i["code"] for i in rep["issues"]])

    def test_missing_ci_and_gitignore_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            write(root, "CHANGELOG.md", "## [0.1.0]\n- ok\n")
            write(root, "pyproject.toml", 'version = "0.1.0"\n')
            rep = rc.audit_release(root)
            codes = {i["code"] for i in rep["issues"]}
            self.assertIn("MISSING_CI_WORKFLOW", codes)
            self.assertIn("MISSING_GITIGNORE", codes)

    def test_no_version_declared_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            rep = rc.audit_release(root)
            self.assertIn("NO_VERSION_DECLARED", [i["code"] for i in rep["issues"]])

    def test_html_escaping_and_csv_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", 'version = "<script>x</script>"\n')
            rep = rc.audit_release(root)
            html = rc.render_html(rep)
            self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)
            self.assertNotIn("<script>x</script>", html)
            self.assertIn("severity,code,path", rc.render_csv(rep))

    def test_invalid_path_returns_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(["audit", str(Path(tmp) / "missing")])[0], 2)

    def test_binary_artifact_info_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "README.md", "# X\n")
            write(root, "LICENSE", "MIT\n")
            write(root, ".gitignore", "out/\n")
            write(root, "CHANGELOG.md", "## [0.1.0]\n- ok\n")
            write(root, "pyproject.toml", 'version = "0.1.0"\n')
            write(root, ".github/workflows/ci.yml", "name: CI\n")
            write(root, "assets/sample.pdf", b"0" * (120 * 1024))
            code, _, _ = run(["audit", str(root), "--out", str(root / "out")])
            self.assertEqual(code, 0)
            rep = json.loads((root / "out" / "report.json").read_text(encoding="utf-8"))
            self.assertIn("BINARY_ARTIFACT_PRESENT", [i["code"] for i in rep["issues"]])

    def test_demo_reproduces_expected_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code, stdout, _ = run(["audit", str(ROOT / "demo" / "repo"), "--version", "0.2.0", "--out", str(out)])
            self.assertEqual(code, 2, stdout)
            rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
            codes = {i["code"] for i in rep["issues"]}
            for expected in ("VERSION_MISMATCH", "TARGET_VERSION_MISMATCH", "CHANGELOG_MISSING_VERSION",
                             "MISSING_LICENSE", "SENSITIVE_OR_JUNK_FILE", "CHANGELOG_PLACEHOLDER"):
                self.assertIn(expected, codes)


if __name__ == "__main__":
    unittest.main()
