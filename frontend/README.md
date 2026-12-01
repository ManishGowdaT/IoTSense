# IoTSense MVP

React dashboard connected to the authenticated IoTSense backend by default. It can also run as an isolated stakeholder preview or direct ESP32 USB demo by explicitly selecting sample mode. The unavailable BME680 is only represented by clearly labeled sample inputs in that preview mode.

## Run locally

Requirements: Node.js 20.19+ or 22.12+ and npm.

```powershell
cd IoTSense\frontend
npm install
npm run demo
```

This builds and serves the integrated live application. Open the URL printed by Vite and sign in with an already provisioned IoTSense account. If port 4173 is already in use, Vite prints another port; use that port instead.

This command does not start PostgreSQL, Docker, the Python API, or the USB gateway. Start those services separately as documented below. To view the standalone stakeholder/USB preview, create `frontend/.env.local` with `VITE_DATA_MODE=sample`, restart Vite, then use `npm run demo`.

## Run with persisted live device readings

The default `VITE_DATA_MODE=live` uses backend-persisted telemetry. For local development:

1. Start the backend API and PostgreSQL using `backend/README.md`, apply the existing migrations, and provision an active user, organization, facility, washroom and device.
2. In `frontend/.env.local`, set `VITE_DATA_MODE=live` and `VITE_API_BASE_URL=/api/v1`. Optionally set `VITE_BACKEND_ORIGIN=http://127.0.0.1:8000` if the backend uses a different local address.
3. Restart Vite after changing the environment file. Run `npm run dev` (or `npm run demo`); both Vite modes proxy `/api` to the backend so cookie login works from the same local origin.
4. Run the USB gateway described in `gateway/README.md` with the provisioned device key. The gateway forwards readings to the API; the website polls the persisted state every five seconds.
5. Sign in with an active IoTSense account. The live page only displays rooms in that account's organization and prefers North Wing · Washroom 1. Raw MQ values are shown unchanged with units/quality. Missing BME680 measurements remain unavailable. A hygiene score appears only if the backend has persisted one.

Do not place the device key in frontend environment variables or browser code. The browser uses the user session; only the local gateway uses the device key.

## Connect an ESP32

1. Install the Arduino IDE and the ESP32 board support package.
2. Open `firmware/esp32/IoTSenseLive.ino`, choose your ESP32 board and USB port, then upload it. The sketch uses GPIO 34 for MQ-135 AO and GPIO 35 for MQ-3 AO; change `MQ3_PIN` and `MQ135_PIN` in the sketch if your wiring differs.
3. Power the MQ sensor modules as their boards require and connect grounds together. Connect each analog output through the documented 10k/18k divider to its configured ESP32 pin. Keep ESP32 ADC input at or below 3.3 V; retain the voltage dividers on both MQ channels.
4. For direct browser-to-USB testing only, set `VITE_DATA_MODE=sample` in `frontend/.env.local` and restart Vite. Open the app in Chrome or Edge and click **Connect ESP32**. Select the ESP32 USB serial port. These direct USB readings remain in the browser session and are not persisted. For organization-scoped persisted live readings, leave `VITE_DATA_MODE=live` and use the USB gateway described above instead.

For sample-mode USB testing, close Arduino Serial Monitor and Serial Plotter before connecting from the browser; only one app can open the USB serial port at a time. If the browser cannot open the port, close those Arduino windows and select the ESP32 port again. MQ readings are raw/relative device values, not calibrated gas concentration or ppm. The optional browser MVP score is an estimate using tunable ranges below; simulated BME680 values are explicitly labelled and never enter the authenticated live API workspace.

## MVP hygiene score

In sample/USB preview mode, the connected washroom can show the requested prototype formula: `Dirty Index = 0.5 × normalized MQ-135 + 0.5 × normalized BME680 VOC`, then `Raw Score = 100 − Dirty Index × 100`. If normalized MQ-3 is at least 0.6 and humidity rises by at least 0.15 percentage points from the previous serial reading, the score gets a 10 point cleaning bonus, capped at 100. Scores of 80–100 are Clean, 50–79 Moderate, and below 50 Dirty. A physical Dirty estimate can create a local session alert. Simulated inputs cannot create physical alerts or cleaning evidence. Integrated live mode displays the backend evaluation instead.

Initial normalization ranges are in `src/features/live/hygiene.ts`: MQ-135 300–1800 ADC, MQ-3 300–1500 ADC, and BME680 gas resistance 10–150 kΩ, with lower gas resistance mapped to higher VOC response. These are tunable demo defaults, not validated sensor calibration. The app identifies simulated BME680 values in the score panel. The calculation runs in the browser and is not persisted to the backend.

## Prototype navigation

The left navigation exposes the workspace, management and account views. The Landing page links to Login; Login links to Forgot Password and the sample workspace. On Dashboard, the scenario selector demonstrates Normal, Moderate, Dirty, Cleaning, Recovery, Sensor Failure and Device Offline states. Search, alert acknowledgement, task start/completion, filters and prototype forms include local-only interactions.

Without a connected ESP32, the application shows illustrative sample fixtures. USB serial readings are held in the browser session and are not saved to the backend or database. Device credentials and authenticated telemetry transport are not part of this direct-to-browser MVP.


## Integration Phase 0 startup

See docs/operations/Integration-Phase-0.md for explicit USB and persisted API modes, the preflight command and the canonical observation contract. Mode changes require restarting Vite or rebuilding preview output.
