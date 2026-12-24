"""
Run the 30 fraud queries through the full graph and save the answers for human rating.

Ratings (relevance, completeness, readability; 1-5) are filled in by hand in
fraud_results.json. Run the script again afterwards to refresh the averages.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, List

METRICS = ("relevance", "completeness", "readability")


def ask(query: str, customer_id: str) -> Dict[str, Any]:
    from src.run import run_task  # imported here so averages can be refreshed offline

    # No session_id: conversation memory would leak earlier answers into a re-run.
    return run_task(user_input=query, customer_id_number=customer_id)


def find_owner(transaction_id: str) -> str:
    """The SQL agent only returns the current customer's rows, so ask as the cardholder."""
    from src.utils.db import get_db_config, get_engine, run_read_only

    table = get_db_config()["table_name"]
    rows = run_read_only(
        get_engine(),
        f"SELECT customer_id_number FROM {table} WHERE transaction_id = :tx LIMIT 1",
        {"tx": transaction_id},
    )
    if not rows:
        raise LookupError(f"transaction {transaction_id} is not in table {table}")
    return str(rows[0]["customer_id_number"])


def run_query(item: Dict[str, Any], customer_id: str) -> Dict[str, Any]:
    start = time.time()
    answer, errors, risk_summaries, high_risk_ids = "", [], [], []
    try:
        if item["scope"] == "transaction_owner":
            customer_id = find_owner(item["transaction_id"])
        result = ask(item["query"], customer_id)
        answer = str(result.get("final_answer") or "")
        for step_id, step in (result.get("step_results") or {}).items():
            if step.get("status") == "error":
                errors.append(f"{step_id}: {step.get('error_message') or 'step failed'}")
            artifacts = (step.get("data") or {}).get("artifacts") or {}
            scores = artifacts.get("risk_scores") or {}
            if scores:
                risk_summaries.append(scores.get("summary"))
                high_risk_ids += [
                    r["transaction_id"] for r in scores.get("results") or [] if r["risk_level"] == "high"
                ]
        if not answer.strip():
            errors.append("empty final answer")
    except Exception as e:
        errors.append(repr(e))

    return {
        **item,
        "customer_id": customer_id,
        "final_answer": answer,
        "risk_summaries": risk_summaries,
        "high_risk_ids": high_risk_ids,
        "errors": errors,
        "elapsed_seconds": round(time.time() - start, 2),
        "ratings": {m: None for m in METRICS},
        "rating_notes": "",
    }


def summarize(results: Dict[str, Dict[str, Any]], total: int) -> Dict[str, Any]:
    rated = [r["ratings"] for r in results.values() if all(r["ratings"][m] is not None for m in METRICS)]
    return {
        "num_queries": total,
        "num_run": len(results),
        "num_with_errors": sum(1 for r in results.values() if r["errors"]),
        "num_rated": len(rated),
        "mean_ratings": {m: round(sum(r[m] for r in rated) / len(rated), 2) for m in METRICS} if rated else None,
    }


def save(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def main(argv: List[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="evaluation/data/fraud_eval.json")
    parser.add_argument("--out-dir", default="evaluation/output")
    parser.add_argument("--customer-id", default="", help="customer used for every query that names no known transaction")
    parser.add_argument("--ids", nargs="+", help="run only these queries, replacing saved answers and ratings")
    args = parser.parse_args(argv)

    items = json.loads(Path(args.data).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "fraud_results.json"
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {}

    if args.ids:
        unknown = set(args.ids) - {i["id"] for i in items}
        if unknown:
            parser.error(f"unknown ids: {sorted(unknown)}")
        todo = [i for i in items if i["id"] in args.ids]
    else:
        # Resume: skip queries that already have a clean answer.
        todo = [i for i in items if i["id"] not in results or results[i["id"]]["errors"]]
    if not args.customer_id and any(i["scope"] != "transaction_owner" for i in todo):
        parser.error("--customer-id is required for these queries; use a customer_id_number that exists in the table")

    for n, item in enumerate(todo, start=1):
        print(f"[{n}/{len(todo)}] {item['id']} {item['query']}", flush=True)
        results[item["id"]] = run_query(item, args.customer_id)
        for error in results[item["id"]]["errors"]:
            print(f"  error: {error}", flush=True)
        save(results_path, results)  # after every query, so an interrupted run can resume

    summary = summarize(results, len(items))
    save(out_dir / "fraud_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
