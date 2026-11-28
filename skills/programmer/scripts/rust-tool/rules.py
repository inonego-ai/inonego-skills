"""Project-specific Rust convention rules, grouped by diagnostic responsibility."""
from __future__ import annotations

import re
from datetime import datetime

from analysis import DOC, REGION_END, REGION_START, SEP, TYPES, FileAnalysis

def visual_width(value):
    return sum(1.5 if "\uac00" <= ch <= "\ud7a3" else 1 for ch in value)


def header_rule(a: FileAnalysis):
    if not a.source.startswith("/* BLOCK_HEADER_BEGIN "):
        a.diagnostic("HEADER-001", 0, "파일 시작에 BLOCK_HEADER가 필요합니다")
        return
    end = a.source.find("BLOCK_HEADER_END */")
    if end < 0:
        a.diagnostic("HEADER-002", 0, "BLOCK_HEADER 종료 마커가 없습니다")
        return
    block = a.source[:end]
    if not re.search(r"(?m)^파일명\s*:\s*" + re.escape(a.path.name) + r"\s*$", block):
        a.diagnostic("HEADER-003", 0, "파일명은 실제 .rs 파일명과 일치해야 합니다")
    date = re.search(r"(?m)^수정일\s*:\s*(\S+)\s*$", block)
    if date is None:
        a.diagnostic("HEADER-004", 0, "수정일 항목이 없습니다")
    else:
        try:
            datetime.strptime(date.group(1), "%Y-%m-%d")
        except ValueError:
            a.diagnostic("HEADER-005", 0, "수정일 형식이 올바르지 않습니다")
    match = re.search(r"(?ms)^# 설명\s*\n(.*?)(?=^# |\Z)", block)
    if not match or not match.group(1).strip():
        a.diagnostic("HEADER-006", 0, "설명 항목에 현재 파일 역할이 필요합니다")


def doc_rule(a: FileAnalysis):
    for node, public, trait_impl in a.nodes:
        # External trait methods inherit their documented contract.
        if trait_impl:
            continue
        block = a.docs(node.start_point.row)
        row = node.start_point.row
        if block is None:
            if public:
                a.diagnostic("DOC-001", row, "공개 선언의 Rustdoc 설명이 필요합니다")
            continue
        doc_block_rule(a, node, block)


def doc_block_rule(a: FileAnalysis, node, block):
    first, last = block["start"], block["end"]
    upper, lower = block["upper"], block["lower"]
    row = node.start_point.row
    summary = []
    for index in range(first, last + 1):
        content = a.lines[index].lstrip()[3:].strip()
        if not content or content.startswith(("#", "~~~", chr(96) * 3)):
            break
        summary.append(content)
    if not summary or not any(x.strip().strip("<br/>").strip() for x in summary):
        a.diagnostic("DOC-006", row, "첫 Rustdoc 단락에 유효한 설명이 필요합니다")
    else:
        width = max(visual_width(a.lines[first + i].lstrip()) for i in range(len(summary)))
        if width >= 80:
            a.diagnostic("DOC-007", row, "요약 시각 폭은 80칸 미만이어야 합니다")
        if len(summary) == 1 and summary[0].startswith("<br/>"):
            a.diagnostic("DOC-009", row, "한 줄 요약에는 <br/>를 넣지 않습니다")

    if upper is None or lower is None:
        a.diagnostic("DOC-002", row, "문서 주석은 상하 구분선으로 감싸야 합니다")
        return

    top_match = SEP.fullmatch(a.lines[upper])
    bottom_match = SEP.fullmatch(a.lines[lower])
    top_indent, top = top_match.groups()
    bottom_indent, bottom = bottom_match.groups()
    expected_symbol = "=" if node.type in TYPES else "-"
    if set(top) != {expected_symbol} or set(bottom) != {expected_symbol}:
        a.diagnostic("DOC-003", row, f"구분선은 {expected_symbol}를 사용해야 합니다")
    if top != bottom or top_indent != bottom_indent:
        a.diagnostic("DOC-004", row, "상하 구분선의 길이·기호·들여쓰기가 다릅니다")
    if len(top) not in (60, 70, 80) or len(bottom) not in (60, 70, 80):
        a.diagnostic("DOC-005", row, "구분선 길이는 60·70·80자만 허용합니다")

    if summary:
        width = max(visual_width(a.lines[first + i].lstrip()) for i in range(len(summary)))
        required = 60 if width < 60 else 70 if width < 70 else 80
        if width < 80 and len(top) != required:
            a.diagnostic("DOC-008", row, f"요약 시각 폭에 맞는 구분선은 {required}자입니다")

    expected_indent = a.lines[row][:len(a.lines[row]) - len(a.lines[row].lstrip())]
    if top_indent != expected_indent or any(
        a.lines[i][:len(a.lines[i]) - len(a.lines[i].lstrip())] != expected_indent
        for i in range(first, last + 1)
    ):
        a.diagnostic("DOC-011", row, "구분선과 문서 주석을 선언과 같은 깊이로 둡니다")

    before = upper - 1
    blanks = 0
    while before >= 0 and not a.lines[before].strip():
        before -= 1
        blanks += 1
    if before >= 0 and a.lines[before].strip().endswith(("}", ";")) and blanks != 1:
        a.diagnostic("DOC-010", row, "이전 멤버와 상단 구분선 사이에 빈 줄 한 줄이 필요합니다")


