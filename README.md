# City Weather Site

A small static website that shows current weather parameters for any city.

## Files

- `index.html` - page markup
- `styles.css` - responsive styling
- `app.js` - geocoding and weather API calls

## Run locally

Open `index.html` in a browser, or run a local server:

```bash
python3 -m http.server 8000
```

Then open `http://localhost:8000`.

## Deploy publicly with GitHub Pages

1. Create a GitHub repository, for example `city-weather-site`.
2. Upload `index.html`, `styles.css`, and `app.js` to the repository root.
3. Go to **Settings > Pages**.
4. Select **Deploy from a branch**.
5. Choose the `main` branch and `/root` folder.
6. Save. GitHub will publish the site at a public URL.

## API

This site uses Open-Meteo:

- Geocoding API: converts city names to latitude and longitude.
- Forecast API: fetches current weather variables.

No API key is required for basic non-commercial usage.
