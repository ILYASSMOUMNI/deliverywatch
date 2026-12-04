# Architecture

```mermaid
flowchart LR
    Staff["Staff · React"] --> Gateway["Local web gateway"]
    Customer["Customer · Flutter Android"] --> Gateway
    Gateway --> API["FastAPI · Auth, queues, operations"]
    API --> PG["PostgreSQL · Accounts, orders, scores, activity"]
    API --> Registry["MLflow · Runs, versions, champion alias"]
    Colab["Colab or local CPU · Offline evidence"] --> Bundle["Verified model ZIP"]
    DVC["DVC · Olist and split snapshots"] --> Colab
    Bundle --> Registry
    Prefect["Prefect · Monitor, compare, promote"] --> PG
    Prefect --> DVC
    Prefect --> Registry
    Prefect -->|Version-specific inference probe| API
    NodeRed["Node-RED · Service health"] --> API
```

The gateway exposes only the web app and public API. PostgreSQL is on the Compose network. MLflow, Prefect and Node-RED bind to host loopback. Android debug clients reach the gateway through emulator routing, ADB reverse or the explicitly configured LAN address.

PostgreSQL keeps the transport endpoints, internal notes and customer events in one transaction store. Customer reads use the authenticated account ID. A staff review and a published update are separate records. Receipt confirmation acquires the order row lock and repeats safely. The API persists each scoring version, timestamp and approval feature snapshot. The queue uses the score from that source and day. Model activation and rollback serialize alias changes across the local operators using a PostgreSQL advisory lock.

Prefect uses a replay clock for the later Olist batch. It observes only labels with delivery timestamps before the clock. Its report contains feature missingness and total variation distance from the fixed per-version reference bins. Its outcome metrics are grouped by the original scoring version. By default a total variation distance of at least 0.20 or a missing rate increase of at least 0.10 fires the trigger. The training cutoff is August 20. The candidate fits on the earlier Olist training cohort and newly observed pre-cutoff August orders. The held-out comparison uses the same mature August 20–31 orders and the same daily budget for both versions. The gates require 300 new training labels, 150 holdout labels, 80% holdout coverage, at least as many late catches, and 0.005 AP improvement. The final gate uses HTTP to load and score the explicit candidate version through FastAPI, then updates the MLflow alias if it still points to the expected incumbent.

Node-RED polls readiness and recent API telemetry every 15 seconds. It alerts on a failed check, registry unavailability, any observed server errors or p95 above 1 second. The API telemetry window covers the previous five minutes, capped at 500 requests per process. The service health page and flow editor display the alert.
