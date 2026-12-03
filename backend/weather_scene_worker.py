#!/usr/bin/env python3
import argparse
import base64
import json
import os
import syslog
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import time
import requests

LATITUDE = os.environ["LATITUDE"]
LONGITUDE = os.environ["LONGITUDE"]

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_PROMPT_CACHE = Path("/opt/weather-scene/gemini_prompt_cache")
DEFAULT_GEMINI_PROMPT_MODEL = "gemini-3.5-flash"
DEFAULT_CLOUDFLARE_MODEL = "@cf/black-forest-labs/flux-2-klein-9b"

OUTPUT_IMAGE = Path(os.environ.get("OUTPUT_IMAGE_PATH", "/var/www/html/weather-scene.jpg"))
WEATHER_JSON = Path(os.environ.get("WEATHER_JSON_PATH", "/var/www/html/weather.json"))
PROMPT_FILE = Path(os.environ.get("PROMPT_PATH", "/var/www/html/prompt.txt"))
STATE_FILE = Path(os.environ.get("STATE_PATH", "/var/lib/weather-scene/state.json"))

WEATHER_TEXT = {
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

syslog.openlog("weather_app", syslog.LOG_PID, syslog.LOG_USER)


def log(event, **fields):
    details = " ".join(f"{key}={json.dumps(value)}" for key, value in fields.items())
    syslog.syslog(f"[weather_app] {event} {details}".rstrip())


def season():
    month = date.today().month
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def daypart(local_time):
    hour = datetime.fromisoformat(local_time).hour
    periods = {
        "summer": ((2, 7, "early morning"), (7, 19, "day"), (19, 20, "twilight")),
        "spring": ((4, 7, "early morning"), (7, 18, "day"), (18, 19, "twilight")),
        "autumn": ((4, 7, "early morning"), (7, 18, "day"), (18, 19, "twilight")),
        "winter": ((5, 7, "early morning"), (7, 15, "day"), (15, 17, "twilight")),
    }
    for start, end, name in periods[season()]:
        if start <= hour < end:
            return name
    return "night"


def fetch_weather():
    fields = [
        "temperature_2m",
        "relative_humidity_2m",
        "apparent_temperature",
        "rain",
        "snowfall",
        "weather_code",
        "cloud_cover",
        "wind_speed_10m",
    ]
    log("weather_request_sent")
    response = requests.get(
        WEATHER_URL,
        params={
            "latitude": LATITUDE,
            "longitude": LONGITUDE,
            "current": ",".join(fields),
            "timezone": "auto",
        },
        timeout=90,
    )
    response.raise_for_status()
    log("weather_response_received", status=response.status_code)
    return response.json()


def summarize(weather):
    current = weather["current"]
    units = weather["current_units"]
    code = int(current["weather_code"])
    source_names = {
        "temperature": "temperature_2m",
        "feels_like": "apparent_temperature",
        "humidity": "relative_humidity_2m",
        "cloud_cover": "cloud_cover",
        "rain": "rain",
        "snowfall": "snowfall",
        "wind_speed": "wind_speed_10m",
    }
    summary = {
        "condition_code": code,
        "condition": WEATHER_TEXT.get(code, "Current weather"),
        "daypart": daypart(current["time"]),
    }
    for name, source_name in source_names.items():
        summary[name] = current[source_name]
        summary[f"{name}_unit"] = units[source_name]
    return summary


def value_with_unit(summary, name):
    return f"{summary[name]} {summary[f'{name}_unit']}"


def weather_display(summary):
    names = (
        ("Condition", "condition"),
        ("Temperature", "temperature"),
        ("Humidity", "humidity"),
        ("Wind speed", "wind_speed"),
        ("Cloud cover", "cloud_cover"),
    )
    return [
        {
            "label": label,
            "value": summary[name] if name == "condition" else value_with_unit(summary, name),
        }
        for label, name in names
    ]


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    binary = isinstance(content, bytes)
    with tempfile.NamedTemporaryFile(
        "wb" if binary else "w",
        encoding=None if binary else "utf-8",
        dir=path.parent,
        delete=False,
    ) as temporary:
        temporary.write(content)
        temporary_name = temporary.name
    os.chmod(temporary_name, 0o644)
    os.replace(temporary_name, path)


def save_json(path, value):
    atomic_write(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def post_with_retries(*args, **kwargs):
    for attempt in range(1, 4):
        response = requests.post(*args, **kwargs)

        if response.status_code != 503 or attempt == 3:
            return response

        log(
            "request_retry",
            attempt=attempt,
            status=response.status_code,
            wait_seconds=10,
        )
        response.close()
        time.sleep(10)


def gemini_prompt(summary):
    try:
        cached_prompt = GEMINI_PROMPT_CACHE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        cached_prompt = ""

    if cached_prompt:
        log("gemini_prompt_cache_hit")
        return cached_prompt

    model = os.environ.get("GEMINI_PROMPT_MODEL", DEFAULT_GEMINI_PROMPT_MODEL)
    url = f"{GEMINI_API_URL}/{model}:generateContent"
    payload = {
        "system_instruction": {
            "parts": [
                {
                    "text": (
                        "You write precise prompts for Stable Diffusion XL. Convert "
                        "the supplied numerical weather observation into one concrete, "
                        "coherent urban landscape scene in a generic city. Do not depict "
                        "a recognizable real city, country, landmark, or local symbol. "
                        "First establish a normal street-level composition with ordinary city buildings, "
                        "road, pavement, trees, foreground, middle distance, and sky. "
                        "Pay especially close attention to the sky: make it a prominent "
                        "part of the composition and describe it precisely enough for the "
                        "image model to draw it correctly. Convert cloud cover and weather "
                        "condition into the appropriate amount of visible blue sky, cloud "
                        "type, density, height, color, edges, layering, and horizon detail. "
                        "Make sunlight, twilight, or night illumination agree with the "
                        "daypart and cloud cover. Show rain or snow falling from clouds only "
                        "when the measurements report it. Never invent dramatic storm clouds, "
                        "lightning, sunset colors, stars, or clear sky when unsupported. "
                        "Then explain exactly how the reported weather is visible through "
                        "cloud shape and coverage, sunlight or artificial light, shadows, "
                        "air clarity, ground surfaces, precipitation, and movement of "
                        "trees. Translate measurements into visible effects instead of "
                        "printing numbers in the picture. Respect zero values: do not add "
                        "rain, snow, puddles, wet pavement, fog, or dramatic wind unless "
                        "the observation supports them. Make the season and daypart "
                        "visually consistent. Use specific physical details, not vague "
                        "mood words or lists of style adjectives. Describe one believable "
                        "scene, not an abstract image, collage, infographic, fantasy world, "
                        "or weather symbols. No people, signs, captions, letters, "
                        "or logos. End with: colorful hand-painted animated-film "
                        "illustration, natural perspective, detailed urban landscape. "
                        "The final prompt must be 100 to 160 words."
                    )
                }
            ]
        },
        "contents": [
            {
                "parts": [
                    {
                        "text": json.dumps(
                            {
                                "location": "generic city",
                                "task": (
                                    "Describe how to draw an urban landscape and how "
                                    "to create a clear visual sense of this exact weather."
                                ),
                                "weather": {"season": season(), **summary},
                            },
                            ensure_ascii=False,
                        )
                    }
                ]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": 2048,
            "thinkingConfig": {"thinkingLevel": "low"},
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "The final plain-text Stable Diffusion XL prompt.",
                    }
                },
                "required": ["prompt"],
            },
        },
    }
    log("gemini_prompt_request_sent")
    timeout = int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "180"))
    for attempt in (1, 2):
        try:
            response = post_with_retries(
                url,
                json=payload,
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                timeout=(10, timeout),
            )
            break
        except requests.exceptions.Timeout:
            log("gemini_prompt_timeout", attempt=attempt, timeout=timeout)
            if attempt == 2:
                raise RuntimeError(
                    f"Gemini did not respond after 2 attempts of {timeout} seconds"
                )
    if not response.ok:
        raise RuntimeError(
            f"Gemini request failed: HTTP {response.status_code}: {response.text}"
        )
    log("gemini_prompt_response_received", status=response.status_code)
    data = response.json()
    candidate = data["candidates"][0]
    parts = candidate.get("content", {}).get("parts", [])
    response_text = " ".join(part["text"] for part in parts if "text" in part)
    if not response_text:
        raise RuntimeError(
            "Gemini returned no prompt: "
            f"finishReason={candidate.get('finishReason', 'unknown')}, "
            f"response={json.dumps(data)}"
        )
    prompt = json.loads(response_text)["prompt"].strip()

    if not prompt:
        raise RuntimeError("Gemini returned an empty prompt")

    atomic_write(GEMINI_PROMPT_CACHE, prompt.encode("utf-8"))
    log("gemini_prompt_cache_saved")
    return prompt


