# ML and AI improvement roadmap

This review covers the modelling layer: [features.py](../deliverywatch/features.py), [training.py](../deliverywatch/training.py), [evaluation.py](../deliverywatch/evaluation.py), [operations.py](../deliverywatch/operations.py), [scoring.py](../deliverywatch/scoring.py) and the [model card](model-card.md). The MLOps foundation is already strong: chronological splits, labels that are only used after they could have been observed, DVC, an MLflow registry, guarded promotion and rollback. The modelling itself has the most room to add value.

## Main finding: the model barely beats the rule on the test set

| | Validation (Jan–Mar 2018) | Locked test (Jun–Jul 2018) |
| --- | ---: | ---: |
| Random Forest average precision | 0.254 | **0.0478** |
| Promise-date rule average precision | — | **0.0459** |

Ranking quality fell by about 5× between validation and test. On the test set, the model is almost tied with the rule that reviews orders with the fewest days to promise. With only 264 late orders in the test set, the 58 vs 37 catches may not be statistically significant. Fixing this gap, and proving the fix, is the highest-value work.

## 1. Feature engineering (likely the biggest gain)

The model uses 6 inputs from 3 of the 9 Olist tables. All of the following are known at approval time:

- **Geography:** seller-to-customer haversine distance from the geolocation table, seller state, and a same-state flag.
- **Product:** category, weight, dimensions, and number of distinct sellers in the order.
- **Payment:** payment type, installments, and the delay from purchase to approval.
- **History features (as of approval time):** the seller's historical late rate and the route's typical delivery time, computed only from outcomes observed before the approval timestamp. The `labeled_at` cutoff logic is already the right foundation.
- **Slack:** promise date minus the expected delivery time for the route. The August drift report showed `days_to_promise` shifted by 0.49 total variation distance, which suggests a change in how promises are set. A relative slack feature should be more robust than raw days.
- **Calendar and load:** holidays, Black Friday, the May 2018 truckers' strike, and daily order volume.

## 2. Models and training

- Add gradient boosting: HistGradientBoosting, LightGBM or XGBoost. XGBoost is already installed for FLAML.
- **Match training to the real objective:** the model is trained on log loss but evaluated on the top 20 orders per day. Learning-to-rank with each approval day as a query group (XGBoost `rank:pairwise` or LambdaMART) optimizes the real goal.
- **Class imbalance:** the test late rate is about 2.2%. Compare `class_weight` or focal loss on catches at the daily budget.
- **Value-based weighting:** weight late orders by lead days, since an early catch is worth more than one 2 days before the promise.

## 3. More trustworthy evaluation

- **Rolling-origin backtesting** over several time-based folds instead of a single validation window. A single window let the Jan–Mar optimism through.
- **Paired bootstrap confidence intervals** over approval days, for late catches and average precision, model vs rule.
- **Calibration:** the model card states there is no probability calibration step, yet the UI shows probabilities. Add isotonic or Platt calibration, the Brier score and a reliability plot. This matters more when the late rate shifts between periods.
- **Per-segment metrics** by customer state and region, which also covers fairness.
- **Budget curve:** late catches at budgets from 5 to 100 per day, not only 20.

## 4. Reframe as a delivery-time problem

Predict **when** an order will arrive using survival analysis (Cox, or gradient-boosted survival models) or quantile regression. Unresolved orders become right-censored observations instead of being dropped, which matches the label-observation design. This gives the probability of being late for any promise date and can also suggest better promise dates.

## 5. Explanations

- `explain_score` swaps one input at a time against a single reference example, which can mislead. Use SHAP TreeExplainer at serving time and store the values with each score event.
- Add counterfactual explanations, such as "low risk if the promise were 4 days later", plus partial-dependence and ICE plots in the evidence report.

## 6. Monitoring and drift

- Add PSI and Kolmogorov–Smirnov tests, drift in the model's predictions, and changes in the late rate. Today only input features are checked, using total variation distance.
- Track performance as delayed labels arrive, with change detection such as CUSUM, Page-Hinkley or ADWIN.
- On retraining, rerun model selection across challengers instead of refitting the same `model_name`, and test time-decay sample weights.

## 7. Causal and decision-making angle

- Reserve 1–2 of the 20 daily review slots for randomly chosen orders. That randomness enables later off-policy evaluation and uplift modelling.
- Document the feedback-loop risk: once staff act on flagged orders, those outcomes no longer show what would have happened without review, so they bias future training labels.
- Forecast daily late-order volume to size the review budget dynamically instead of keeping a fixed 20.

## 8. Generative AI features, without leakage

- Have an LLM draft the customer-facing update from the order's risk drivers, with staff approval before it is sent.
- Olist review text and scores arrive after delivery, so they must never be model inputs. They can be used as a secondary outcome, for example sentiment analysis of late versus on-time orders.

## Suggested order

1. New features and gradient boosting.
2. Rolling backtests with bootstrap confidence intervals.
3. Calibration.
4. Ranking objective.
5. Survival model.
6. SHAP at serving time.
7. Better drift monitoring.

The first three directly address the near-tie with the rule and give defensible evidence.
