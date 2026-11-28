"""CLI for the Rust structure and convention analyzer."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

from analysis import SKIP, FileAnalysis
from rules import check


class CLI(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(3, f"TOOL ERROR: {message}\n")


def resolve(inputs):
    paths = set()
    for name in inputs:
        path = Path(name).resolve()
        if not path.exists():
            raise ValueError(f"존재하지 않는 경로: {name}")
        if path.is_file():
            if path.suffix != ".rs":
                raise ValueError(f"Rust 파일이 아닙니다: {name}")
            paths.add(path)
        else:
            for child in path.rglob("*.rs"):
                if child.is_symlink() or any(
                    part in SKIP for part in child.relative_to(path).parts
                ):
                    continue
                paths.add(child.resolve())
    if not paths:
        raise ValueError("검사할 .rs 파일이 없습니다")
    return sorted(paths, key=lambda p: str(p).lower())


def render_text(files):
    for file in files:
        print(f"FILE {file['path']}")
        for item in file.get("declarations", []):
            print(f"  DECL {item['line']} {item['kind']} {item['name']} "
                  f"public={item['public']} documented={item['documented']}")
        for item in file.get("regions", []):
            print(f"  REGION {item['start']}..{item['end']} {item['name']}")
        for item in file["parse_errors"]:
            print(f"  PARSE {item['line']}:{item['column']} {item['type']}")
        for item in file["diagnostics"]:
            print(f"  {item['severity']} {item['id']} {item['line']}:{item['column']} "
                  f"{item['message']}")
        if not file["parse_errors"] and not file["diagnostics"]:
            print("  OK")


def main():
    parser = CLI(description="Inonego Rust structure and convention checker")
    parser.add_argument("command", choices=("inspect", "check", "review"))
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--timing", action="store_true")
    args = parser.parse_args()
    start = perf_counter()
    files = []
    try:
        for path in resolve(args.paths):
            analysis = FileAnalysis(path)
            check(analysis, args.command)
            files.append(analysis.report(args.command))
    except (ValueError, OSError, UnicodeError) as error:
        print(f"TOOL ERROR: {error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"TOOL ERROR: {error}", file=sys.stderr)
        return 4

    if args.format == "json":
        # ASCII escaping is required for Windows pipes with a non-UTF-8 locale.
        print(json.dumps({"command": args.command, "files": files},
                         ensure_ascii=True, indent=2))
    else:
        render_text(files)
    if args.timing:
        print(f"TIMING files={len(files)} total={(perf_counter() - start) * 1000:.2f}ms",
              file=sys.stderr)
    if any(file["parse_errors"] for file in files):
        return 2
    if any(file["diagnostics"] for file in files):
        return 1
    return 0