def cloudflare_image(prompt):
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    model = os.environ.get("CLOUDFLARE_MODEL", DEFAULT_CLOUDFLARE_MODEL)
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"

    fields = {
        "prompt": (
            f"{prompt}\n"
            "Photorealistic weather scene with realistic geometry and natural "
            "colors. No people, text, logos, icons, or graphic overlays."
        ),
        "width": os.environ.get("CLOUDFLARE_IMAGE_WIDTH", "1024"),
        "height": os.environ.get("CLOUDFLARE_IMAGE_HEIGHT", "1024"),
    }

    log("cloudflare_request_sent", model=model)
    response = requests.post(
        url,
        # Tuples with filename=None create multipart text fields.
        files={name: (None, value) for name, value in fields.items()},
        headers={
            "Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"
        },
        timeout=180,
    )

    if not response.ok:
        log(
            "cloudflare_request_failed",
            status=response.status_code,
            body=response.text[:2000],
        )

    response.raise_for_status()
    body = response.json()

    if body.get("success") is False:
        raise RuntimeError(f"Cloudflare AI failed: {body.get('errors')}")

    image_bytes = base64.b64decode(body["result"]["image"], validate=True)
    log("cloudflare_response_received", status=response.status_code)
    return image_bytes


def enabled(name):
    return os.environ.get(name, "false").lower() in ("1", "true", "yes", "on")


