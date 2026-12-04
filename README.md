# Weather-aware truck routing

A driver enters two US places, a departure time, and a load weight. The app draws up to three routes, samples the forecast at the truck's estimated arrival time along each one, and recommends the route with the least serious weather. A slider scrubs a 48-hour heatmap of the corridor without asking the server again.

![Dallas to Fort Worth, with the recommended route and a checkpoint popup](docs/screenshot.png)

## Live demo

Not linked yet. The app is set up as one free Render web service (`render.yaml` and `Dockerfile`). The first request after the service has been idle can take about a minute while the free instance wakes up. Open the URL a minute before you show it.

Replace `ORS_API_KEY` on the host with the full token from the HeiGIT account dashboard. Use the Copy button. The value shown on screen is shortened, and a shortened key is rejected. A working token is long and usually starts with `ey`.

## Quick start

Requirements: Python 3.12 or 3.13, Node.js 22, and an OpenRouteService key.

```bash
git clone https://github.com/nicorodriguezx/spotter-assessment.git
cd spotter-assessment
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

macOS or Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Put the real key in `.env` as `ORS_API_KEY`. Leave `ORS_BASE_URL` as `https://api.heigit.org/openrouteservice`. Do not commit `.env`.

Two terminals:

```bash
.\.venv\Scripts\python.exe backend\manage.py runserver
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The Vite dev server proxies `/api` to Django on port 8000.

Tests:

```bash
.\.venv\Scripts\python.exe backend\manage.py test routing
cd frontend
npm run lint
npm run build
```

## APIs

| Job | Service | Why |
| --- | --- | --- |
| Truck routes | OpenRouteService `driving-hgv` on `api.heigit.org` | Free Basic key, HGV profile, up to 3 alternatives. The old `api.openrouteservice.org` host now returns HTTP 410. |
| Place search | Open-Meteo geocoding, `countryCode=US` | Free, and autocomplete does not spend the directions quota. |
| Forecast | Open-Meteo hourly forecast | No key. Wind is requested in mph. Rain and snowfall are requested in inches. |
| Extra routes | Public OSRM demo | Used when ORS cannot return 3 distinct HGV routes. |

ORS limits that matter here: 2,000 directions per day, 40 per minute, at most 3 alternatives, and alternatives only for trips of about 100 km (62 miles). A normal HGV route can still be up to 6,000 km. Longer trips keep that single HGV route and fill the rest from OSRM (`alternatives=2`, car profile, no key, demo server, no uptime promise). If fewer than 3 distinct roads exist, the response says so.

Route and geocode responses are cached. The key never goes to the browser.

## Risk logic

Each checkpoint is classified from the hour nearest its ETA. Hourly rain and snowfall from Open-Meteo are the preceding-hour sum, which is the inches-per-hour value in the table. Wind is the instantaneous 10 m speed. A null sample is treated as 0.

Bands are half-open, except the top of Severe rain and snow, which the table includes:

- Wind mph: `<25` Low, `>=25 and <35` Moderate, `>=35 and <45` High, `>=45 and <55` Severe, `>=55` No Travel. So 25 mph is Moderate and 55 mph is No Travel.
- Rain in/hr: `<0.10`, `>=0.10 and <0.25`, `>=0.25 and <0.50`, `>=0.50 and <=1.00`, `>1.00`.
- Snow in/hr: `<0.5`, `>=0.5 and <1.0`, `>=1.0 and <2.0`, `>=2.0 and <=3.0`, `>3.0`.

Load rules replace the wind class only:

- Wind at or above 55 mph is No Travel for every load.
- Wind from 45 up to but not including 55 mph, and load over 30,000 lb, is No Travel. Exactly 30,000 lb stays Severe.
- Wind from 35 up to but not including 45 mph, and load over 40,000 lb, is Severe. Exactly 40,000 lb stays High.

The checkpoint risk is the worst of wind (after those rules), rain, and snow.

## Recommendation

Miles are split by the half-interval rule. Each segment between checkpoints is cut in half. The checkpoint at the start owns the first half, and the checkpoint at the end owns the second half. The origin has no half before it. The destination has no half after it. A short last segment is split the same way.

Average risk is the distance-weighted mean of Low 0, Moderate 1, High 2, Severe 3, and No Travel 4.

The sort, first difference wins:

1. A route with any No Travel miles loses to a route with none. If every route has some, this step ties and the rest still run.
2. Fewest Severe miles.
3. Fewest High miles.
4. Lowest average risk.
5. Shortest travel time.

The recommended card states which of those steps decided it. Any route with No Travel miles gets a badge.

## Architecture

```
backend/routing/services/
  geocoding.py    Open-Meteo place search
  routes.py       ORS driving-hgv, then OSRM if needed
  sampling.py     checkpoints and the corridor grid
  weather.py      batched hourly forecast, nearest hour to the ETA
  risk.py         bands and load rules
  recommend.py    miles and the sort above
