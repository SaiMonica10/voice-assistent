"""tools/weather.py — current weather from OpenWeatherMap (free key, set WEATHER_API_KEY)."""

from typing import Annotated

import requests

import config
from core.tools import tool

BASE_URL = "https://api.openweathermap.org/data/2.5/weather"


class WeatherError(Exception):
    pass


def fetch_weather(city: str) -> dict:
    """Current weather as a dict. Raises WeatherError with a readable message."""
    if not config.WEATHER_API_KEY:
        raise WeatherError("Weather isn't configured (WEATHER_API_KEY missing).")
    try:
        response = requests.get(
            BASE_URL,
            params={"q": city, "appid": config.WEATHER_API_KEY, "units": "metric"},
            timeout=5,
        )
    except requests.RequestException as e:
        raise WeatherError(f"Weather service unreachable: {e}")

    if response.status_code == 404:
        raise WeatherError(f"City '{city}' not found.")
    if response.status_code == 401:
        raise WeatherError("The OpenWeatherMap key is invalid. Check WEATHER_API_KEY.")
    if not response.ok:
        raise WeatherError(f"Weather service error ({response.status_code}).")

    data = response.json()
    return {
        "city": data.get("name", city),
        "condition": data["weather"][0]["description"],
        "temp_c": round(data["main"]["temp"]),
        "feels_like_c": round(data["main"]["feels_like"]),
        "humidity": data["main"]["humidity"],
        "wind_kmh": round(data["wind"]["speed"] * 3.6),
        "visibility_km": round(data.get("visibility", 0) / 1000, 1),
    }


@tool(
    f"Get the current real-time weather for a city. Default city is {config.DEFAULT_CITY}.",
    enabled=lambda: bool(config.WEATHER_API_KEY),
)
def get_weather(
    city: Annotated[str, f"City name. If the user didn't name one, use '{config.DEFAULT_CITY}'."],
) -> str:
    try:
        w = fetch_weather(city)
    except WeatherError as e:
        return str(e)
    return (
        f"Weather in {w['city']}: {w['condition']}, {w['temp_c']}°C (feels like {w['feels_like_c']}°C), "
        f"humidity {w['humidity']}%, wind {w['wind_kmh']} km/h, visibility {w['visibility_km']} km."
    )
