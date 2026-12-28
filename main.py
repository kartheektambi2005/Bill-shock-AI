"""FastAPI server for Bill Shock AI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from google import genai
from pydantic import BaseModel

from calc import (
    DEFAULT_CONTRACT_DEMAND,
    DEFAULT_DEMAND_RATE,
    DEFAULT_MULTIPLIER,
    DEFAULT_POWER_FACTOR,
    ValidationError,
    analyze_csv,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

SAMPLE_CSV_PATH = BASE_DIR / "sample.csv"
STATIC_DIR = BASE_DIR / "static"
SUPPORTED_LANGUAGES = {"english": "English", "hindi": "Hindi", "telugu": "Telugu"}
DEFAULT_GEMINI_MODEL = "gemini-helium"

app = FastAPI(title="Bill Shock AI")


class AskRequest(BaseModel):
    analysis: dict[str, Any]
    language: str = "English"
    question: str | None = None


@app.get("/")
def root() -> Any:
    index_path = STATIC_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(index_path)
    return JSONResponse(
        {
            "status": "ok",
            "message": "Bill Shock AI API is running. Web UI will be added in Phase 3.",
        }
    )


@app.post("/analyze")
async def analyze_endpoint(
    file: UploadFile | None = File(default=None),
    use_sample: bool = Form(default=False),
    contract_demand: str = Form(default=str(DEFAULT_CONTRACT_DEMAND)),
    power_factor: str = Form(default=str(DEFAULT_POWER_FACTOR)),
    demand_rate: str = Form(default=str(DEFAULT_DEMAND_RATE)),
    multiplier: str = Form(default=str(DEFAULT_MULTIPLIER)),
) -> dict[str, Any]:
    if use_sample:
        if not SAMPLE_CSV_PATH.is_file():
            raise HTTPException(status_code=500, detail="Sample CSV file is missing.")
        csv_text = SAMPLE_CSV_PATH.read_text(encoding="utf-8")
        is_sample = True
    elif file is not None:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="CSV file is empty.")
        try:
            csv_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail="CSV file must be valid UTF-8 text.",
            ) from exc
        is_sample = False
    else:
        raise HTTPException(
            status_code=400,
            detail="Please upload a CSV file or set use_sample=true.",
        )

    try:
        result = analyze_csv(
            csv_text=csv_text,
            contract_demand=contract_demand,  # type: ignore[arg-type]
            power_factor=power_factor,  # type: ignore[arg-type]
            demand_rate=demand_rate,  # type: ignore[arg-type]
            multiplier=multiplier,  # type: ignore[arg-type]
        )
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result["is_sample"] = is_sample
    return result


def _fallback_summary(analysis: dict[str, Any]) -> str:
    peak = analysis["peak"]
    rec = analysis["recommendation"]
    settings = analysis.get("settings", {})
    limit = settings.get("contract_demand", DEFAULT_CONTRACT_DEMAND)

    if not peak.get("over_limit"):
        return (
            f"Peak demand was {peak['kva']} kVA at {peak['time']}, which is within "
            f"the {limit} kVA limit. Estimated extra charge: Rs 0."
        )

    base = (
        f"Peak demand reached {peak['kva']} kVA at {peak['time']} "
        f"({peak['excess_kva']} kVA over the {limit} kVA limit), "
        f"with an estimated extra charge of Rs {peak['extra_charge']}."
    )
    rec_msg = rec.get("message", "")
    return f"{base} {rec_msg}".strip()


def _compact_analysis(analysis: dict[str, Any]) -> dict[str, Any]:
    blocks = analysis.get("blocks") or []
    compact_blocks = [
        {
            "time": b.get("time"),
            "total_kw": b.get("total_kw"),
            "kva": b.get("kva"),
            "over_limit": b.get("over_limit"),
        }
        for b in blocks
        if isinstance(b, dict)
    ]
    return {
        "is_sample": bool(analysis.get("is_sample", False)),
        "settings": analysis.get("settings", {}),
        "peak": analysis.get("peak", {}),
        "recommendation": analysis.get("recommendation", {}),
        "blocks": compact_blocks,
    }


def _extract_interaction_text(interaction: Any) -> str:
    text = getattr(interaction, "output_text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()

    # Fallback for older/alternate google-genai response shapes.
    outputs = getattr(interaction, "outputs", None)
    if outputs:
        parts = [
            getattr(item, "text", "")
            for item in outputs
            if isinstance(getattr(item, "text", None), str)
        ]
        joined = "\n".join(p.strip() for p in parts if p.strip())
        if joined:
            return joined

    steps = getattr(interaction, "steps", None)
    if steps:
        parts = []
        for step in steps:
            step_text = getattr(step, "text", None)
            if isinstance(step_text, str) and step_text.strip():
                parts.append(step_text.strip())
            content = getattr(step, "content", None)
            if isinstance(content, list):
                for item in content:
                    item_text = getattr(item, "text", None)
                    if isinstance(item_text, str) and item_text.strip():
                        parts.append(item_text.strip())
        if parts:
            return "\n".join(parts)

    raise RuntimeError("Gemini returned an empty response.")


def _call_gemini(
    analysis: dict[str, Any],
    language: str,
    question: str | None,
) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set.")

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    script_hint = {
        "English": "Write in simple, everyday English.",
        "Hindi": "Write in simple, everyday Hindi using Devanagari script.",
        "Telugu": "Write in simple, everyday Telugu using Telugu script.",
    }[language]

    system_instruction = (
        "You help small rice mill owners understand electricity demand penalties. "
        f"{script_hint} "
        "Keep the explanation short, clear, and non-technical (3 to 5 short sentences). "
        "Use ONLY the exact numbers, times, machine names, and code-verified recommendation "
        "in the provided JSON analysis. Never invent or recalculate numbers, and never "
        "suggest stopping a machine that was already running. "
        "If the question cannot be answered from the provided analysis data, say so plainly."
    )

    user_task = (
        f"Answer this question from the mill owner: {question.strip()}"
        if question and question.strip()
        else (
            "Explain in plain language: (1) whether demand crossed the limit and the estimated "
            "extra charge, (2) which machine caused the peak, and (3) the one clear action to take."
        )
    )

    prompt = (
        f"{user_task}\n\n"
        f"Analysis data (from verified calculation code):\n"
        f"{json.dumps(_compact_analysis(analysis), ensure_ascii=False)}"
    )

    client = genai.Client(api_key=api_key)
    interaction = client.interactions.create(
        model=model,
        system_instruction=system_instruction,
        input=prompt,
        timeout=30.0,
    )
    answer = _extract_interaction_text(interaction)
    return answer, model


@app.post("/ask")
def ask_endpoint(payload: AskRequest) -> dict[str, Any]:
    lang_key = payload.language.strip().lower()
    if lang_key not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=400,
            detail="Language must be English, Hindi, or Telugu.",
        )
    language = SUPPORTED_LANGUAGES[lang_key]

    analysis = payload.analysis
    if (
        not isinstance(analysis, dict)
        or not isinstance(analysis.get("peak"), dict)
        or not isinstance(analysis.get("recommendation"), dict)
    ):
        raise HTTPException(
            status_code=400,
            detail="Analysis payload must include 'peak' and 'recommendation' from /analyze.",
        )

    if not os.getenv("GEMINI_API_KEY", "").strip():
        return {
            "answer": _fallback_summary(analysis),
            "language": language,
            "source": "fallback",
            "error": (
                "GEMINI_API_KEY is not configured. Showing the calculated summary instead; "
                "add GEMINI_API_KEY to .env to enable Gemini explanations."
            ),
        }

    try:
        answer, model = _call_gemini(
            analysis=analysis,
            language=language,
            question=payload.question,
        )
        return {
            "answer": answer,
            "language": language,
            "source": "gemini",
            "model": model,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "answer": _fallback_summary(analysis),
            "language": language,
            "source": "fallback",
            "error": (
                f"Gemini explanation unavailable ({type(exc).__name__}). "
                "Showing the calculated summary instead."
            ),
        }
