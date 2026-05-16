# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Regex-based cleanup for OCR'd P&ID tag strings.

EasyOCR on SSAFY/SEMES drawings consistently emits the same handful of
character-level confusions:

    O ↔ 0   (shape similarity)  — "ACv179" vs "ACV-179"
    l ↔ 1   (serif free)        — "Avl3"  vs "AV-13"
    I ↔ 1   (narrow)            — "LSI4"  vs "LS-14"
    B ↔ 8   (curves)            — "FS8"   vs "FS8" (correct sometimes)
    Z ↔ 2   (angular)           — "DR2a"  vs "DR2a"
    S ↔ 5                       — rare but seen on small prints
    ' ↔ ` ↔ " (quotation variants get dropped or swapped)

Plus layout-level corruption:

    "ACv179"   → mixed case. Tags are all-caps by convention.
    "MKING TANKA" → space-split within a word (M IXING TANK A).
    "DOrr"     → DO + rr fused; OCR dropped a separator.

This module applies domain-aware regexes to repair common errors, then
optionally matches against a whitelist of P&ID tag patterns (``AV-123``,
``LS-14``, ``FCV-01``) to gate which cleanups are kept.

Returns the cleaned string and a confidence adjustment (higher if the
string now matches a known pattern, lower if we had to force a fix that
might be wrong). Callers can use the adjusted confidence to keep the
original OCR string when our repair is speculative.

Design notes:
  - **Non-destructive** when disabled. ``postprocess_tag`` with
    ``apply_substitutions=False`` only normalises whitespace and case —
    the original string is kept otherwise.
  - **Idempotent**: running the function twice must produce the same
    output.
  - **No hard-coded tag whitelist**: SSAFY uses tags like
    ``LS01``/``ACV179``/``FCV01`` without a consistent separator. The
    pattern list below should be treated as "known good shapes" that
    give a confidence boost when matched, not a mandatory gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Character-level substitutions applied only to tokens that look like a
# tag (letters + digits mixed). We don't touch pure words so that
# legitimate strings like "SUPPLY" / "DRAIN" / "CHEMICAL TANK" pass
# through unchanged.
#
# Keyed on (prev_char_class, next_char_class) where "D" = digit context
# and "A" = alpha context. The substitutions only fire between the
# right character classes.
# Character fixes for tokens that look like a P&ID tag. Tags follow a
# "LETTERS + DIGITS" shape (``AV179``, ``LS14``, ``FCV01``), so any
# letter sitting in the digit-suffix portion of a mixed token is a
# high-confidence OCR error. We bias toward digit→correct and leave
# letters→letter as-is, because empirically EasyOCR confuses digits-as-
# letters far more than letters-as-digits on this font.
LETTER_TO_DIGIT_FIXES: dict[str, str] = {
    "O": "0", "o": "0",
    "l": "1", "I": "1", "i": "1",
    "B": "8",
    "Z": "2",
    "S": "5",  # only applies in the suffix context below
}

# Known SSAFY / general P&ID tag patterns. Used for the "confidence boost"
# signal, not as a hard filter.
#
# Patterns encountered in real SSAFY drawings:
#   AV03, AV13, AV179, ACV179, FCV01, LS01, LS14, FIT01, FS16, FS18,
#   TIE01, TE01, TOV26, DR01, DR11, DR14, NP01, NP02, HT01, P01, P02,
#   XDO1, %%C2.6 (diameter glyph, kept as-is)
TAG_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^(?:AV|ACV|FCV|CV|MV|GATE|TOV|BV)\d+$", re.IGNORECASE),
    re.compile(r"^(?:LS|TE|FS|FIT|TIE|PT|TT|PV|LT|FT)\d+$", re.IGNORECASE),
    re.compile(r"^(?:NP|HT|DR|XD|P)\d+[A-Z]?$", re.IGNORECASE),
    re.compile(r"^CCSS\s*\d+$", re.IGNORECASE),
    # Size annotations like "1/4\"", "2.6", "%%C2.6" (ezdxf escape for Ø)
    re.compile(r"^%%[A-Z]\d+(?:\.\d+)?$"),
    re.compile(r"^\d+/\d+\"?$"),
]


@dataclass
class CleanedTag:
    original: str
    cleaned: str
    matched_pattern: bool
    confidence_delta: float  # -0.2 .. +0.2


def _classify(ch: str) -> str:
    """Return 'A' for letter, 'D' for digit, '_' for anything else."""
    if ch.isalpha():
        return "A"
    if ch.isdigit():
        return "D"
    return "_"


