import re
import unicodedata

CONTIGUOUS_US_STATES: frozenset[str] = frozenset(
    {
        "AL",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    }
)

_CENSUS_SUFFIX_RE = re.compile(
    r"\s+(?:charter\s+township|civil\s+township|city\s+and\s+borough|unified\s+government|"
    r"metropolitan\s+government|consolidated\s+government|urban\s+county|"
    r"city|town|village|borough|cdp|municipality|township|ccd|plantation|gore|grant|precinct|"
    r"district|division|parish|county|unorganized|ut)\s*$",
    re.IGNORECASE,
)
_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*")

_ABBREV_ALL: dict[str, str] = {
    "st": "saint",
    "ste": "sainte",
    "ft": "fort",
    "mt": "mount",
    "pt": "port",
}
_ABBREV_FIRST: dict[str, str] = {
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
}


def collapse_whitespace(value: str) -> str:
    return " ".join(value.strip().split())


def normalize_city_name(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    cleaned = collapse_whitespace(_PAREN_RE.sub(" ", ascii_name))
    for _ in range(3):
        stripped = _CENSUS_SUFFIX_RE.sub("", cleaned).strip()
        if stripped == cleaned:
            break
        cleaned = stripped
    lowered = cleaned.lower()
    for ch in ("'", ".", "-", "/", ","):
        lowered = lowered.replace(ch, "" if ch == "'" else " ")
    tokens = lowered.split()
    expanded = [
        _ABBREV_ALL.get(tok, _ABBREV_FIRST.get(tok, tok) if idx == 0 else tok)
        for idx, tok in enumerate(tokens)
    ]
    return " ".join(expanded)


def compact_city_key(name_key: str) -> str:
    return name_key.replace(" ", "")
