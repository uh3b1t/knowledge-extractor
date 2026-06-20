"""Parse pytest test files into IR. Approach A — deterministic, pure AST."""
import ast

_SECTIONS = ("测试步骤", "样本点", "预期结果")


def parse_module_docstring(doc_or_src: str) -> dict:
    """Return {section: [lines]} for the three known sections.

    Accepts either a raw docstring text, or source that starts with a triple-quoted
    string (in which case the docstring is extracted via ast)."""
    doc = doc_or_src
    if doc.lstrip().startswith('"""') or doc.lstrip().startswith("'''"):
        try:
            doc = ast.get_docstring(ast.parse(doc_or_src))
        except Exception:
            doc = None
    sections = {s: [] for s in _SECTIONS}
    if not doc:
        return sections
    current = None
    for line in doc.splitlines():
        stripped = line.strip()
        header = _section_header(stripped)
        if header:
            current = header
            continue
        if current and stripped:
            sections[current].append(stripped)
    return sections


def _section_header(stripped):
    for s in _SECTIONS:
        if stripped.startswith(s):
            rest = stripped[len(s):].strip()
            if rest in ("", ":", "："):
                return s
    return None
