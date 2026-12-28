# Bill Shock AI: complete guide for today

RPI means Research, Plan, Implement. research.md, PRD.md and PLAN.md are your first drafts.
AGENTS.md holds the rules Antigravity follows.

## Timeline (confirm the closing time with organisers)
| Time | Work |
|---|---|
| 12:30-1:00 | Setup and skills |
| 1:00-1:30 | Research and plan check |
| 1:30-3:30 | Build |
| 3:30-4:30 | Deploy |
| 4:30-5:30 | GitHub, video, submit |

## 1. Setup
Check Node, Python, Git and gcloud:

    node -v
    python --version
    git --version
    gcloud --version

Create folder `bill-shock-ai`, copy the four .md files into it, open it in Antigravity
with the hackathon login.

## 2. Skills
In the project terminal:

    npx skills add google/skills

Select: Cloud Run Basics, Gemini Interactions API Skill.
Scope: Project (or Global). Agent: Antigravity.
Restart the chat so the skills load.

## 3. Research and plan (type / to find commands)

    /grill-me Read @research.md @PRD.md @PLAN.md and ask me what is unclear.

    Verify research.md against official tariff orders for <my state>. Mark anything you cannot confirm. Update the files.

    /plan Plan phase 1 of @PLAN.md. Do not write code until I approve.

## 4. Build (one prompt at a time)

    Do phase 1. Write a test for the expected result in PRD.md and run it.

    Do phase 2. Call both endpoints with the sample data and show the output.

    Do phase 3. Use a clean layout that works on a phone, with a large warning card.

    Do phase 4 with the Gemini Interactions API skill. Add an English, Hindi, Telugu choice. Test a live call.

    Test a bad CSV, an empty file and a missing API key. Fix what breaks.

If something fails:

    This error happened: <paste error, without keys>. Find the cause first, then fix it and test again.

## 5. Run locally
Get a key at https://aistudio.google.com/apikey. Put it in `.env`:

    GEMINI_API_KEY=your_key

Then:

    pip install -r requirements.txt
    uvicorn main:app --reload

Open http://127.0.0.1:8000

## 6. Deploy
Check that `.env` is listed in `.gitignore`. Replace the capital words.

    gcloud auth login
    gcloud config set project YOUR_PROJECT_ID
    gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
    gcloud run deploy bill-shock-ai --source . --region asia-south1 --allow-unauthenticated --set-env-vars GEMINI_API_KEY=YOUR_KEY

This makes the link public; visitors use your credits. Open the link on your phone.
Logs if it fails:

    gcloud run services logs read bill-shock-ai --region asia-south1

## 7. Save and submit
Create an empty repository in your personal GitHub, then:

    git init
    git add .
    git status
    (check that .env is NOT listed)
    git commit -m "Bill Shock AI"
    git branch -M main
    git remote add origin YOUR_REPO_URL
    git push -u origin main

Video (2 minutes): problem, load sample, show warning, show action, ask in your language, show Cloud Run link.
Update your 3 slides: problem, solution with screenshot, how it works (code calculates, Gemini explains).
Submit with the organisers' link.

## Final checklist
- [ ] Test passes
- [ ] Live Gemini call works
- [ ] Cloud Run link works
- [ ] No key in GitHub
- [ ] Screenshots and video saved on your own computer
- [ ] Submitted
