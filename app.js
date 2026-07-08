const LOCATION = {
  latitude: 49.94931724736906,
  longitude: 36.37958239775253
};

const weatherOutput = document.querySelector('#weatherOutput');

const weatherCodeText = {
  0: 'Clear sky',
  1: 'Mainly clear',
  2: 'Partly cloudy',
  3: 'Overcast',
  45: 'Fog',
  48: 'Depositing rime fog',
  51: 'Light drizzle',
  53: 'Moderate drizzle',
  55: 'Dense drizzle',
  56: 'Light freezing drizzle',
  57: 'Dense freezing drizzle',
  61: 'Slight rain',
  63: 'Moderate rain',
  65: 'Heavy rain',
  66: 'Light freezing rain',
  67: 'Heavy freezing rain',
  71: 'Slight snow',
  73: 'Moderate snow',
  75: 'Heavy snow',
  77: 'Snow grains',
  80: 'Slight rain showers',
  81: 'Moderate rain showers',
  82: 'Violent rain showers',
  85: 'Slight snow showers',
  86: 'Heavy snow showers',
  95: 'Thunderstorm',
  96: 'Thunderstorm with slight hail',
  99: 'Thunderstorm with heavy hail'
};


async function fetchWeather() {
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({
    latitude: String(LOCATION.latitude),
    longitude: String(LOCATION.longitude),
    current: [
      'temperature_2m',
      'relative_humidity_2m',
      'apparent_temperature',
      'precipitation',
      'rain',
      'snowfall',
      'weather_code',
      'cloud_cover',
      'pressure_msl',
      'surface_pressure',
      'wind_speed_10m',
      'wind_direction_10m',
      'wind_gusts_10m'
    ].join(',')
  });

  const response = await fetch(url);
  if (!response.ok) throw new Error('Could not load weather data.');

  return response.json();
}


function renderWeather(weather) {
  const current = weather.current;
  const units = weather.current_units;

  weatherOutput.textContent = [
    `Condition: ${weatherCodeText[current.weather_code] ?? 'Current weather'}`,
    `Temperature: ${current.temperature_2m} ${units.temperature_2m}`,
    `Feels like: ${current.apparent_temperature} ${units.apparent_temperature}`,
    `Humidity: ${current.relative_humidity_2m} ${units.relative_humidity_2m}`,
    `Wind speed: ${current.wind_speed_10m} ${units.wind_speed_10m}`,
    `Wind gusts: ${current.wind_gusts_10m} ${units.wind_gusts_10m}`,
    `Wind direction: ${current.wind_direction_10m} ${units.wind_direction_10m}`,
    `Cloud cover: ${current.cloud_cover} ${units.cloud_cover}`,
    `Precipitation: ${current.precipitation} ${units.precipitation}`,
    `Rain: ${current.rain} ${units.rain}`,
    `Snowfall: ${current.snowfall} ${units.snowfall}`,
    `Sea-level pressure: ${current.pressure_msl} ${units.pressure_msl}`,
    `Surface pressure: ${current.surface_pressure} ${units.surface_pressure}`
  ].join('\n');
}


async function loadWeather() {
  weatherOutput.textContent = '';
  try {
    const weather = await fetchWeather();
    renderWeather(weather);
  } catch (error) {
    weatherOutput.textContent = error.message || 'Something went wrong.';
  }
}

loadWeather();
