# Bill Shock AI

Helps small rice mills avoid unexpected electricity **demand penalties**. It finds the peak, shows which machine pushed the load over the limit, and suggests which machine to start later. Gemini explains the result in English, Hindi or Telugu.

**Live app:** https://bill-shock-ai-1089413105080.asia-south1.run.app

![Dashboard](images/1_dashboard.jpg)

## Try it
1. Open the live app. No login needed.
2. Click **Load sample data**.
3. See the peak (106.1 kVA against a 100 kVA limit) and the advice to delay `polisher_2` to 10:15.
4. Switch between English, हिन्दी and తెలుగు, or ask Gemini a question.

## Sample bill
[Sample_Electricity_Bill.pdf](Sample_Electricity_Bill.pdf) is a **fictional** bill that shows the kind of excess demand charge this app explains. Its demand figures match the sample data. The app reads CSV files, not PDF bills. To try the upload, use [demo_machine_data.csv](demo_machine_data.csv) with **Upload CSV**.

## How it works
![Architecture](images/architecture.png)

- **Code does the maths.** `calc.py` computes `kVA = total kW / power factor`, the excess over contract demand, and `charge = excess kVA x rate x multiplier`.
- **Safe advice only.** It delays only a machine that has just started, never stops a running one, and checks every 15-minute block of its new run.
- **Gemini explains.** `main.py` sends the calculated results to the Gemini Interactions API (`google-genai`, model `gemini-helium`) and asks for a short, simple answer. If Gemini fails, a calculated summary is shown.

## CSV format
One row per machine per 15-minute block. See `sample.csv`.

```
time,machine,kw
10:00,whitener,30
```

## Run locally
Needs Python 3 and a Gemini API key from Google AI Studio.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
echo "GEMINI_API_KEY=your-key" > .env   # never commit this file
uvicorn main:app --reload
```

Open http://127.0.0.1:8000

Tests: `pip install pytest && pytest`

## Deploy to Cloud Run
```bash
gcloud run deploy bill-shock-ai --source . --region asia-south1 \
  --allow-unauthenticated --set-env-vars GEMINI_API_KEY=your-key
```

## Limits
- The sample data and tariff values (Rs 400/kVA, 2x on excess, PF 0.9, 100 kVA) are examples. Check your own bill and tariff order.
- It analyses a recorded CSV. It does not read a live meter or warn in advance.
- It suggests one machine move at a time.

## Built with
Gemini API, Google Antigravity, Google Stitch, Cloud Run, FastAPI.
