"""Unit tests for calc.py and sample.csv."""

import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from calc import ValidationError, analyze_csv
import main
from main import app

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_CSV_PATH = BASE_DIR / "sample.csv"


class TestBillShockCalc(unittest.TestCase):
    def test_sample_csv_matches_prd_success_criteria(self) -> None:
        csv_text = SAMPLE_CSV_PATH.read_text(encoding="utf-8")
        result = analyze_csv(csv_text)

        self.assertEqual(len(result["blocks"]), 16)

        peak = result["peak"]
        self.assertEqual(peak["time"], "10:00")
        self.assertEqual(peak["total_kw"], 95.5)
        self.assertEqual(peak["kva"], 106.1)
        self.assertEqual(peak["excess_kva"], 6.1)
        self.assertEqual(peak["extra_charge"], 4889)
        self.assertTrue(peak["over_limit"])
        self.assertEqual(peak["newly_started"], ["polisher_2"])

        rec = result["recommendation"]
        self.assertEqual(rec["status"], "move_found")
        self.assertEqual(rec["machine"], "polisher_2")
        self.assertEqual(rec["from_time"], "10:00")
        self.assertEqual(rec["to_time"], "10:15")
        self.assertEqual(rec["run_blocks"], 2)
        self.assertEqual(rec["peak_block_kva_before"], 106.1)
        self.assertEqual(rec["peak_block_kva_after"], 86.1)
        self.assertLessEqual(rec["shifted_run_max_kva"], 100.0)
        self.assertEqual(rec["shifted_run_max_kva"], 90.0)
        self.assertEqual(rec["new_overall_peak_kva"], 90.0)

        blocks_by_time = {b["time"]: b for b in result["blocks"]}
        self.assertEqual(blocks_by_time["10:00"]["after_kva"], 86.1)
        self.assertEqual(blocks_by_time["10:30"]["after_kva"], 90.0)

    def test_within_limit_returns_zero_charge_and_no_move(self) -> None:
        csv_text = SAMPLE_CSV_PATH.read_text(encoding="utf-8")
        result = analyze_csv(csv_text, contract_demand=120.0)

        self.assertEqual(result["peak"]["excess_kva"], 0.0)
        self.assertEqual(result["peak"]["extra_charge"], 0)
        self.assertFalse(result["peak"]["over_limit"])
        self.assertEqual(result["recommendation"]["status"], "within_limit")

    def test_never_stops_already_running_machine(self) -> None:
        csv_text = "\n".join(
            [
                "time,machine,kw",
                "09:45,husker,50",
                "09:45,whitener,40",
                "10:00,husker,55",
                "10:00,whitener,45",
                "10:15,husker,30",
            ]
        )
        result = analyze_csv(csv_text, contract_demand=100.0, power_factor=0.9)
        self.assertEqual(result["peak"]["time"], "10:00")
        self.assertEqual(result["peak"]["newly_started"], [])
        self.assertEqual(result["recommendation"]["status"], "no_safe_move")

    def test_picks_largest_newly_started_machine(self) -> None:
        csv_text = "\n".join(
            [
                "time,machine,kw",
                "09:45,whitener,75",
                "10:00,whitener,75",
                "10:00,sorter,7.5",
                "10:00,polisher_2,18",
                "10:15,whitener,50",
            ]
        )
        result = analyze_csv(csv_text, contract_demand=100.0, power_factor=0.9)
        rec = result["recommendation"]
        self.assertEqual(rec["status"], "move_found")
        self.assertEqual(rec["machine"], "polisher_2")
        self.assertEqual(rec["to_time"], "10:15")
        self.assertLessEqual(rec["peak_block_kva_after"], 100.0)

    def test_whole_run_check_skips_unsafe_second_block(self) -> None:
        # polisher_2 (18 kW) newly starts at 10:00 and runs for 2 blocks (10:00, 10:15).
        # Shifting to 10:15 puts its second block at 10:30 (base 80 + 18 = 98 kW -> 108.9 kVA > 100).
        # Shifting to 10:30 puts its first block at 10:30 (base 80 + 18 = 98 kW -> > 100).
        # Earliest safe start for the whole 2-block run is 10:45 (10:45 & 11:00).
        csv_text = "\n".join(
            [
                "time,machine,kw",
                "09:45,whitener,75",
                "10:00,whitener,75",
                "10:00,polisher_2,18",
                "10:15,whitener,50",
                "10:15,polisher_2,18",
                "10:30,whitener,80",
                "10:45,whitener,50",
                "11:00,whitener,50",
            ]
        )
        result = analyze_csv(csv_text, contract_demand=100.0, power_factor=0.9)
        rec = result["recommendation"]
        self.assertEqual(rec["status"], "move_found")
        self.assertEqual(rec["machine"], "polisher_2")
        self.assertEqual(rec["run_blocks"], 2)
        self.assertEqual(rec["to_time"], "10:45")
        self.assertLessEqual(rec["shifted_run_max_kva"], 100.0)

    def test_no_safe_move_when_no_later_slot_fits(self) -> None:
        csv_text = "\n".join(
            [
                "time,machine,kw",
                "09:45,whitener,75",
                "10:00,whitener,75",
                "10:00,polisher_2,18",
                "10:15,whitener,80",
            ]
        )
        result = analyze_csv(csv_text, contract_demand=100.0, power_factor=0.9)
        self.assertEqual(result["recommendation"]["status"], "no_safe_move")

    def test_validation_rejects_bad_csv_and_settings(self) -> None:
        bad_csvs = [
            "",
            "   \n  ",
            "time,machine,kw\n",
            "time,device,kw\n10:00,husker,22\n",
            "time,machine,kw\n10:00,husker,abc\n",
            "time,machine,kw\n10:00,husker,-5\n",
            "time,machine,kw\n10:00,husker,22\n10:00,husker,22\n",
            "time,machine,kw\n25:00,husker,22\n",
            "time,machine,kw\n10:00,husker,22,extra\n",
        ]
        for bad in bad_csvs:
            with self.subTest(csv=bad):
                with self.assertRaises(ValidationError):
                    analyze_csv(bad)

        valid_csv = "time,machine,kw\n10:00,husker,22\n"
        bad_settings = [
            {"contract_demand": 0},
            {"power_factor": 0},
            {"power_factor": 1.2},
            {"demand_rate": -10},
            {"multiplier": 0},
        ]
        for kwargs in bad_settings:
            with self.subTest(settings=kwargs):
                with self.assertRaises(ValidationError):
                    analyze_csv(valid_csv, **kwargs)


class TestApiEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_root_serves_html_ui(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers["content-type"])
        html = resp.text
        for expected in (
            "Bill Shock AI",
            "See the demand peak and know what to do before it raises your bill.",
            "Code calculates",
            "Load Sample Data",
            "Upload CSV File",
            "Example tariff values",
            "Sample data",
            'id="settings-panel"',
            'id="kpi-peak"',
            'id="kpi-limit"',
            'id="kpi-charge"',
            'id="kpi-status"',
            'id="action-card"',
            'id="load-chart"',
            'data-lang="English"',
            'data-lang="Hindi"',
            'data-lang="Telugu"',
        ):
            self.assertIn(expected, html)

    def test_analyze_sample_and_ask_endpoints(self) -> None:
        resp = self.client.post("/analyze", data={"use_sample": "true"})
        self.assertEqual(resp.status_code, 200)
        analysis = resp.json()
        self.assertTrue(analysis["is_sample"])
        self.assertEqual(analysis["peak"]["kva"], 106.1)
        self.assertEqual(analysis["peak"]["extra_charge"], 4889)
        self.assertEqual(analysis["recommendation"]["machine"], "polisher_2")
        self.assertEqual(analysis["recommendation"]["to_time"], "10:15")

        ask_resp = self.client.post(
            "/ask",
            json={
                "analysis": analysis,
                "language": "English",
                "question": "Which machine caused the penalty?",
            },
        )
        self.assertEqual(ask_resp.status_code, 200)
        ask_data = ask_resp.json()
        self.assertEqual(ask_data["language"], "English")
        self.assertIn("106.1", ask_data["answer"])
        self.assertIn("polisher_2", ask_data["answer"])

    def test_analyze_uploaded_csv_file(self) -> None:
        csv_bytes = SAMPLE_CSV_PATH.read_bytes()
        resp = self.client.post(
            "/analyze",
            files={"file": ("mill.csv", csv_bytes, "text/csv")},
            data={"contract_demand": "100", "power_factor": "0.9"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_sample"])
        self.assertEqual(data["peak"]["kva"], 106.1)

    def test_analyze_rejects_empty_and_bad_csv(self) -> None:
        empty_resp = self.client.post(
            "/analyze",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        self.assertEqual(empty_resp.status_code, 400)

        bad_resp = self.client.post(
            "/analyze",
            files={"file": ("bad.csv", b"col1,col2\n1,2\n", "text/csv")},
        )
        self.assertEqual(bad_resp.status_code, 400)

        missing_resp = self.client.post("/analyze")
        self.assertEqual(missing_resp.status_code, 400)

    def test_ask_rejects_invalid_language(self) -> None:
        resp = self.client.post(
            "/ask",
            json={"analysis": {"peak": {}, "recommendation": {}}, "language": "French"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_ask_missing_api_key_returns_clear_fallback(self) -> None:
        analysis = self.client.post("/analyze", data={"use_sample": "true"}).json()
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            resp = self.client.post(
                "/ask",
                json={"analysis": analysis, "language": "Hindi"},
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["source"], "fallback")
        self.assertEqual(data["language"], "Hindi")
        self.assertIn("GEMINI_API_KEY", data["error"])
        self.assertIn("106.1", data["answer"])

    def test_ask_calls_gemini_interactions_api_in_all_languages(self) -> None:
        analysis = self.client.post("/analyze", data={"use_sample": "true"}).json()
        for lang, sample_reply in (
            ("English", "Start polisher_2 at 10:15 to avoid the Rs 4889 charge."),
            ("Hindi", "10:15 पर polisher_2 शुरू करें ताकि Rs 4889 का अतिरिक्त शुल्क न लगे।"),
            ("Telugu", "Rs 4889 అదనపు ఛార్జీని నివారించడానికి polisher_2 ను 10:15 కి ప్రారంభించండి."),
        ):
            with self.subTest(language=lang):
                fake_client = MagicMock()
                fake_client.interactions.create.return_value = SimpleNamespace(
                    output_text=sample_reply
                )
                with patch.dict(
                    os.environ,
                    {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": ""},
                    clear=False,
                ), patch.object(main.genai, "Client", return_value=fake_client):
                    resp = self.client.post(
                        "/ask",
                        json={
                            "analysis": analysis,
                            "language": lang,
                            "question": "What should I do?",
                        },
                    )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertEqual(data["source"], "gemini")
                self.assertEqual(data["model"], "gemini-helium")
                self.assertEqual(data["language"], lang)
                self.assertIsNone(data["error"])
                self.assertEqual(data["answer"], sample_reply)

                call_kwargs = fake_client.interactions.create.call_args.kwargs
                self.assertEqual(call_kwargs["model"], "gemini-helium")
                self.assertIn(lang, call_kwargs["system_instruction"])
                self.assertIn("106.1", call_kwargs["input"])
                self.assertIn("polisher_2", call_kwargs["input"])

    def test_ask_respects_gemini_model_override_and_handles_api_error(self) -> None:
        analysis = self.client.post("/analyze", data={"use_sample": "true"}).json()
        fake_client = MagicMock()
        fake_client.interactions.create.side_effect = RuntimeError("service busy")

        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "gemini-custom-test"},
            clear=False,
        ), patch.object(main.genai, "Client", return_value=fake_client):
            resp = self.client.post(
                "/ask",
                json={"analysis": analysis, "language": "Telugu"},
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["source"], "fallback")
        self.assertIn("RuntimeError", data["error"])
        self.assertIn("106.1", data["answer"])
        self.assertEqual(
            fake_client.interactions.create.call_args.kwargs["model"],
            "gemini-custom-test",
        )


if __name__ == "__main__":
    unittest.main()