def region_rule(a: FileAnalysis):
    def owner(comment):
        parent = comment.parent
        while parent is not None and parent.type not in {"source_file", "declaration_list"}:
            parent = parent.parent
        return parent.start_byte if parent is not None else -1

    stack = []
    for node in a.comments():
        row = node.start_point.row
        line = a.lines[row]
        start = REGION_START.fullmatch(line)
        end = REGION_END.fullmatch(line)
        if line.lstrip().startswith("// region:") and not start:
            a.diagnostic("REGION-009", row, "region 이름이 비어 있습니다")
        if start:
            if row + 1 >= len(a.lines) or a.lines[row + 1].strip() or (
                row + 2 < len(a.lines) and not a.lines[row + 2].strip()
            ):
                a.diagnostic("REGION-001", row, "region 시작 뒤 빈 줄 한 줄이 필요합니다")
            if stack:
                a.diagnostic("REGION-011", row, "region 중첩을 피하고 책임을 나눕니다")
            stack.append((row, start.group(1), start.group(2), owner(node)))
        elif end:
            if not stack:
                a.diagnostic("REGION-002", row, "시작하지 않은 region을 종료했습니다")
                continue
            begin, indent, name, begin_owner = stack.pop()
            a.regions.append(dict(name=name, start=begin + 1, end=row + 1))
            if begin_owner != owner(node):
                a.diagnostic("REGION-010", row, "region이 서로 다른 소유 블록에 걸쳐 있습니다")
            if end.group(2) != name:
                a.diagnostic("REGION-003", row, "region 이름이 시작과 종료에서 다릅니다")
            if end.group(1) != indent:
                a.diagnostic("REGION-004", row, "region 시작·종료 들여쓰기가 다릅니다")
            if row == 0 or a.lines[row - 1].strip() or (
                row > 1 and not a.lines[row - 2].strip()
            ):
                a.diagnostic("REGION-005", row, "region 종료 전 빈 줄 한 줄이 필요합니다")
            if not any(a.lines[i].strip() and not a.lines[i].lstrip().startswith(
                ("//", "/*", "*")) for i in range(begin + 1, row)):
                a.diagnostic("REGION-006", begin, "비어 있는 region을 만들지 않습니다")
            if row + 1 < len(a.lines) and a.lines[row + 1].strip() != "}":
                if a.lines[row + 1].strip() or (
                    row + 2 < len(a.lines) and not a.lines[row + 2].strip()
                ):
                    a.diagnostic("REGION-007", row, "region 종료 뒤 빈 줄 한 줄이 필요합니다")
    for begin, _, _, _ in stack:
        a.diagnostic("REGION-008", begin, "닫히지 않은 region입니다")


def use_rule(a: FileAnalysis):
    def visit(node):
        if node.type in {"source_file", "declaration_list"}:
            imports = [c for c in node.named_children if c.type == "use_declaration"]
            previous_group = None
            previous_end = None
            for item in imports:
                match = re.match(
                    r"^(?:pub(?:\([^)]*\))?\s+)?use\s+([A-Za-z_][\w]*)",
                    a.text(item).strip(),
                )
                if not match:
                    continue
                prefix = match.group(1)
                group = 0 if prefix in {"std", "core", "alloc"} else (
                    2 if prefix in {"crate", "super", "self"} else 1
                )
                if previous_group is not None:
                    if group < previous_group:
                        a.diagnostic("USE-001", item.start_point.row,
                                     "use 그룹 순서는 std/core/alloc → 외부 → 로컬입니다")
                    if group != previous_group:
                        gap = item.start_point.row - previous_end - 1
                        if gap != 1:
                            a.diagnostic("USE-002", item.start_point.row,
                                         "use 그룹 사이 빈 줄은 정확히 한 줄입니다")
                previous_group, previous_end = group, item.end_point.row
        for child in node.named_children:
            if child.type in {"source_file", "declaration_list", "mod_item"}:
                visit(child)
    visit(a.tree.root_node)


def naming_rule(a: FileAnalysis):
    def valid(name, style):
        if name == "(anonymous)" or name.startswith("r#") or not name.strip("_"):
            return True
        if style == "pascal":
            return re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) is not None
        if style == "upper":
            return re.fullmatch(r"[A-Z_][A-Z0-9_]*", name) is not None
        return re.fullmatch(r"[a-z_][a-z0-9_]*", name) is not None

    for node, _, trait_impl in a.nodes:
        if trait_impl:
            continue
        kind = node.type
        if kind in {"struct_item", "enum_item", "trait_item", "union_item", "type_item", "associated_type"}:
            style = "pascal"
        elif kind in {"const_item", "static_item"}:
            style = "upper"
        elif kind == "mod_item" or kind in {"field_declaration", "function_item", "function_signature_item"}:
            style = "snake"
        else:
            continue
        name = a.name(node)
        if not valid(name, style):
            a.diagnostic("NAME-001", node.start_point.row,
                         f"{kind}의 이름 {name!r}은 {style} 형식을 따라야 합니다")

    # Enum variants are PascalCase, but the variant descriptions are optional.
    def variants(node):
        if node.type == "enum_variant":
            name = a.name(node)
            if not valid(name, "pascal"):
                a.diagnostic("NAME-001", node.start_point.row,
                             f"enum variant {name!r}는 PascalCase여야 합니다")
        for child in node.named_children:
            if child.type in {"source_file", "mod_item", "declaration_list",
                              "enum_item", "enum_variant_list", "enum_variant"}:
                variants(child)
    variants(a.tree.root_node)


def check(a: FileAnalysis, command="review"):
    if a.tree.root_node.has_error:
        a.collect_parse_errors(a.tree.root_node)
        return
    a.collect(a.tree.root_node)
    region_rule(a)
    if command == "inspect":
        # inspect emits structure only.
        return
    header_rule(a)
    doc_rule(a)
    use_rule(a)
    naming_rule(a)
    a.diagnostics.sort(key=lambda d: (d["line"], d["column"], d["id"]))