backend/routing/views.py
  GET  /api/geocode?q=
  POST /api/plan
  GET  /api/heatmap?id=
frontend/src/components/
  PlanForm, MapView, RouteList, RouteSummaryCard,
  CheckpointPopup, HeatmapLayer, TimeSlider, RiskLegend
```

`POST /api/plan` accepts `origin`, `destination`, `departure` (ISO 8601 with a timezone), `load_lb`, and `interval_miles` (`10`, `25`, or `50`, default 25). Geometry in the response is a GeoJSON LineString, so coordinates are `[longitude, latitude]`.

Checkpoint time is departure plus the driving time up to that mile. Step durations from the router are used when they exist, scaled so the destination matches the route's total time. Without steps, time is spread in proportion to distance. The last checkpoint is always the destination.

Production is one process. The Dockerfile builds the React app and Django serves `frontend/dist` with WhiteNoise. Nothing important is stored. SQLite exists only because Django expects a database, and the file cache is wiped when a free Render instance sleeps.

## Performance

- Place search waits 300 ms and ignores queries shorter than 2 characters.
- ORS, OSRM, geocoding, and weather responses are cached. Weather cells are about 0.01 degrees and are requested 50 locations at a time.
- The corridor heatmap is at most 250 points, with a buffer on either side of the routes. One plan fetches every hour from 0 through 48. The slider only changes which score the canvas layer paints, after a 40 ms debounce. Moving it does not call the network.
- Route lines and checkpoint markers are skipped on slider updates, so scrubbing does not rebuild them.

## Assumptions and limits

- Coverage is the United States. Geocoding is filtered to `US`.
- The forecast is hourly, so a storm between hours is invisible. Hours outside the returned forecast use the nearest available hour.
- OSRM fallback routes are for cars, not trucks, and the public demo can be slow or refuse traffic.
- Hosted ORS will not compute alternative routes longer than about 100 km.
- Free Open-Meteo use is non-commercial. ORS Basic is 2,000 directions per day.
- A shortened API key is rejected. The dashboard Copy button is required.

## What I would do next

- Require the full HeiGIT token in a startup check so a shortened key fails before the first trip.
- Add a truck profile on the fallback if a second routing key is available.
- Show the numeric risk contribution of wind, rain, and snow inside the popup, not only the winning class.
- Record a couple of real ORS responses as fixtures so a demo still runs when the daily quota is spent.

## Loom outline (5 to 10 minutes)

- 0:00 Who I am, what this is, React + Django.
- 0:30 Live trip: origin, destination, departure, load. Three routes when ORS allows them, and the recommendation sentence.
- 2:30 Open a checkpoint. The ETA is later than departure by the driving time, and the weather is for that hour. Change the load across 30,000 lb or 40,000 lb and show the class change.
- 4:00 Drag the 0 to 48 hour slider. It does not reload.
- 5:00 Code: sampling and ETA, `risk.py` with the boundary tests, `recommend.py` order.
- 7:00 Why ORS, Open-Meteo, and OSRM. Half-interval miles. Caching and the 100 km alternative cap.
- 8:00 What another day would add, then stop.
