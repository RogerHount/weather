#!/usr/bin/env python3
import argparse
import base64
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, date
from pathlib import Path

LATITUDE = 49.94931724736906
LONGITUDE = 36.37958239775253
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_MODEL = "@cf/stabilityai/stable-diffusion-xl-base-1.0"
DEFAULT_OUTPUT_IMAGE = "/var/www/html/weather-scene.jpg"
DEFAULT_WEATHER_JSON = "/var/www/html/weather.json"
DEFAULT_PROMPT_PATH = "/var/www/html/prompt.txt"
DEFAULT_STATE_PATH = "/var/lib/weather-scene/state.json"

WEATHER_CODE_TEXT = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def get_season():
    month = date.today().month
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def request_json(url, payload=None, headers=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_weather():
    query = urllib.parse.urlencode(
        {
            "latitude": str(LATITUDE),
            "longitude": str(LONGITUDE),
            "current": ",".join(
                [
                    "temperature_2m",
                    "relative_humidity_2m",
                    "apparent_temperature",
                    "precipitation",
                    "rain",
                    "snowfall",
                    "weather_code",
                    "cloud_cover",
                    "pressure_msl",
                    "surface_pressure",
                    "wind_speed_10m",
                    "wind_direction_10m",
                    "wind_gusts_10m",
                ]
            ),
            "timezone": "auto",
        }
    )
    return request_json(f"{WEATHER_URL}?{query}")


def daypart(local_time):
    hour = datetime.fromisoformat(local_time).hour
    if 5 <= hour < 10:
        return "early morning"
    if 10 <= hour < 17:
        return "day"
    if 17 <= hour < 21:
        return "twilight"
    return "night"


def weather_summary(weather):
    current = weather["current"]
    units = weather["current_units"]
    code = int(current["weather_code"])

    return {
        "condition_code": code,
        "condition": WEATHER_CODE_TEXT.get(code, "Current weather"),
        "daypart": daypart(current["time"]),
        "temperature": current["temperature_2m"],
        "temperature_unit": units["temperature_2m"],
        "feels_like": current["apparent_temperature"],
        "feels_like_unit": units["apparent_temperature"],
        "humidity": current["relative_humidity_2m"],
        "humidity_unit": units["relative_humidity_2m"],
        "cloud_cover": current["cloud_cover"],
        "cloud_cover_unit": units["cloud_cover"],
        "precipitation": current["precipitation"],
        "precipitation_unit": units["precipitation"],
        "rain": current["rain"],
        "rain_unit": units["rain"],
        "snowfall": current["snowfall"],
        "snowfall_unit": units["snowfall"],
        "wind_speed": current["wind_speed_10m"],
        "wind_speed_unit": units["wind_speed_10m"],
        "wind_gusts": current["wind_gusts_10m"],
        "wind_gusts_unit": units["wind_gusts_10m"],
    }


def has_value(value):
    return value is not None and value != ""


def is_positive(value):
    return isinstance(value, (int, float)) and value > 0


def number_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def with_unit(summary, key):
    value = summary[key]
    if not has_value(value):
        return None

    unit = summary.get(f"{key}_unit", "")
    return f"{value} {unit}".strip()


def add_prompt_part(parts, text):
    if text:
        parts.append(text)


def sky_condition(cloud_cover):
    value = number_or_none(cloud_cover)
    if value is None:
        return None
    if value <= 25:
        return "clear and sunny"
    if value <= 50:
        return "somehow cloudy"
    return "full of clouds"


def rain_condition(rain):
    value = number_or_none(rain)
    if value is None or value <= 0:
        return None
    if value <= 2:
        return "light"
    return "heavy"


def snow_condition(snowfall):
    value = number_or_none(snowfall)
    if value is None or value <= 0:
        return None
    if value <= 2:
        return "light"
    return "heavy"


def wind_condition(wind_speed):
    value = number_or_none(wind_speed)
    if value is None:
        return None
    if value > 50:
        return "heavy"
    return "light"


def build_prompt(summary):
    parts = ["Create a weather scenery illustration."]
    add_prompt_part(parts, "Make meteorological concept sketch.")
    add_prompt_part(parts, "Pay close attention to drawing a sky.")
    add_prompt_part(parts, "Simple landscape, no people. Draw a one house")
    add_prompt_part(parts, f"It is {summary['daypart']}.")
    add_prompt_part(parts, f"It is {get_season()}.")
    add_prompt_part(parts, f"The condition like {summary['condition']}.")

    feels_like = with_unit(summary, "feels_like")
    if feels_like:
        add_prompt_part(parts, f"The temperature outside is {feels_like}.")

    cloud_cover = with_unit(summary, "cloud_cover")
    if cloud_cover:
        add_prompt_part(parts, f"The sky is {sky_condition(summary['cloud_cover'])}.")

    rain = rain_condition(summary["rain"])
    if rain:
        add_prompt_part(parts, f"There is {rain} rain.")

    snowfall = snow_condition(summary["snowfall"])
    if snowfall:
        add_prompt_part(parts, f"There is {snowfall} snowfall.")

    wind = wind_condition(summary["wind_speed"])
    if wind:
        add_prompt_part(parts, f"The wind is {wind}.")

    return " ".join(parts)


def weather_display(summary):
    return [
        {"label": "Condition", "value": summary["condition"]},
        {"label": "Temperature", "value": with_unit(summary, "temperature")},
#        {"label": "Feels like", "value": with_unit(summary, "feels_like")},
        {"label": "Humidity", "value": with_unit(summary, "humidity")},
        {"label": "Wind speed", "value": with_unit(summary, "wind_speed")},
        {"label": "Cloud cover", "value": with_unit(summary, "cloud_cover")},
    ]


def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_json_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), delete=False
    ) as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temp_name = handle.name
    os.chmod(temp_name, 0o644)
    os.replace(temp_name, path)


