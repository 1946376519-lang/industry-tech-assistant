"""Explicit eight-pair loopback-only diagnostic; never runs during product/tests.

Use the existing app runtime with httpx, from this directory or repository root.
The caller must authorize model inference. No retries, external requests, env
reads, service restarts, weights changes, or replacement of an existing result.
"""
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parent
MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"


def main():
    fixture_bytes = (ROOT / "cases.json").read_bytes()
    fixture = json.loads(fixture_bytes)
    result_path = ROOT / "results.json"
    if result_path.exists():
        raise SystemExit("Existing frozen results preserved; choose a new evidence directory to rerun.")
    papers = [{key: record[key] for key in ("id", "title", "abstract")} | {"original_rank": i}
              for i, record in enumerate(fixture["records"], 1)]
    output = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
              "scope": fixture["scope"], "actual_pair_forwards": 0, "runs": []}
    with httpx.Client(timeout=60, trust_env=False, follow_redirects=False) as client:
        for name, query in fixture["queries"].items():
            response = client.post("http://127.0.0.1:8765/rerank",
                                   json={"ranking_query": query, "papers": papers})
            response.raise_for_status()
            payload = response.json()
            if payload.get("model") != MODEL or payload.get("revision") != REVISION:
                raise ValueError("Unexpected local model metadata")
            rows = payload["scores"]
            if len(rows) != len(papers) or {r["id"] for r in rows} != {p["id"] for p in papers}:
                raise ValueError("Mismatched local score IDs")
            for row in rows:
                row["display_score"] = math.tanh(row["raw_score"] / 2)
                ids = row.pop("input_ids")
                passage = row.pop("passage_used")
                row["input_ids_sha256"] = hashlib.sha256(
                    json.dumps(ids, separators=(",", ":")).encode("utf-8")).hexdigest()
                row["passage_used_sha256"] = hashlib.sha256(passage.encode("utf-8")).hexdigest()
            scores = {r["id"]: r["raw_score"] for r in rows}
            orderings = [{**rule, "observed": scores[rule["more_relevant"]] > scores[rule["less_relevant"]]}
                         for rule in fixture["expected_core_orderings"]]
            output["actual_pair_forwards"] += len(rows)
            output["runs"].append({"query_variant": name, "query_sha256": fixture["query_sha256"][name],
                                   "pair_sha256": fixture["pair_sha256"][name],
                                   "expected_core_orderings": orderings, "payload": payload})
            print(json.dumps({"variant": name, "scores": [{"id": r["id"], "raw_score": r["raw_score"],
                              "display_score": r["display_score"]} for r in rows], "orderings": orderings},
                             ensure_ascii=True), flush=True)
    with result_path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(output, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
