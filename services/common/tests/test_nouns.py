"""The countable noun of an activity: two short, plain words."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from eco_common.nouns import MAX_NOUN_LENGTH, ActivityNoun, NewActivityNoun


def test_words_are_trimmed_and_keep_their_case():
    noun = ActivityNoun.model_validate({"one": "  bike ride ", "many": "IKEA trips\n"})
    assert noun.model_dump() == {"one": "bike ride", "many": "IKEA trips"}


def test_the_longest_word_fits_after_trimming():
    word = "ü" * MAX_NOUN_LENGTH
    assert ActivityNoun(one=f" {word} ", many=word).one == word


@pytest.mark.parametrize("word", [
    "", "   ", "x" * (MAX_NOUN_LENGTH + 1), None, 1, ["rides"],
    "bike\nrides", "bike\trides", "bike\x00rides", "bike\x85rides", "bike\u2028rides", "bike\u2029rides",
    "bike\u200brides", "\u202ebike rides", "bike\ud800",
])
def test_other_words_are_refused(word):
    for noun in ({"one": word, "many": "rides"}, {"one": "ride", "many": word}):
        with pytest.raises(ValidationError):
            ActivityNoun.model_validate(noun)


@pytest.mark.parametrize("noun", [{}, {"one": "ride"}, {"many": "rides"}, "ride", [], {"one": "ride", "many": "rides", "few": "x"}])
def test_it_is_exactly_two_words(noun):
    with pytest.raises(ValidationError):
        ActivityNoun.model_validate(noun)


@pytest.mark.parametrize("word", ["\u3164", "\u2800", "\ue000", "\u0301", "\u0301\ufe0f"])
def test_words_that_show_as_blank_can_be_read_but_not_written(word):
    for noun in ({"one": word, "many": "rides"}, {"one": "ride", "many": word}):
        assert ActivityNoun.model_validate(noun).model_dump() == noun
        with pytest.raises(ValidationError):
            NewActivityNoun.model_validate(noun)


def test_the_writing_rule_has_all_of_the_reading_one():
    assert NewActivityNoun(one=" bike ride ", many="rides").model_dump() == {"one": "bike ride", "many": "rides"}
    for word in ("", "x" * (MAX_NOUN_LENGTH + 1), "bike\u200brides", "bike\u200drides"):
        with pytest.raises(ValidationError):
            NewActivityNoun(one=word, many="rides")
