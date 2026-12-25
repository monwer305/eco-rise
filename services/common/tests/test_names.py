"""Names people type, as other people will see them."""

from __future__ import annotations

import pytest

from eco_common.names import is_visible_name, visible_name


@pytest.mark.parametrize("name", [
    "Ann", "Zoë O'Neil-Smith", "e\u0301", "李小龙", "أحمد", "Мария", "Σ", "7", "?!", "\U0001f331",
    "\u0639\u0644\u06cc\u200c\u0631\u0636\u0627",  # Persian: Ali-Reza, with a zero-width non-joiner
    "\u0915\u094d\u200d\u0937", "\u0dc1\u0dca\u200d\u0dbb\u0dd3",  # Hindi and Sinhala conjuncts, with a joiner
    "\U0001f468\u200d\U0001f469\u200d\U0001f467", "\u2764\ufe0f", "\U0001f44b\U0001f3fd", "\U0001f1e9\U0001f1ea",
])
def test_names_in_any_script_pass(name):
    assert visible_name(name) == name and is_visible_name(name)


@pytest.mark.parametrize("name", [
    "", " ", "\u200d", "\u200c", "\u3164", "\u2800", "\u115f\u1160\uffa0", "\u0301\ufe0f", "\ue000",  # nothing to see
    "a\x00b", "a\nb", "a\u202eb", "a\u200bb", "a\ufeffb", "a\u2028b", "\ud800", "a\u0378b", "a\uffffb",
])
def test_other_names_are_refused(name):
    with pytest.raises(ValueError):
        visible_name(name)
    assert not is_visible_name(name)


def test_no_name_is_not_a_visible_one():
    assert not is_visible_name(None)
