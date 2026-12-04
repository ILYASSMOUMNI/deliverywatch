"""Prefect entry points for scheduled and on-demand monitoring runs."""
import json
import os
from pathlib import Path

from prefect import flow, get_run_logger

from deliverywatch.db import session_factory
from deliverywatch.operations import monitor_and_retrain
from deliverywatch.registry import Registry


@flow(name="DeliveryWatch monitoring and retraining", log_prints=True)
def monitor(dataset: str = "/app/data/olist.zip", as_of: str | None = None, force: bool = False):
    result = monitor_and_retrain(session_factory(), Registry(), dataset, as_of=as_of, force=force)
    output_dir = Path(os.getenv("MONITOR_OUTPUT", "/app/artifacts/monitoring"))
    output_dir.mkdir(parents=True, exist_ok=True)
    temporary = output_dir / f".latest-{os.getpid()}.json"
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(output_dir / "latest.json")
    get_run_logger().info("%s | observed=%s unresolved=%s candidate=%s", result["decision"],
                          result.get("observed", 0), result.get("unresolved", 0),
                          result.get("candidate_version"))
    return result


if __name__ == "__main__":
    monitor.serve(name="deliverywatch-monitor", cron="0 8 * * *", limit=1)
