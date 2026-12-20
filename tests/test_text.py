import pytest

from core.text import clean_reply


@pytest.mark.parametrize("raw, expected", [
    (None, ""),
    ("", ""),
    ("**Bold** and *italic* and `code`", "Bold and italic and code"),
    ("See [the docs](https://example.com).", "See the docs."),
    ("# Title\nBody", "Title\nBody"),
    ("- one\n- two\n1. three", "one\ntwo\nthree"),
    ("<think>secret reasoning</think>Hello", "Hello"),
    ("Before\n```python\nprint(1)\n```\nAfter", "Before\n\nAfter"),
    ("a\n\n\n\n\nb", "a\n\nb"),
    ("2 * 3 * 4 = 24", "2 * 3 * 4 = 24"),   # lone asterisks are maths, not italics
])
def test_clean_reply(raw, expected):
    assert clean_reply(raw) == expected
