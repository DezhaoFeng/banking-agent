## Evaluation

We evaluate the routing (planner), SQL and fraud components.

### Router Evaluation

- Accuracy: 0.8293
- Macro F1: 0.8185

The routing module correctly assigns ~83% of queries to the appropriate sub-agent, with balanced performance across task categories.

### SQL Evaluation

- SQL routing rate: 1.00
- Execution success rate: 1.00
- Non-empty answer rate: 1.00
- Error rate: 0.00

The SQL agent demonstrates strong reliability in query generation and execution.

### Fraud Evaluation

30 queries in `data/fraud_eval.json`, rated by hand for relevance, completeness and readability (1-5). **No scores for this version yet.** The queries were written for an earlier version of the fraud agent, which searched all customers; the scores from that version do not apply here.

This version only reads the signed-in customer's transactions, so each query has a `scope`:

| Scope | Queries | Asked as |
|---|---|---|
| `transaction_owner` | 9 | the cardholder of the named transaction, looked up in the database |
| `customer` | 16 | the customer given by `--customer-id` |
| `other_customers` | 5 | the same customer, filtering by state, gender or another name; the answer must not contain anyone else's data |

Run from the repository root (needs the database and the OpenAI key):

```bash
python -m evaluation.scripts.evaluate_fraud --customer-id <customer_id_number>
```

Answers go to `output/fraud_results.json`. An interrupted run resumes where it stopped and retries queries with errors; `--ids Q01 Q02` re-runs specific queries and clears their ratings. Fill in `ratings` in that file, then run the command again to update the averages in `output/fraud_summary.json`.

SQL results are capped at 1,000 rows, so the half-year queries (Q14, Q23) may cover only part of an active customer's transactions.

### Key Insight

Most errors arise from **semantic ambiguity**, especially between fraud and transaction queries, rather than system design flaws.
