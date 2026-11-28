"""Shared Rust AST analysis, diagnostics and declarations."""
from __future__ import annotations

import re
from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_rust

PARSER = Parser(Language(tree_sitter_rust.language()))
TYPES = {"struct_item", "enum_item", "trait_item", "union_item", "type_item", "mod_item"}
MEMBERS = {"function_item", "function_signature_item", "const_item", "static_item",
           "field_declaration", "ordered_field_declaration", "associated_type"}
DECLARATIONS = TYPES | MEMBERS
SKIP = {".git", "target", "bin", "obj", ".venv", "node_modules"}
DOC = re.compile(r"^\s*///(?!/)")
SEP = re.compile(r"^(\s*)// ([=-]+)$")
REGION_START = re.compile(r"^(\s*)// region:\s*(\S.*?)\s*$")
REGION_END = re.compile(r"^(\s*)// endregion:\s*(\S.*?)\s*$")
USE = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+([A-Za-z_][\w]*)")

class FileAnalysis:
    def __init__(self, path: Path):
        self.path = path
        self.source = path.read_text(encoding="utf-8-sig")
        self.lines = self.source.splitlines()
        self.raw = self.source.encode("utf-8")
        self.tree = PARSER.parse(self.raw)
        self.diagnostics = []
        self.parse_errors = []
        self.declarations = []
        self.regions = []
        self.nodes = []

    def text(self, node):
        return self.raw[node.start_byte:node.end_byte].decode("utf-8")

    def name(self, node):
        n = node.child_by_field_name("name")
        if n is None:
            n = next((c for c in node.named_children if c.type in
                      {"identifier", "type_identifier", "field_identifier"}), None)
        return self.text(n) if n is not None else "(anonymous)"

    def diagnostic(self, code: str, row: int, message: str, column=1):
        self.diagnostics.append(dict(
            id="RUST-" + code, severity="ERROR",
            line=row + 1, column=column, message=message,
        ))

    def collect_parse_errors(self, node):
        if node.type == "ERROR" or node.is_missing:
            self.parse_errors.append(dict(
                line=node.start_point.row + 1,
                column=node.start_point.column + 1,
                type=node.type,
            ))
        for child in node.children:
            if child.has_error or child.type == "ERROR" or child.is_missing:
                self.collect_parse_errors(child)

    def collect(self, node, trait_public=False, trait_impl=False):
        visibility = next((c for c in node.named_children if c.type == "visibility_modifier"), None)
        explicit_public = bool(visibility and self.text(visibility).strip() == "pub")
        if node.type in DECLARATIONS:
            public = explicit_public or (
                trait_public and node.type not in {"field_declaration", "ordered_field_declaration"}
            )
            self.nodes.append((node, public, trait_impl))
            self.declarations.append(dict(
                kind=node.type, name=self.name(node),
                line=node.start_point.row + 1, public=public,
                documented=self.docs(node.start_point.row) is not None,
            ))
        new_trait = (node.type == "trait_item" and explicit_public)
        # Only the impl's header is examined; a function body can contain "for".
        new_trait_impl = (
            node.type == "impl_item"
            and re.search(r"\bfor\b", self.text(node).split("{", 1)[0]) is not None
        )
        for child in node.named_children:
            if child.type not in {"line_comment", "block_comment", "attribute_item"}:
                self.collect(
                    child,
                    trait_public=new_trait if node.type == "trait_item" else trait_public,
                    trait_impl=new_trait_impl if node.type == "impl_item" else trait_impl,
                )

    def docs(self, row):
        index = row - 1
        # Common single-line Rust attributes are allowed between docs and declaration.
        while index >= 0 and self.lines[index].lstrip().startswith("#["):
            index -= 1
        lower = index if index >= 0 and SEP.fullmatch(self.lines[index]) else None
        if lower is not None:
            index -= 1
        end = index
        while index >= 0 and DOC.match(self.lines[index]):
            index -= 1
        if index == end:
            return None
        upper = index if index >= 0 and SEP.fullmatch(self.lines[index]) else None
        return dict(start=index + 1, end=end, upper=upper, lower=lower)

    def comments(self):
        def visit(node):
            if node.type == "line_comment":
                yield node
            else:
                for child in node.named_children:
                    yield from visit(child)
        yield from visit(self.tree.root_node)

    def report(self, command):
        result = dict(path=str(self.path), parse_errors=self.parse_errors,
                      diagnostics=self.diagnostics)
        if command in {"inspect", "review"}:
            result.update(declarations=self.declarations, regions=self.regions)
        return result
