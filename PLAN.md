# Plan: Bill Shock AI

## Tech
Python, FastAPI, one mobile-friendly HTML page (`static/index.html` with inline SVG load chart and zero CDN dependencies), `google-genai` Interactions API, model `gemini-helium` (overridable via optional `GEMINI_MODEL` env var), Cloud Run.
Files: `main.py`, `calc.py`, `test_calc.py`, `static/index.html`, `sample.csv`, `requirements.txt`,
`Procfile`, `.gitignore`, `.env` (never committed). Use `python-dotenv` to read `.env` locally.
Procfile: `web: uvicorn main:app --host 0.0.0.0 --port $PORT`

## Data
CSV `time,machine,kw`, one row per machine per 15-minute block (morning shift, e.g. 08:00–12:00).
Machines (kW): husker 22, whitener 30, polisher_1 18, polisher_2 18, sorter 7.5, dryer 15, elevators 7.5.
10:00 block: husker, whitener, polisher_1, elevators already running; only `polisher_2` newly starts at 10:00 (95.5 kW → 106.1 kVA). Sorter and dryer off. Later blocks have room so `polisher_2`'s full contiguous run fits ≤ 100 kVA.
Sample data and example tariff values are clearly labeled on screen.

## Calculation (code in calc.py, not Gemini)
- Defaults (editable, labeled as example values): contract demand = 100 kVA, power factor = 0.9, demand rate = Rs 400/kVA, multiplier = 2.
- `kVA = total kW / power_factor`
- `excess = max(0, peak kVA - contract_demand)`
- `extra_charge = excess * demand_rate * multiplier` (simplified example billing)
- Recommendation (when `excess > 0`):
  - Identify machines that newly started in the peak block (absent or 0 kW in the immediately preceding block). Never suggest stopping a machine that was already running.
  - Pick the largest newly started machine (by kW) and find its full contiguous run starting at the peak block.
  - Simulate delaying its start to the earliest later block in the CSV where removing it brings the freed peak block ≤ limit AND every block of its shifted full run stays ≤ limit.
  - If no newly started machine exists or no later start fits safely, return `"no safe move found"`.
  - If `excess == 0`, report within limit and no move needed.

## Validation & API
- `POST /analyze` (100% deterministic, never calls Gemini): accepts multipart form data (`file` CSV upload OR `use_sample=true`) plus the 4 settings. Returns blocks, peak block, peak kVA, excess kVA, extra charge, peak machines, and code-checked recommendation.
  - Strictly reject with HTTP 400 and plain-English error: empty file / zero rows, missing `time,machine,kw` headers, non-numeric or negative `kw`, duplicate `(time, machine)` rows, or out-of-range settings (`contract_demand <= 0`, `power_factor` not in `(0, 1]`, `demand_rate < 0`, `multiplier <= 0`).
- `POST /ask`: accepts the analysis result, selected language (`English`, `Hindi`, or `Telugu`), and optional user question. Calls Gemini via `google-genai` Interactions API using only the provided analysis numbers.
  - Frontend calls `POST /analyze` first (numbers + chart render immediately), then automatically calls `POST /ask` for the initial explanation and again on language change or follow-up question. UI buttons/labels stay in English; only Gemini's explanation and Q&A answers switch language.
  - If `GEMINI_API_KEY` is missing or Gemini fails, the numbers, chart, and code recommendation still show alongside a clear error message.

## Phases
- [x] 1. sample.csv, calc.py, test
- [x] 2. FastAPI endpoints
- [x] 3. Web page with chart, mobile friendly
- [x] 4. Gemini explanation and questions
- [ ] 5. Deploy to Cloud Run
- [ ] 6. GitHub, demo video, submit
