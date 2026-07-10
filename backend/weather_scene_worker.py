#!/usr/bin/env python3
import argparse
import base64
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, date
from pathlib import Path

LATITUDE = 49.94931724736906
LONGITUDE = 36.37958239775253
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_MODEL = "@cf/stabilityai/stable-diffusion-xl-base-1.0"
AI_HORDE_BASE_URL = "https://aihorde.net/api/v2"
DEFAULT_AI_HORDE_MODEL = "Deliberate"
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
    season = get_season()
    hour = datetime.fromisoformat(local_time).hour
    if season == "summer":
        if 2 <= hour < 7:
            return "early morning"
        if 7 <= hour < 16:
            return "day"
        if 16 <= hour < 18:
            return "twilight"
        return "night"
    if season == "spring" or season == "autumn":
        if 4 <= hour < 7:
            return "early morning"
        if 7 <= hour < 14:
            return "day"
        if 14 <= hour < 17:
            return "twilight"
        return "night"
    if season == "winter":
        if 5 <= hour < 7:
            return "early morning"
        if 7 <= hour < 12:
            return "day"
        if 12 <= hour < 15:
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
    feels_like = with_unit(summary, "feels_like")
    cloud_cover = with_unit(summary, "cloud_cover")
    rain = rain_condition(summary["rain"])
    snowfall = snow_condition(summary["snowfall"])
    wind = wind_condition(summary["wind_speed"])
    parts = []
    add_prompt_part(parts, f"The weather is {summary['condition'].lower()}.")
    add_prompt_part(parts, f"It is a {get_season()}.")
    add_prompt_part(parts, f"It is {summary['daypart']} and temperature outside is {feels_like}.")

    if cloud_cover:
        add_prompt_part(parts, f"The sky is {sky_condition(summary['cloud_cover'])}.")
    if rain:
        add_prompt_part(parts, f"There is a {rain} rain.")
    if snowfall:
        add_prompt_part(parts, f"There is a {snowfall} snowfall.")
    if wind:
        add_prompt_part(parts, f"The wind is {wind}.")

    add_prompt_part(parts, "Based on described weather condition create a weather scenery illustration.")
    add_prompt_part(parts, "Ghibly colorful style.")
    add_prompt_part(parts, "Simple landscape, no people.")
    add_prompt_part(parts, "Pay close attention to drawing a sky so it to be matched described conditions.")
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


def ai_horde_request_json(url, api_key, payload=None, method=None, timeout=90):
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "apikey": api_key,
            "Client-Agent": os.environ.get(
                "AI_HORDE_CLIENT_AGENT", "weather-scene-worker:1.0"
            ),
            "Content-Type": "application/json",
            "User-Agent": os.environ.get(
                "AI_HORDE_USER_AGENT",
                "Mozilla/5.0 (compatible; WeatherSceneWorker/1.0)",
            ),
        },
        method=method,
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_body = response.read()
    except urllib.error.HTTPError as error:
        response_body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"AI Horde request failed: {error.code} {response_body}"
        ) from error

    if not response_body:
        return {}
    return json.loads(response_body.decode("utf-8"))


def cancel_ai_horde_request(request_id, api_key):
    try:
        ai_horde_request_json(
            f"{AI_HORDE_BASE_URL}/generate/status/{request_id}",
            api_key,
            method="DELETE",
            timeout=30,
        )
    except (OSError, RuntimeError, ValueError):
        pass


