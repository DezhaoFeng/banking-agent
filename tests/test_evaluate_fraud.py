"""Offline checks for the fraud evaluation: python -m unittest tests.test_evaluate_fraud"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evaluation.scripts import evaluate_fraud as ef

DATA = Path(__file__).resolve().parents[1] / "evaluation" / "data" / "fraud_eval.json"
ITEMS = json.loads(DATA.read_text(encoding="utf-8"))


def answer_for(query, customer_id):
    step = {
        "status": "ok",
        "data": {"artifacts": {"risk_scores": {
            "summary": "Total 2 tx: 1 high-risk",
            "results": [
                {"transaction_id": "a", "risk_level": "high"},
                {"transaction_id": "b", "risk_level": "low"},
            ],
        }}},
    }
    return {"final_answer": f"report for {customer_id}", "step_results": {"step1": step}}


class EvaluateFraudTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.ask = self.patch("ask", side_effect=answer_for)
        self.patch("find_owner", side_effect=lambda tx: f"owner-of-{tx}")

    def patch(self, name, **kwargs):
        patcher = mock.patch.object(ef, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            ef.main(["--data", str(DATA), "--out-dir", str(self.out), *args])
        return self.read("fraud_results.json"), self.read("fraud_summary.json")

    def read(self, name):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def test_data(self):
        self.assertEqual([i["id"] for i in ITEMS], [f"Q{n:02d}" for n in range(1, 31)])
        for i in ITEMS:
            self.assertEqual(set(i["criteria"]), set(ef.METRICS))
            self.assertEqual(i["scope"] == "transaction_owner", "transaction_id" in i)
            self.assertIn(i.get("transaction_id", ""), i["query"])

    def test_asks_as_cardholder_or_given_customer(self):
        results, summary = self.run_main("--customer-id", "42")
        self.assertEqual(results["Q01"]["customer_id"], f"owner-of-{ITEMS[0]['transaction_id']}")
        self.assertEqual(results["Q11"]["customer_id"], "42")
        self.assertEqual(results["Q11"]["high_risk_ids"], ["a"])
        self.assertEqual((summary["num_run"], summary["num_with_errors"], summary["mean_ratings"]), (30, 0, None))

    def test_customer_id_required(self):
        with self.assertRaises(SystemExit):
            self.run_main("--ids", "Q11")
        self.ask.assert_not_called()

    def test_resume_retries_errors_and_keeps_ratings(self):
        failed_step = {"final_answer": "x", "step_results": {"s": {"status": "error", "error_message": "db down"}}}
        self.ask.side_effect = [RuntimeError("429"), failed_step, *[answer_for("", "42")] * 28]
        results, summary = self.run_main("--customer-id", "42")
        self.assertEqual(summary["num_with_errors"], 2)
        self.assertEqual(results["Q02"]["errors"], ["s: db down"])

        results["Q03"]["ratings"] = {"relevance": 5, "completeness": 4, "readability": 3}
        ef.save(self.out / "fraud_results.json", results)
        self.ask.reset_mock(side_effect=True)
        self.ask.side_effect = answer_for
        _, summary = self.run_main("--customer-id", "42")
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(summary["num_with_errors"], 0)
        self.assertEqual(summary["mean_ratings"], {"relevance": 5.0, "completeness": 4.0, "readability": 3.0})


if __name__ == "__main__":
    unittest.main()
