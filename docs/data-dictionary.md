# Data dictionary

| Field | Source and use |
| --- | --- |
| `order_id` | Olist order key during offline evaluation. The replay export substitutes order-preserving identifiers such as `OL-000001`. Operations replay uses `OPS-` and fictional fixtures use `FIX-`. IDs break ties after approval time and never enter the model. |
| `approved_at` | Olist `order_approved_at`. Used for chronological splits, days and tie-breaking. Olist timestamps are treated as local wall time. |
| `promised_at` | `order_estimated_delivery_date`. Assumed to be the promise in effect at approval. The Olist snapshot cannot establish whether a promise was subsequently edited. |
| `approval_weekday` | Local approval calendar weekday from 0 for Monday through 6 for Sunday. |
| `days_to_promise` | Calendar date difference from approval to promise. Rows lacking an approval or promise and rows with a promise before the approval date are excluded. |
| `item_count` | Number of order-item lines, aggregated by order before joining. Assumed fixed with the completed basket at approval. |
| `basket_value` | Sum of order-item prices in BRL. Represents the checkout basket committed at approval. |
| `freight_value` | Sum of item-level checkout freight charges in BRL. Uses the billed charge available at checkout. |
| `customer_state` | Destination state joined on the Olist customer key. Assumed known at checkout when a customer supplies their delivery address. |
| `delivered_at` | Actual customer delivery timestamp. Used only for labels, cutoff checks and historical timeline display. |
| `label_observed_at` | Recorded delivery time or bundle label availability time. Used to exclude outcomes that had yet to arrive. |
| `late` | 1 when an observed valid delivered order arrived after the promised **calendar date**, 0 when observed delivery arrived on or before it. Null for cancelled, unresolved, impossible or ineligible records. |
| `feature_snapshot`, `probability`, `version`, `scored_at`, `context` | Immutable score-event contract. `scored_at` records the local processing time for replay and serving records. The simulated decision time is the historical approval timestamp. |
| `Activity.kind` | Staff `review`, published `update` or customer `receipt`. The authenticated customer's timeline includes public activities and historical approval and delivery events. |
| `source` | `fixture` for fictional orders and outcomes, `olist` for the locked test replay, `operations` for the separate later Olist batch. All staff and customer actions are simulated. |

Missing checkout inputs are preserved. Numeric imputation, scaling and category encoding are fitted on training rows. Later order status, carrier dates, reviews, delivery timestamp and computed outcomes are outside the feature list.