def download_ai_horde_image(image_value):
    if image_value.startswith("https://") or image_value.startswith("http://"):
        request = urllib.request.Request(
            image_value,
            headers={
                "User-Agent": os.environ.get(
                    "AI_HORDE_USER_AGENT",
                    "Mozilla/5.0 (compatible; WeatherSceneWorker/1.0)",
                )
            },
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.read()

    if image_value.startswith("data:"):
        image_value = image_value.split(",", 1)[1]
    return base64.b64decode(image_value)


def run_ai_horde_image(prompt):
    api_key = os.environ.get("AI_HORDE_API_KEY", "0000000000")
    model = os.environ.get("AI_HORDE_MODEL", DEFAULT_AI_HORDE_MODEL)
    timeout_seconds = int(os.environ.get("AI_HORDE_TIMEOUT_SECONDS", "900"))
    poll_seconds = max(2, int(os.environ.get("AI_HORDE_POLL_SECONDS", "5")))
    payload = {
        "prompt": prompt,
        "params": {
            "steps": int(os.environ.get("AI_HORDE_STEPS", "25")),
            "width": int(os.environ.get("AI_HORDE_IMAGE_WIDTH", "512")),
            "height": int(os.environ.get("AI_HORDE_IMAGE_HEIGHT", "512")),
            "n": 1,
            "sampler_name": os.environ.get("AI_HORDE_SAMPLER", "k_euler"),
            "karras": True,
        },
        "models": [model],
        "nsfw": False,
        "censor_nsfw": True,
        "r2": True,
        "shared": False,
        "slow_workers": True,
        "allow_downgrade": True,
    }

    submitted = ai_horde_request_json(
        f"{AI_HORDE_BASE_URL}/generate/async",
        api_key,
        payload=payload,
        method="POST",
    )
    request_id = submitted.get("id")
    if not request_id:
        raise RuntimeError(f"AI Horde did not return a request ID: {submitted}")

    deadline = time.monotonic() + timeout_seconds
    try:
        while time.monotonic() < deadline:
            check = ai_horde_request_json(
                f"{AI_HORDE_BASE_URL}/generate/check/{request_id}",
                api_key,
                timeout=30,
            )
            if check.get("faulted"):
                raise RuntimeError(f"AI Horde generation faulted: {check}")
            if check.get("is_possible") is False:
                raise RuntimeError(f"AI Horde cannot fulfill this request: {check}")
            if check.get("done"):
                break

            print(
                "AI Horde waiting: "
                f"position={check.get('queue_position', '?')} "
                f"estimated_seconds={check.get('wait_time', '?')}",
                flush=True,
            )
            time.sleep(poll_seconds)
        else:
            raise RuntimeError(
                f"AI Horde generation timed out after {timeout_seconds} seconds"
            )

        status = ai_horde_request_json(
            f"{AI_HORDE_BASE_URL}/generate/status/{request_id}",
            api_key,
            timeout=60,
        )
        generations = status.get("generations") or []
        if not generations or not generations[0].get("img"):
            raise RuntimeError(f"AI Horde did not return an image: {status}")
        if generations[0].get("censored"):
            raise RuntimeError("AI Horde returned a censored image")

        return download_ai_horde_image(generations[0]["img"])
    except Exception:
        cancel_ai_horde_request(request_id, api_key)
        raise


def generate_image(prompt):
    provider = os.environ.get("IMAGE_PROVIDER", "cloudflare").strip().lower()
    if provider == "cloudflare":
        return run_cloudflare_image(prompt)
    if provider in ("ai_horde", "aihorde"):
        return run_ai_horde_image(prompt)
    raise RuntimeError(f"Unknown IMAGE_PROVIDER: {provider}")


def env_enabled(name, default=False):
    fallback = "true" if default else "false"
    return os.environ.get(name, fallback).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def telegram_weather_message(summary):
    return "\n".join(
        [
            "Kharkiv weather",
            f"Condition: {summary['condition']}",
            f"Temperature: {with_unit(summary, 'temperature')}",
            f"Feels like: {with_unit(summary, 'feels_like')}",
            f"Humidity: {with_unit(summary, 'humidity')}",
            f"Wind speed: {with_unit(summary, 'wind_speed')}",
            f"Cloud cover: {with_unit(summary, 'cloud_cover')}",
        ]
    )


def image_content_type(image):
    if image.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image.startswith(b"RIFF") and image[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def send_telegram_weather(summary, image_path):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be configured"
        )

    try:
        image = image_path.read_bytes()
    except FileNotFoundError as error:
        raise RuntimeError(f"Telegram image does not exist: {image_path}") from error

    boundary = f"WeatherScene{uuid.uuid4().hex}"
    chunks = []
    fields = {
        "chat_id": chat_id,
        "caption": telegram_weather_message(summary),
        "disable_notification": str(env_enabled("TELEGRAM_SILENT")).lower(),
    }
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("ascii"),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(
                    "ascii"
                ),
                str(value).encode("utf-8"),
                b"\r\n",
            ]
        )

    chunks.extend(
        [
            f"--{boundary}\r\n".encode("ascii"),
            (
                'Content-Disposition: form-data; name="photo"; '
                f'filename="{image_path.name}"\r\n'
            ).encode("ascii"),
            f"Content-Type: {image_content_type(image)}\r\n\r\n".encode("ascii"),
            image,
            b"\r\n",
            f"--{boundary}--\r\n".encode("ascii"),
        ]
    )

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=b"".join(chunks),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "WeatherSceneWorker/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram request failed: {error.code} {body}") from error

    if not result.get("ok"):
        raise RuntimeError(f"Telegram rejected the update: {result}")


def should_generate(summary, state, force):
    fingerprint = {
        "condition_code": summary["condition_code"],
        "daypart": summary["daypart"],
    }
    return force or state.get("fingerprint") != fingerprint, fingerprint


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--telegram-only", action="store_true")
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
    telegram_on = env_enabled("TELEGRAM_ENABLED")

    if args.telegram_only:
        send_telegram_weather(summary, output_image)
        state["telegram_fingerprint"] = fingerprint
        state["telegram_sent_at"] = (
            datetime.utcnow().isoformat(timespec="seconds") + "Z"
        )
        save_json_atomic(state_path, state)
        print("Sent Telegram weather update.")
        return

    needs_telegram = telegram_on and (
        args.force or state.get("telegram_fingerprint") != fingerprint
    )

    if not needs_image and not needs_telegram:
        print("No weather update needed.")
        return

    if needs_image:
        prompt = build_prompt(summary)
        save_text_atomic(prompt_path, prompt)
        image = generate_image(prompt)
        save_bytes_atomic(output_image, image)
        state.update(
            {
                "fingerprint": fingerprint,
                "summary": summary,
                "prompt": prompt,
                "updated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "output_image": str(output_image),
            }
        )
        save_json_atomic(state_path, state)
        print(f"Saved {output_image}")

    if needs_telegram:
        send_telegram_weather(summary, output_image)
        state["telegram_fingerprint"] = fingerprint
        state["telegram_sent_at"] = (
            datetime.utcnow().isoformat(timespec="seconds") + "Z"
        )
        save_json_atomic(state_path, state)
        print("Sent Telegram weather update with picture.")


if __name__ == "__main__":
    main()
