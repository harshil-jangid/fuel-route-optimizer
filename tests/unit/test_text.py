import pytest

from apps.core.text import collapse_whitespace, compact_city_key, normalize_city_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Big Cabin", "big cabin"),
        ("  New   Castle   ", "new castle"),
        ("Abbeville city", "abbeville"),
        ("Nashville-Davidson metropolitan government (balance)", "nashville davidson"),
        ("St. Louis", "saint louis"),
        ("East St. Louis", "east saint louis"),
        ("South St Paul", "south saint paul"),
        ("Ft. Worth", "fort worth"),
        ("Mt. Jackson", "mount jackson"),
        ("N. Little Rock", "north little rock"),
        ("Cañon City", "canon"),
        ("O'Fallon city", "ofallon"),
    ],
)
def test_normalize_city_name(raw: str, expected: str) -> None:
    assert normalize_city_name(raw) == expected


def test_collapse_whitespace_and_compact_key() -> None:
    assert collapse_whitespace("  I-44,   EXIT  283  ") == "I-44, EXIT 283"
    assert compact_city_key("mc calla") == "mccalla"
    assert compact_city_key("de forest") == "deforest"
