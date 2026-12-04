# DeliveryWatch model card

## Intended use

Rank newly approved orders for a fixed daily review budget. DeliveryWatch compares to the rule that orders with the fewest calendar days until their promise are reviewed first. Both methods share the same orders, budget, approval timestamp and deterministic tie-break. Outputs support staff prioritization. No intervention effect can be estimated from these data.

## Training and cohort

The public Olist snapshot provides a one-row-per-order cohort. A label is available only for valid delivered orders with delivery observed by each cutoff. Cancellation and unresolved orders have separate counts. Offline evidence applies to this delivered-order cohort and may differ from the set seen in live operations. See the [data dictionary](data-dictionary.md) for the checkout snapshot assumptions.

January through March 2018 validation uses a first fit with approvals in 2017 and deliveries observed before January 1. Validation matures before June 1. The locked model refits on approvals before June 1 with outcomes already observed. The final test covers June and July 2018 and matures through October 31. August approvals are reserved for operations replay. Split stops are exclusive.

DummyClassifier measures sanity, Logistic Regression is the interpretable candidate and a maximum-depth-8 Random Forest is the challenger. Random Forest must catch at least 20 additional late orders across validation days to displace Logistic Regression. FLAML runs as a separate 35-second benchmark on chronological train and validation. Final search and selection use validation only. SHAP contributions and the staff score comparisons describe model behavior.

## Results and reproducibility

The evidence runner exports the selected model, frozen test and daily metrics, outcome exclusions, validation comparisons, split dates, input schema, dependency versions, dataset fingerprint, Git revision and a reference score. The queue comparison reports late catches, precision and correctly flagged lead time. Average precision describes ranking across thresholds. The score is a model estimate on the delivered cohort and has no separate probability calibration step.

### Local Olist run

The validation period contained 20,596 eligible, mature delivered orders. At 20 reviews per day, DummyClassifier caught 210 late orders, Logistic Regression caught 424, Random Forest caught 481 and the promise-date rule caught 78. Average precision was 0.1279, 0.2301 and 0.2543 for the three models. The 57 additional validation catches selected Random Forest.

The separate 35-second FLAML CPU search selected its Random Forest estimator and recorded 523 late catches and 0.2741 average precision on validation. The locked test used the predefined manual finalist.

The locked test contained 12,115 eligible, mature delivered orders across 60 nonempty approval days. Of those orders, 264 were late. Both rankings used 1,169 review slots. June 2018 and July 2018 had the same budget and no threshold tuning after selection.

| Held-out test metric | Random Forest | Promise-date rule |
| --- | ---: | ---: |
| Late orders caught | 58 | 37 |
| Review precision | 4.96% | 3.17% |
| Mean lead days for correctly flagged late orders | 22.43 | 7.81 |
| Median lead days for correctly flagged late orders | 21.5 | 8 |
| Average precision | 0.04775 | 0.04590 |

The eligible test approvals excluded 120 unresolved-status records, 73 canceled or unavailable orders, 26 delivery timestamps before approval and 6 delivered-status records with no delivery timestamp. Across the raw snapshot, 160 orders lacked approval and 10 had a promise before approval. The replay ranks the completed historical approval day. Lead time uses the difference between the approval day's calendar date and the promised calendar date.

### Later-batch promotion check

The local Prefect deployment replayed 6,614 August approvals. It observed 6,495 delivery labels by the replay cutoff and kept 119 outcomes unresolved. The distribution of days until promise moved by 0.49 total variation distance, above the configured 0.20 threshold.

The candidate used 2,979 newly mature training labels. On the same 1,457 later holdout orders, it caught 14 late orders at the daily review budget and reached 0.0863 average precision. The incumbent caught 4 and reached 0.0192. FastAPI reproduced the candidate's registered example score and Prefect promoted it to version 2. The run report is written to `artifacts/monitoring/latest.json`.

Run the CPU evidence command or the Colab notebook from the [README](../README.md), then open `artifacts/evidence/metrics.json` and the SHAP plots. Orange provides a chronological visual comparison independent from the final test evaluation.