def save_bytes_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("wb", dir=str(path.parent), delete=False) as handle:
        handle.write(value)
        temp_name = handle.name
    os.chmod(temp_name, 0o644)
    os.replace(temp_name, path)


def save_text_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), delete=False
    ) as handle:
        handle.write(value)
        handle.write("\n")
        temp_name = handle.name
    os.chmod(temp_name, 0o644)
    os.replace(temp_name, path)


def run_cloudflare_image(prompt):
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    model = os.environ.get("CLOUDFLARE_MODEL", DEFAULT_MODEL)
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    payload = {
        "prompt": prompt,
        "num_steps": int(os.environ.get("CLOUDFLARE_NUM_STEPS", "20")),
        "width": int(os.environ.get("CLOUDFLARE_IMAGE_WIDTH", "1024")),
        "height": int(os.environ.get("CLOUDFLARE_IMAGE_HEIGHT", "1024")),
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            body = response.read()
            content_type = response.headers.get("content-type", "")
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Cloudflare request failed: {error.code} {body}") from error

    if content_type.startswith("image/") or content_type == "application/octet-stream":
        return body

    data = json.loads(body.decode("utf-8"))
    result = data.get("result", {})
    image_data = result.get("image") if isinstance(result, dict) else result
    if isinstance(image_data, str):
        return base64.b64decode(image_data)

    raise RuntimeError(f"Cloudflare did not return image data: {data}")


def should_generate(summary, state, force):
    fingerprint = {
        "condition_code": summary["condition_code"],
        "daypart": summary["daypart"],
    }
    return force or state.get("fingerprint") != fingerprint, fingerprint


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    output_image = Path(os.environ.get("OUTPUT_IMAGE_PATH", DEFAULT_OUTPUT_IMAGE))
    weather_json = Path(os.environ.get("WEATHER_JSON_PATH", DEFAULT_WEATHER_JSON))
    prompt_path = Path(os.environ.get("PROMPT_PATH", DEFAULT_PROMPT_PATH))
    state_path = Path(os.environ.get("STATE_PATH", DEFAULT_STATE_PATH))

    weather = fetch_weather()
    summary = weather_summary(weather)
    save_json_atomic(weather_json, {"items": weather_display(summary)})
    state = load_state(state_path)
    needs_image, fingerprint = should_generate(summary, state, args.force)

    if not needs_image:
        print("No image update needed.")
        return

    prompt = build_prompt(summary)
    save_text_atomic(prompt_path, prompt)
    image = run_cloudflare_image(prompt)
    save_bytes_atomic(output_image, image)
    save_json_atomic(
        state_path,
        {
            "fingerprint": fingerprint,
            "summary": summary,
            "prompt": prompt,
            "updated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "output_image": str(output_image),
        },
    )
    print(f"Saved {output_image}")


if __name__ == "__main__":
    main()