# Known P&ID tag letter-prefixes. When a token starts (case-insensitively)
# with one of these, everything past the prefix is treated as the digit
# suffix — and any letter inside the suffix is a candidate for
# substitution via ``LETTER_TO_DIGIT_FIXES``. Listed longest-first so that
# e.g. ``ACV179`` matches ``ACV`` before ``AV``.
KNOWN_TAG_PREFIXES: tuple[str, ...] = tuple(sorted([
    # valves
    "ACV", "AV", "FCV", "CV", "MV", "GATE", "TOV", "BV", "PV",
    # instrumentation (pressure/temp/flow/level)
    "PT", "TT", "FT", "LT", "PI", "TI", "FI", "LI",
    # SSAFY-specific telemetry labels we saw in real drawings
    "LS", "TE", "FS", "FIT", "TIE",
    # equipment / connection / drain
    "NP", "HT", "DR", "XD", "HX",
    # single-letter (catch last — low priority)
    "P", "T",
], key=lambda s: -len(s)))


def _fix_digit_alpha_mix(token: str) -> str:
    """Swap O→0, l→1, etc. inside the digit-suffix of a P&ID tag.

    Algorithm:
      1. Match the token (case-insensitively) against ``KNOWN_TAG_PREFIXES``.
      2. If matched, split at the prefix boundary. Prefix is uppercased;
         suffix has ``LETTER_TO_DIGIT_FIXES`` applied per-character.
      3. If no prefix matches, leave the token alone — we won't guess at
         unknown vocabulary.

    Examples:
      ``FS16``   → prefix ``FS``, suffix ``"16"`` → ``FS16`` (unchanged)
      ``LSl4``   → prefix ``LS``, suffix ``"l4"`` → ``LS14``
      ``ACvO1``  → prefix ``ACV``, suffix ``"O1"`` → ``ACV01``
      ``XDO1``   → prefix ``XD``, suffix ``"O1"`` → ``XD01``
      ``DOrr``   → no prefix match → untouched
      ``SEMES``  → no prefix match → untouched
    """
    if len(token) <= 1:
        return token
    upper = token.upper()
    for prefix in KNOWN_TAG_PREFIXES:
        if upper.startswith(prefix):
            rest = token[len(prefix):]
            # Require at least one digit-or-letter after prefix (so plain
            # words like "PT" / "CV" on their own aren't treated as tags).
            if not rest:
                return token
            suffix_chars = list(rest)
            for i, c in enumerate(suffix_chars):
                if c in LETTER_TO_DIGIT_FIXES:
                    suffix_chars[i] = LETTER_TO_DIGIT_FIXES[c]
            return prefix + "".join(suffix_chars)
    return token


def _is_mixed_alphanum(token: str) -> bool:
    has_alpha = any(c.isalpha() for c in token)
    has_digit = any(c.isdigit() for c in token)
    return has_alpha and has_digit


def _matches_known_pattern(token: str) -> bool:
    for p in TAG_PATTERNS:
        if p.match(token):
            return True
    return False


def postprocess_tag(text: str, apply_substitutions: bool = True) -> CleanedTag:
    """Clean a single OCR output string with P&ID tag awareness.

    Steps:
      1. Trim whitespace, collapse internal runs of whitespace to a
         single space.
      2. Upper-case letters in tokens that look like tags (mixed
         alpha+digit). Non-tag tokens (plain words like "DRAIN") keep
         their case.
      3. Apply digit/alpha neighbour substitutions to each tag token.
      4. Check each token against ``TAG_PATTERNS`` for a confidence boost.

    The ``confidence_delta`` is:
      * +0.15 if any token matched a known pattern
      * -0.10 if we applied a substitution but didn't match any pattern
      * 0 otherwise (no changes or no patterns involved)
    """
    if not text:
        return CleanedTag(original=text, cleaned=text, matched_pattern=False, confidence_delta=0.0)

    # 1) whitespace normalisation
    normalised = " ".join(text.strip().split())

    if not apply_substitutions:
        matched = any(_matches_known_pattern(t) for t in normalised.split())
        return CleanedTag(
            original=text, cleaned=normalised,
            matched_pattern=matched,
            confidence_delta=0.15 if matched else 0.0,
        )

    # 2 + 3) per-token substitution then case normalisation.
    # IMPORTANT: apply substitutions BEFORE uppercasing so that lowercase
    # look-alikes (``l``, ``o``, ``i``) still hit the fix table. Uppercase
    # ``L`` is not confusable with ``1`` (unlike lowercase ``l``), so we
    # intentionally don't fix ``L``.
    out_tokens: list[str] = []
    any_sub = False
    for token in normalised.split():
        if _is_mixed_alphanum(token):
            fixed = _fix_digit_alpha_mix(token)
            fixed = fixed.upper()
            if fixed != token.upper():
                any_sub = True
            out_tokens.append(fixed)
        else:
            out_tokens.append(token)
    cleaned = " ".join(out_tokens)

    # 4) pattern match gate
    matched = any(_matches_known_pattern(t) for t in out_tokens)
    if matched:
        delta = 0.15
    elif any_sub:
        delta = -0.10  # we changed something but didn't lock onto a pattern
    else:
        delta = 0.0

    return CleanedTag(
        original=text, cleaned=cleaned,
        matched_pattern=matched, confidence_delta=delta,
    )
