const form = document.querySelector('#weatherForm');
const cityInput = document.querySelector('#cityInput');
const statusEl = document.querySelector('#status');
const card = document.querySelector('#weatherCard');
const placeEl = document.querySelector('#place');
const updatedEl = document.querySelector('#updated');
const conditionEl = document.querySelector('#condition');
const temperatureEl = document.querySelector('#temperature');
const metricsEl = document.querySelector('#metrics');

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

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.classList.toggle('error', isError);
}

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(new Date(value));
}

function metric(label, value, unit = '') {
  return `
    <div class="metric">
      <span>${label}</span>
      <strong>${value}${unit}</strong>
    </div>
  `;
}

async function geocodeCity(city) {
  const url = new URL('https://geocoding-api.open-meteo.com/v1/search');
  url.search = new URLSearchParams({
    name: city,
    count: '1',
    language: 'en',
    format: 'json'
  });

  const response = await fetch(url);
  if (!response.ok) throw new Error('Could not search for that city.');

  const data = await response.json();
  if (!data.results?.length) throw new Error('City not found. Try a more specific city name.');

  return data.results[0];
}

async function fetchWeather(location) {
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({
    latitude: String(location.latitude),
    longitude: String(location.longitude),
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
    ].join(','),
    timezone: 'auto'
  });

  const response = await fetch(url);
  if (!response.ok) throw new Error('Could not load weather data.');

  return response.json();
}

function renderWeather(location, weather) {
  const current = weather.current;
  const units = weather.current_units;
  const country = location.country ? `, ${location.country}` : '';
  const admin = location.admin1 ? `, ${location.admin1}` : '';

  placeEl.textContent = `${location.name}${admin}${country}`;
  updatedEl.textContent = `Updated ${formatDate(current.time)}`;
  conditionEl.textContent = weatherCodeText[current.weather_code] ?? 'Current weather';
  temperatureEl.textContent = Math.round(current.temperature_2m);

  metricsEl.innerHTML = [
    metric('Feels like', Math.round(current.apparent_temperature), units.apparent_temperature),
    metric('Humidity', current.relative_humidity_2m, units.relative_humidity_2m),
    metric('Wind speed', current.wind_speed_10m, ` ${units.wind_speed_10m}`),
    metric('Wind gusts', current.wind_gusts_10m, ` ${units.wind_gusts_10m}`),
    metric('Wind direction', current.wind_direction_10m, units.wind_direction_10m),
    metric('Cloud cover', current.cloud_cover, units.cloud_cover),
    metric('Precipitation', current.precipitation, ` ${units.precipitation}`),
    metric('Rain', current.rain, ` ${units.rain}`),
    metric('Snowfall', current.snowfall, ` ${units.snowfall}`),
    metric('Sea-level pressure', Math.round(current.pressure_msl), ` ${units.pressure_msl}`),
    metric('Surface pressure', Math.round(current.surface_pressure), ` ${units.surface_pressure}`),
    metric('Timezone', weather.timezone)
  ].join('');

  card.classList.remove('hidden');
}

async function loadCity(city) {
  setStatus('Loading weather...');

  try {
    const location = await geocodeCity(city.trim());
    const weather = await fetchWeather(location);
    renderWeather(location, weather);
    setStatus('');
  } catch (error) {
    card.classList.add('hidden');
    setStatus(error.message || 'Something went wrong.', true);
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  loadCity(cityInput.value);
});

loadCity(cityInput.value);
