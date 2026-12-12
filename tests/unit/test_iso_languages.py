"""Unit tests for ISO 639 display-name lookups."""

import pytest
from babel import Locale

from cps import isoLanguages

EN = Locale.parse("en")
FR = Locale.parse("fr")


@pytest.mark.parametrize(
    ("code", "expected_name"),
    [
        ("cie", "Cineni"),
        ("dgh", "Dghwede"),
    ],
)
def test_iso639_3_names_missing_from_translation_table(code, expected_name):
    """Valid ISO 639-3 codes absent from the generated table still resolve."""
    assert isoLanguages.get_language_name(EN, code) == expected_name


def test_translated_table_name_takes_precedence_over_fallback():
    """The generated translations must win over the generic fallback."""
    assert isoLanguages.get_language_name(FR, "eng") == "anglais"
    assert isoLanguages.get_language_name(EN, "ell") == "Greek; Modern (1453-)"


def test_locale_without_fallback_name_uses_english_fallback():
    """A missing code falls back to its ISO 639-3 English name in any locale."""
    assert isoLanguages.get_language_name(FR, "cie") == "Cineni"


@pytest.mark.parametrize(
    ("name", "expected_codes"),
    [
        ("Cineni", ["cie"]),
        ("Dghwede", ["dgh"]),
    ],
)
def test_fallback_names_resolve_to_codes(name, expected_codes):
    """Names supplied by the fallback round-trip back to their codes."""
    assert isoLanguages.get_language_code_from_name(EN, [name]) == expected_codes


def test_fallback_codes_are_valid_for_upload():
    """Codes supplied by the fallback survive upload-mode validation."""
    assert isoLanguages.get_valid_language_codes_from_code(EN, ["cie", "dgh"]) == [
        "cie",
        "dgh",
    ]


def test_unknown_code_still_returns_unknown():
    """The fallback does not make genuinely unknown codes valid."""
    assert isoLanguages.get_language_name(EN, "zzzz") == "Unknown"
