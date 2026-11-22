from veritas.domain.evidence import locate_quote

TEXT = "Sara: We need login with email.\nOmar: And a monthly report,\nexported as PDF.\n"


def test_exact_match_returns_offsets():
    start, end = locate_quote(TEXT, "We need login with email.")
    assert TEXT[start:end] == "We need login with email."


def test_whitespace_differences_still_match():
    start, end = locate_quote(TEXT, "monthly report, exported as PDF.")
    assert TEXT[start:end] == "monthly report,\nexported as PDF."


def test_tabs_and_repeated_spaces_still_match():
    text = "It must   work\t\noffline today."
    start, end = locate_quote(text, "must work offline")
    assert text[start:end] == "must   work\t\noffline"


def test_missing_quote_returns_none():
    assert locate_quote(TEXT, "We need single sign-on.") is None


def test_a_partly_right_quote_is_still_rejected():
    assert locate_quote(TEXT, "We need login with email and a password reset.") is None


def test_empty_or_blank_quote_returns_none():
    assert locate_quote(TEXT, "") is None
    assert locate_quote(TEXT, "   \n ") is None


def test_surrounding_whitespace_on_the_quote_is_ignored():
    start, end = locate_quote(TEXT, "  We need login with email.  ")
    assert TEXT[start:end] == "We need login with email."


def test_first_occurrence_wins():
    assert locate_quote("ab cd ab cd", "ab") == (0, 2)


def test_special_characters_are_matched_literally():
    text = "Export as (PDF) or CSV?\nPrice is $5.00 (flat)."
    start, end = locate_quote(text, "Export as\n(PDF) or CSV?")  # forces the whitespace path
    assert text[start:end] == "Export as (PDF) or CSV?"
    assert locate_quote("version 1x0", "version\n1.0") is None  # "." is not a wildcard


def test_non_ascii_text_uses_character_offsets():
    text = "Zoë: we need café support.\nOmar: agreed."
    start, end = locate_quote(text, "need café support")
    assert text[start:end] == "need café support"
