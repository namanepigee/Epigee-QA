"""
User manuals carry a lot of text that says nothing about behaviour: contents pages, revision tables, legal notices,
page numbers and running headers. This removes that noise before the text goes to the AI. It only ever removes whole
lines, never rewrites them, and gives the original back untouched if the cleanup would remove too much.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class ManualCleanResult:
    text: str
    originalChars: int
    keptChars: int
    removedLines: int
    skipped: bool  # true when the cleanup was skipped because it would have removed too much


PAGE_NUMBER = re.compile(r"^\s*(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?\s*$", re.I)
DOT_LEADER = re.compile(r"\.{4,}\s*\d{0,4}\s*$|(\s\.){4,}")
LEGAL = re.compile(r"(all rights reserved|©|\(c\)\s*\d{4}|copyright\s+(?:©\s*)?\d{4}|confidential\b.*\bdo not (copy|distribute)|proprietary and confidential|this document is the property of)", re.I)
DROP_HEADING = re.compile(
    r"^\s*(\d+(\.\d+)*[.)]?\s*)?(table of contents|contents|list of (figures|tables)|revision history|document history|version history|change log|"
    r"release notes|copyright( notice)?|legal notice|disclaimer|trademarks?|index|about this (guide|manual|document)|document control)\s*:?\s*$", re.I)
CONTACT_HEADING = re.compile(r"^\s*(\d+(\.\d+)*[.)]?\s*)?(contact( us| details| information)?|customer support|technical support|getting help|support)\s*:?\s*$", re.I)


def _looks_like_list_line(line: str) -> bool:
    t = line.strip()
    if not t:
        return True
    if len(t) > 110:
        return False
    if DOT_LEADER.search(t) or PAGE_NUMBER.search(t):
        return True
    return not re.search(r"[.!?]$", t)  # short line that does not end like a sentence: contents entry, table row, name, date


def clean_user_manual(source: str) -> ManualCleanResult:
    original = re.sub(r"\r\n?", "\n", source)
    lines = original.split("\n")

    # running headers and footers: the same short line repeated again and again
    counts: dict[str, int] = {}
    for l in lines:
        t = l.strip()
        if t and len(t) <= 80:
            counts[t] = counts.get(t, 0) + 1

    def repeated(t: str) -> bool:
        return counts.get(t, 0) >= 4 and not re.match(r"^([-*•]|\d+[.)])\s", t) and not re.search(r"[.!?:]$", t)

    out: list[str] = []
    removed = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        t = line.strip()
        if DROP_HEADING.search(t) or CONTACT_HEADING.search(t):
            # drop the heading and the list-like lines right under it (bounded, so real content is never swallowed)
            cap = 8 if CONTACT_HEADING.search(t) else 150
            n = 0
            removed += 1
            while i + 1 < len(lines) and n < cap and _looks_like_list_line(lines[i + 1]):
                i += 1
                n += 1
                if lines[i].strip():
                    removed += 1
            i += 1
            continue
        if t and (PAGE_NUMBER.search(t) or DOT_LEADER.search(t) or LEGAL.search(t) or repeated(t)):
            removed += 1
            i += 1
            continue
        out.append(re.sub(r"[ \t]+$", "", line))
        i += 1

    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    # safety net: if most of the document disappears the rules misread it, so keep everything
    if len(text) < len(original.strip()) * 0.6:
        return ManualCleanResult(original.strip(), len(original), len(original.strip()), 0, True)
    return ManualCleanResult(text, len(original), len(text), removed, False)
