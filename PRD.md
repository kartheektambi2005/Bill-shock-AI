# PRD: Bill Shock AI

## Problem
Small rice mills pay penalties when demand crosses the contract demand, and do not know which machine caused it.

## User
Mill owner or operator, on a phone or laptop, with little technical knowledge.

## User stories
- I upload a CSV (or load sample data) and see if I crossed my limit.
- I see which machines caused the peak.
- I get one clear action: which machine to start later.
- I ask a question and get an answer in English, Hindi or Telugu.

## Features (must have)
1. Sample data button and CSV upload (strict validation with plain-English errors for empty/bad CSVs)
2. Editable settings: contract demand (100 kVA), power factor (0.9), demand rate (Rs 400/kVA), multiplier (2x), labeled on screen as example values
3. Mobile-friendly load chart with a contract-demand limit line and a prominent warning card
4. Highest peak across all blocks, excess kVA, estimated extra charge (all calculated in code)
5. Recommendation checked by code (delay only the largest machine newly started in the peak block to the earliest later time where its full run stays at or below the limit; never stop an already-running machine), explained by Gemini with Q&A in English, Hindi, or Telugu (UI labels stay in English)

## Not building
Login, database, sensors, automatic machine control, state tariff presets, or translated UI chrome.

## Success
- Sample data: peak 106.1 kVA, limit 100 kVA, extra charge about Rs 4,889
- Only `polisher_2` newly starts at 10:00; moving its run to a later block brings 10:00 to 86.1 kVA and keeps every block of its shifted run ≤ 100 kVA
- Bad CSV, empty file, and missing/failing Gemini API key show clear errors without crashing (numbers still display if Gemini fails)
- Public Cloud Run link works on a phone
