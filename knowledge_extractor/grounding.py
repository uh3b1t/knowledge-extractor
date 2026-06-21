"""Code-grounding utilities: which identifiers a step's text may reference,
and drift detection between human-written step text and the actual code.

Drift = the step's description mentions an identifier the code doesn't contain
(e.g. a renamed/stale function). These are flags for human/wiki review, not errors."""
import re

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Tokens ignored during drift checks: Python keywords + generic words that appear in
# English-flavored descriptions but aren't code identifiers.
_STOPWORDS = {
    "if", "else", "elif", "for", "while", "in", "and", "or", "not", "is", "as",
    "None", "True", "False", "def", "class", "return", "import", "from", "with",
    "assert", "pass", "step", "test", "self", "cls", "the", "a", "an", "to", "of",
    # common English verbs / fillers in bilingual step descriptions
    "call", "calls", "here", "when", "then", "this", "that", "it", "into", "out",
}


def tokens(text):
    """Latin identifier-like tokens in `text` (empty list if None/empty)."""
    return _TOKEN.findall(text or "")


def identifier_set(step) -> set:
    """All identifiers the step's text/LLM is allowed to reference (derived from its code)."""
    ids = set()
    for op in step.operations:
        if op.call:
            ids.add(op.call)
        if op.assigns:
            ids.add(op.assigns)
        ids.update(tokens(op.code))
    for a in step.asserts:
        ids.update(tokens(a.expr))
        if a.msg:
            ids.update(tokens(a.msg))
    ids.discard("assert")
    return ids


def text_drift(step) -> list:
    """Latin identifier tokens in the step's human text NOT present in its code.
    Suspect: the description references something the code doesn't contain.
    Returns sorted, deduped list; empty means no drift detected."""
    code_ids = identifier_set(step)
    found = set()
    for tok in tokens(step.text):
        if tok in _STOPWORDS:
            continue
        if tok not in code_ids:
            found.add(tok)
    return sorted(found)
