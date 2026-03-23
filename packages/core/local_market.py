import re

from packages.core.us_states import normalize_us_state_code

_WORD_RE = re.compile(r"[^a-z0-9]+")

_MARKET_GROUPS: dict[tuple[str, str], set[str]] = {
    ("TX", "dallas_fort_worth"): {
        "allen",
        "arlington",
        "bedford",
        "burleson",
        "carrollton",
        "colleyville",
        "coppell",
        "dallas",
        "denton",
        "euless",
        "farmers branch",
        "flower mound",
        "fort worth",
        "frisco",
        "garland",
        "grapevine",
        "grand prairie",
        "hurst",
        "irving",
        "lewisville",
        "mckinney",
        "mesquite",
        "north richland hills",
        "plano",
        "richardson",
        "rockwall",
        "rowlett",
        "southlake",
        "the colony",
    },
    ("TX", "greater_houston"): {
        "baytown",
        "conroe",
        "cypress",
        "houston",
        "humble",
        "katy",
        "league city",
        "missouri city",
        "pasadena",
        "pearland",
        "rosenberg",
        "spring",
        "sugar land",
        "the woodlands",
        "tomball",
    },
    ("TX", "greater_austin"): {
        "austin",
        "buda",
        "cedar park",
        "georgetown",
        "kyle",
        "lakeway",
        "leander",
        "pflugerville",
        "round rock",
    },
    ("TX", "greater_san_antonio"): {
        "boerne",
        "cibolo",
        "new braunfels",
        "san antonio",
        "schertz",
    },
}


def normalize_market_city(value: str | None) -> str | None:
    if value is None:
        return None
    collapsed = " ".join(part for part in value.strip().split() if part)
    return collapsed or None


def normalize_city_key(value: str | None) -> str | None:
    normalized = normalize_market_city(value)
    if normalized is None:
        return None
    key = _WORD_RE.sub(" ", normalized.lower()).strip()
    return key or None


def local_market_key(state: str | None, city: str | None) -> str | None:
    normalized_state = normalize_us_state_code(state)
    normalized_city = normalize_city_key(city)
    if normalized_state is None or normalized_city is None:
        return None

    for (market_state, market_key), members in _MARKET_GROUPS.items():
        if market_state == normalized_state and normalized_city in members:
            return market_key
    return normalized_city


def cities_share_local_market(state: str | None, left: str | None, right: str | None) -> bool:
    left_key = local_market_key(state, left)
    right_key = local_market_key(state, right)
    if left_key is None or right_key is None:
        return False
    return left_key == right_key

