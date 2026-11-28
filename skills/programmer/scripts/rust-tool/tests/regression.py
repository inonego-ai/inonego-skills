"""Regression checks for Rust convention diagnostics."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "rust-tool.py"
EXAMPLE = ROOT / "references" / "rust-examples.md"

def run(path, command="review"):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), command, str(path), "--format", "json"],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode in (0, 1, 2):
        return result.returncode, json.loads(result.stdout)
    raise RuntimeError(result.stderr)

def main():
    source = EXAMPLE.read_text(encoding="utf-8")
    source = source.split(chr(96) * 3 + "rust\n", 1)[1]
    source = source.split("\n" + chr(96) * 3, 1)[0] + "\n"
    with tempfile.TemporaryDirectory(prefix="inonego-rust-convention-") as temp:
        path = Path(temp) / "job_queue.rs"
        def check(name, content, exit_code, expected=None):
            path.write_text(content, encoding="utf-8")
            actual, data = run(path)
            ids = {d["id"] for d in data["files"][0]["diagnostics"]}
            assert actual == exit_code, (name, actual, ids, data["files"][0]["parse_errors"])
            if expected:
                assert expected in ids, (name, expected, ids)
            print("PASS", name)
        check("valid-example", source, 0)
        check("missing-public-doc", source.replace(
            "    /// 대기열의 끝에 새 작업을 추가한다.\n", ""), 1, "RUST-DOC-001")
        check("broken-region-name", source.replace(
            "// endregion: 작업 관리", "// endregion: 다른 관리"), 1, "RUST-REGION-003")
        check("empty-region-name", source.replace(
            "// region: 생성", "// region: "), 1, "RUST-REGION-009")
        check("nested-region", source.replace(
            "    // region: 작업 관리",
            "    // region: 바깥\n\n    // region: 작업 관리"),
            1, "RUST-REGION-011")
        check("cross-scope-region", source +
            "\n// region: 걸침\n\nimpl JobQueue {\n    // endregion: 걸침\n}\n",
            1, "RUST-REGION-010")
        check("missing-block-header", source.replace(
            source.split("*/", 1)[0] + "*/\n", ""), 1, "RUST-HEADER-001")
        check("separator-length", source.replace(
            "// ============================================================", "// " + "=" * 70, 1),
            1, "RUST-DOC-004")
        check("invalid-syntax", source + "\npub fn broken( {\n", 2)
        check("public-field-doc", source.replace("jobs: VecDeque<String>",
            "pub jobs: VecDeque<String>", 1), 1, "RUST-DOC-001")
        trait = ("\n// " + "=" * 60 + "\n/// 작업을 수행한다.\n// " + "=" * 60
                 + "\npub trait Runner {\n    fn run(&self);\n}\n")
        check("public-trait-member-doc", source + trait, 1, "RUST-DOC-001")
        check("restricted-public-exception", source + "\npub(crate) fn internal() {}\n", 0)
        check("type-naming", source.replace("pub struct JobQueue", "pub struct job_queue"),
              1, "RUST-NAME-001")
        check("method-naming", source.replace("pub fn push(", "pub fn Push("),
              1, "RUST-NAME-001")
        check("use-order", source + "\nuse crate::jobs::Job;\nuse std::fmt;\n",
              1, "RUST-USE-001")
        check("use-group-spacing", source + "\nuse serde::Serialize;\nuse crate::jobs::Job;\n",
              1, "RUST-USE-002")
        check("header-empty-description", source.replace("작업을 선입선출 방식으로 관리한다.", ""),
              1, "RUST-HEADER-006")
        check("separator-symbol", source.replace("// " + "=" * 60,
              "// " + "-" * 60, 1), 1, "RUST-DOC-003")
        check("region-marker-inside-string", source + '\nconst TEXT: &str = r#"// endregion: ghost"#;\n', 0)
        documented_trait = trait.replace("    fn run(&self);",
            "    // " + "-" * 60 + "\n    /// 작업을 실행한다.\n    // "
            + "-" * 60 + "\n    fn run(&self);")
        check("trait-impl-contract", source + documented_trait +
              "\nimpl Runner for JobQueue { fn run(&self) {} }\n", 0)
        path.write_text(source, encoding="utf-8")
        code, data = run(path, "inspect")
        assert code == 0 and data["files"][0]["declarations"]
        print("PASS inspect")
        folder = Path(temp) / "target"
        folder.mkdir()
        (folder / "ignored.rs").write_text("not rust", encoding="utf-8")
        code, data = run(Path(temp), "review")
        assert code == 0 and len(data["files"]) == 1
        print("PASS directory-filter")
    print("SUMMARY 22/22 tests passed")

if __name__ == "__main__":
    main()
