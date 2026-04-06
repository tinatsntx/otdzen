import math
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

_CITY_CENTROIDS: dict[tuple[str, str], tuple[float, float]] = {
    ("TX", "allen"): (33.109736, -96.673032),
    ("TX", "arlington"): (32.700708, -97.124691),
    ("TX", "austin"): (30.298622, -97.754134),
    ("TX", "baytown"): (29.76478, -94.967457),
    ("TX", "bedford"): (32.845838, -97.135076),
    ("TX", "boerne"): (29.784938, -98.727949),
    ("TX", "buda"): (30.080402, -97.8557),
    ("TX", "burleson"): (32.516453, -97.327374),
    ("TX", "carrollton"): (32.989386, -96.89994),
    ("TX", "cedar park"): (30.510177, -97.818626),
    ("TX", "cibolo"): (29.570142, -98.217797),
    ("TX", "colleyville"): (32.891478, -97.149747),
    ("TX", "conroe"): (30.328717, -95.4846),
    ("TX", "coppell"): (32.963306, -96.990556),
    ("TX", "cypress"): (29.969111, -95.697168),
    ("TX", "dallas"): (32.793333, -96.766513),
    ("TX", "denton"): (33.217449, -97.141346),
    ("TX", "euless"): (32.849366, -97.078592),
    ("TX", "farmers branch"): (32.927789, -96.878539),
    ("TX", "flower mound"): (33.037891, -97.113381),
    ("TX", "fort worth"): (32.781954, -97.348573),
    ("TX", "frisco"): (33.155427, -96.822596),
    ("TX", "garland"): (32.909826, -96.630334),
    ("TX", "georgetown"): (30.668136, -97.698744),
    ("TX", "grand prairie"): (32.686108, -97.020804),
    ("TX", "grapevine"): (32.934969, -97.075912),
    ("TX", "houston"): (29.785743, -95.388806),
    ("TX", "humble"): (29.988207, -95.264356),
    ("TX", "hurst"): (32.836643, -97.180627),
    ("TX", "irving"): (32.857748, -96.970022),
    ("TX", "katy"): (29.790915, -95.840711),
    ("TX", "kyle"): (29.994118, -97.883322),
    ("TX", "lakeway"): (30.354982, -97.986269),
    ("TX", "league city"): (29.490064, -95.109093),
    ("TX", "leander"): (30.574273, -97.861741),
    ("TX", "lewisville"): (33.050725, -96.974623),
    ("TX", "mckinney"): (33.201125, -96.664161),
    ("TX", "mesquite"): (32.75955, -96.584164),
    ("TX", "missouri city"): (29.562944, -95.535999),
    ("TX", "new braunfels"): (29.699306, -98.115127),
    ("TX", "north richland hills"): (32.86058, -97.219146),
    ("TX", "pasadena"): (29.654996, -95.151055),
    ("TX", "pearland"): (29.555732, -95.323012),
    ("TX", "pflugerville"): (30.447765, -97.602116),
    ("TX", "plano"): (33.050769, -96.747944),
    ("TX", "richardson"): (32.972291, -96.708069),
    ("TX", "rockwall"): (32.918056, -96.43805),
    ("TX", "rosenberg"): (29.549987, -95.821381),
    ("TX", "round rock"): (30.526146, -97.663532),
    ("TX", "rowlett"): (32.915926, -96.548587),
    ("TX", "san antonio"): (29.462809, -98.524635),
    ("TX", "schertz"): (29.563327, -98.250866),
    ("TX", "southlake"): (32.954493, -97.148867),
    ("TX", "spring"): (30.062169, -95.383966),
    ("TX", "sugar land"): (29.592764, -95.633801),
    ("TX", "the colony"): (33.089598, -96.903368),
    ("TX", "the woodlands"): (30.172562, -95.509813),
    ("TX", "tomball"): (30.095078, -95.619678),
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


def _haversine_distance_miles(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> float:
    lat1, lon1 = origin
    lat2, lon2 = destination
    earth_radius_miles = 3958.7613

    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)

    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_miles * c


def city_centroid(state: str | None, city: str | None) -> tuple[float, float] | None:
    normalized_state = normalize_us_state_code(state)
    normalized_city = normalize_city_key(city)
    if normalized_state is None or normalized_city is None:
        return None
    return _CITY_CENTROIDS.get((normalized_state, normalized_city))


def approximate_city_distance_miles(
    origin_state: str | None,
    origin_city: str | None,
    destination_state: str | None,
    destination_city: str | None,
) -> float | None:
    origin_point = city_centroid(origin_state, origin_city)
    destination_point = city_centroid(destination_state, destination_city)
    if origin_point is None or destination_point is None:
        return None
    if origin_point == destination_point:
        return 0.0
    return _haversine_distance_miles(origin_point, destination_point)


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