def telegram_caption(summary):
    rows = [
        ("Condition", summary["condition"]),
        ("Temperature", value_with_unit(summary, "temperature")),
        ("Feels like", value_with_unit(summary, "feels_like")),
        ("Humidity", value_with_unit(summary, "humidity")),
        ("Wind speed", value_with_unit(summary, "wind_speed")),
        ("Cloud cover", value_with_unit(summary, "cloud_cover")),
    ]
    return "Weather\n" + "\n".join(f"{label}: {value}" for label, value in rows)


def send_telegram(summary):
    image = OUTPUT_IMAGE.read_bytes()
    response = requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendPhoto",
        data={
            "chat_id": os.environ["TELEGRAM_CHAT_ID"],
            "caption": telegram_caption(summary),
            "disable_notification": str(enabled("TELEGRAM_SILENT")).lower(),
        },
        files={"photo": (OUTPUT_IMAGE.name, image, "image/jpeg")},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    if not result["ok"]:
        raise RuntimeError(f"Telegram rejected the update: {result}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--telegram-only", action="store_true")
    args = parser.parse_args()

    summary = summarize(fetch_weather())
    save_json(WEATHER_JSON, {"items": weather_display(summary)})
    state = load_state()
    fingerprint = {
        "condition_code": summary["condition_code"],
        "daypart": summary["daypart"],
    }

    if args.telegram_only:
        send_telegram(summary)
        state.update(telegram_fingerprint=fingerprint, telegram_sent_at=now())
        save_json(STATE_FILE, state)
        print("Sent Telegram weather update.")
        return

    needs_image = args.force or state.get("fingerprint") != fingerprint
    needs_telegram = enabled("TELEGRAM_ENABLED") and (
        args.force or state.get("telegram_fingerprint") != fingerprint
    )
    if not needs_image and not needs_telegram:
        print("No weather update needed.")
        return

    if needs_image:
        prompt = gemini_prompt(summary)
        atomic_write(PROMPT_FILE, prompt + "\n")
        atomic_write(OUTPUT_IMAGE, cloudflare_image(prompt))
        state.update(
            fingerprint=fingerprint,
            summary=summary,
            prompt=prompt,
            updated_at=now(),
            output_image=str(OUTPUT_IMAGE),
        )
        save_json(STATE_FILE, state)
        log("image_saved", path=str(OUTPUT_IMAGE))
        print(f"Saved {OUTPUT_IMAGE}")

    if needs_telegram:
        send_telegram(summary)
        state.update(telegram_fingerprint=fingerprint, telegram_sent_at=now())
        save_json(STATE_FILE, state)
        print("Sent Telegram weather update with picture.")
    GEMINI_PROMPT_CACHE.write_text("", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        log("worker_failed", error=str(error))
        raise