import math

# City centres from the 6 dataset cities; used as the default address coordinates.
CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

# Delivery speed used for ETA: 20 km per hour.
SPEED_KMH = 20.0


def city_centre(city: str) -> tuple[float | None, float | None]:
    return CITY_CENTRES.get(city, (None, None))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    # Round up so the quoted ETA never understates the trip.
    return math.ceil(distance_km / SPEED_KMH * 60)


def user_coordinates(user) -> tuple[float, float]:
    if user.lat is not None and user.lng is not None:
        return user.lat, user.lng
    lat, lng = city_centre(user.city or "")
    if lat is None or lng is None:
        raise ValueError("User has no coordinates or known city")
    return lat, lng


def eta_minutes_for(user, restaurant_lat: float, restaurant_lng: float, max_prep: int) -> tuple[int, float]:
    # ETA = max prep_minutes + travel time from the user's address (city centre by default).
    ulat, ulng = user_coordinates(user)
    distance = haversine_km(ulat, ulng, restaurant_lat, restaurant_lng)
    return max_prep + travel_minutes(distance), round(distance, 2)
