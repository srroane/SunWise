"""
External API integration for the SunWise solar forecasting app.

The three web APIs integrated in 1 module. Every call is cached to
limit network traffic (as per API recommendations).

APIs used:
- Open-Meteo Geocoding API — city name to coordinates.
  Docs: https://open-meteo.com/en/docs/geocoding-api
- Open-Meteo Weather Forecast API — hourly weather and solar irradiance.
  Docs: https://open-meteo.com/en/docs
- Forecast.Solar API — daily photovoltaic production estimates.
  Docs: https://doc.forecast.solar/api:estimate

Open-Meteo data published under CC BY 4.0 (free for non-commercial use); Forecast.Solar's public
endpoint is free for personal, non-commercial use.
"""

from __future__ import annotations

import pandas as pd
import requests
import streamlit as st

# URL of APIs used in the app
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
SOLAR_URL = "https://api.forecast.solar/estimate"

# Store the results temporarily to avoid repeated API requests
@st.cache_data(ttl=24 * 3600, show_spinner=False)
def geocode_city(city_name: str) -> dict:
    """
    Resolve a city name to coordinates via the Open-Meteo Geocoding API.

    Returns the best match (name, country, latitude, longitude); raises
    ValueError if the city is not found. Cached = 24 hours.
    """

    params = {"name": city_name, "count": 1, "language": "en", "format": "json"}
    response = requests.get(GEOCODING_URL, params=params, timeout=10)
    response.raise_for_status()
    payload = response.json()
# If location is not found, there will be an error
    results = payload.get("results")
    if not results:
        raise ValueError(f"No location found for '{city_name}'.")

    top = results[0]
    return {
        "name": top.get("name", city_name),
        "country": top.get("country", ""),
        "latitude": float(top["latitude"]),
        "longitude": float(top["longitude"]),
    }

# Store weather forecast data for 15 minutes to reduce unnecessary API requests
@st.cache_data(ttl=15 * 60, show_spinner=False)
def get_weather_forecast(
    latitude: float,
    longitude: float,
    days: int = 7,
) -> pd.DataFrame:
    """
    Fetch hourly weather forecast from the Open-Meteo Forecast API.

    Returns a timestamp-indexed DataFrame of ghi, temperature_c and
    cloud_cover_pct. Shortwave radiation is used as a GHI proxy; gaps are
    filled with zero. Cached = 15 minutes.
    """

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "temperature_2m,cloud_cover,shortwave_radiation",
        "forecast_days": days,
        "timezone": "auto",
    }
    response = requests.get(FORECAST_URL, params=params, timeout=15)
    response.raise_for_status()
    hourly = response.json()["hourly"]

# Create a structured DataFrame containing hourly weather data
    weather = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(hourly["time"]),
            "ghi": hourly["shortwave_radiation"],
            "temperature_c": hourly["temperature_2m"],
            "cloud_cover_pct": hourly["cloud_cover"],
        }
    ).set_index("timestamp")

# Replace missing values with 0 and ensure numeric formatting
    return weather.fillna(0.0).astype(float)

# Temporarily save solar production estimations to improve performance
@st.cache_data(ttl=60 * 60, show_spinner=False)
def get_solar_production(
    latitude: float,
    longitude: float,
    declination: float,
    azimuth: float,
    kwp: float,
) -> pd.DataFrame:
    """
    Fetch a daily PV production estimate from the Forecast.Solar API.

    System parameters go in the URL path, as this API is path-based.
    Returns a date-indexed DataFrame of production_kwh, converted from the
    watt-hours the API reports. Cached = 1 hour.
    """

    url = f"{SOLAR_URL}/{latitude}/{longitude}/{declination}/{azimuth}/{kwp}"
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    daily_wh = response.json()["result"]["watt_hours_day"]

# Convert watt-hours into kilowatt-hours and create a DataFrame
    return pd.DataFrame(
        [
            {"date": pd.to_datetime(day), "production_kwh": wh / 1000.0}
            for day, wh in daily_wh.items()
        ]
    ).set_index("date")
