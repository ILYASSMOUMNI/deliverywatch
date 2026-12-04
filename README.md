# DeliveryWatch

DeliveryWatch is a delivery control tower for a fictional retailer. It prioritizes approvals for a staff review budget of 20 orders per day, records internal reviews, and publishes staff updates to a Flutter customer timeline. Model evidence uses historical [Olist orders](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). Staff and customer actions are simulated. The measured outcome is queue prioritization. The data cannot estimate the effect of an intervention.

## Run the local demo

Use Docker Desktop with Linux containers and Docker Compose. From the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
$env:GIT_REVISION = git rev-parse HEAD
docker compose up -d --build
docker compose ps
```

| Interface | Local address |
| --- | --- |
| Staff web app and API proxy | [http://127.0.0.1:8080](http://127.0.0.1:8080) |
| MLflow tracking and registry | [http://127.0.0.1:5000](http://127.0.0.1:5000) |
| Prefect monitoring runs | [http://127.0.0.1:4200](http://127.0.0.1:4200) |
| Node-RED service health | [http://127.0.0.1:1880/deliverywatch](http://127.0.0.1:1880/deliverywatch) |
| Node-RED flow editor | [http://127.0.0.1:1880](http://127.0.0.1:1880) |

| Demo account | Login | Password |
| --- | --- | --- |
| Staff quick login | `test` | `test` |
| Staff | `staff@deliverywatch.test` | `staff-demo-2026` |
| Customer Maya (Android quick login) | `test` | `test` |
| Customer Maya | `maya@deliverywatch.test` | `customer-demo-2026` |
| Customer Noah | `noah@deliverywatch.test` | `customer-demo-2026` |

The quick logins are available with demo accounts enabled and the default password configured for the corresponding role. Demo accounts are seeded once into PostgreSQL. Record `FIX-1200` belongs to Maya and supports receipt confirmation. `FIX-1201` belongs to Noah. Fixtures are visibly labeled. The promise-date queue works immediately. Model probabilities appear only after the registry has a model. When the app loads a registered model, fixture scores are predictions on fictional inputs.

## Train and import evidence

Place the Kaggle ZIP at `data/olist.zip`. Three extracted CSVs in an equivalent folder also work for training. Use Python 3.12 or 3.13 for the pinned ML stack.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m deliverywatch.evidence data/olist.zip --output artifacts/evidence
```

For Colab CPU, create the source ZIP with `python scripts/colab_source.py`. Open [01_train_deliverywatch_colab.ipynb](notebooks/01_train_deliverywatch_colab.ipynb), upload `artifacts/deliverywatch-colab-source.zip` plus the Kaggle ZIP when prompted, and choose **Run all**. The first cell also accepts Drive paths. Return the downloaded **deliverywatch-olist.zip**. The notebook, local runner and Prefect use the same feature and model package. Train and validation CSVs for Orange and the two SHAP plots are next to the local evidence ZIP.

Import your trusted export after the API starts. The first activation verifies bundle checksums, pinned model dependencies and the recorded example score. FastAPI must also load the specific MLflow version and reproduce the expected score before the champion alias is set.

```powershell
docker compose exec api python -m deliverywatch.manage import-model /app/artifacts/evidence/deliverywatch-olist.zip --trusted --activate
```

For a returned Colab ZIP, place the file under `artifacts/evidence/` first. Repeat the command without `--activate` to register another trusted version while there is an incumbent. Use the flow or explicit rollback to move the alias. Only import bundles you created or can independently trust because the pipeline uses executable Python serialization.

DVC tracks the dataset ZIP and the chronological split definition. The Git repository contains DVC pointers and a readable copy of the split contract for the notebook and Docker builds. To reproduce the versioned split snapshot locally, run the following commands from the project root. DVC cache and the downloaded source stay local.

```powershell
Copy-Item splits/olist.json data/splits.json
dvc add data/olist.zip data/splits.json
dvc status --json data/olist.zip.dvc data/splits.json.dvc
```

## Jury walkthrough

1. Open **Queue replay**, select **Olist held-out history**, choose **11 Jul 2018** and keep capacity at **20**. On this example day the two queues caught four and one late order, respectively. The evidence report gives the full period results and daily counts.
2. Open a ranked order and note its recorded model version. The staff explanation compares one input at a time with the registered model’s reference example. The notebook includes global and local SHAP explanations.
3. Save an internal review, then publish a short customer-facing update. Sign in as Maya in Flutter, search for the same order ID or refresh **My orders**, and open the timeline. The staff note stays private. On a delivered order, confirm receipt. Historical replay orders are assigned to a fictional account.
4. Replay the later August approvals, refresh the staff web app, and choose **Olist later batch**.
   ```powershell
   docker compose exec api python -m deliverywatch.manage replay-later /app/data/olist.zip
   ```
5. In Prefect, open **Deployments → deliverywatch-monitor → Quick run**. The deployment also runs daily at 08:00 UTC. Read the run log and `artifacts/monitoring/latest.json` for drift, missingness, label counts, the measured queue performance and the promotion decision. To exercise the comparison manually even when drift remains below threshold, use **Custom run** with `force=true`. The label and promotion gates still apply. `as_of` can move the replay clock to an earlier date after August 20 to show unresolved orders.
6. Open the Node-RED health page or the editor's debug panel. The version-specific smoke probe is private to the backend network. Every recorded approval score retains its model version after an alias change.

## Run Flutter on Android

Install Flutter with the Android SDK, run `flutter doctor`, and start an emulator or connect a USB-debugging-enabled device. The app uses the same API behind the web gateway. From the repository root:

```powershell
Set-Location mobile
flutter pub get
flutter devices
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8080
```

The emulator uses `10.0.2.2` to reach the host. For a USB-connected physical device, run `adb reverse tcp:8080 tcp:8080` and launch with `--dart-define=API_BASE_URL=http://127.0.0.1:8080`. For a trusted Wi-Fi demo, set `BIND_HOST` to the host's LAN address in `.env`, recreate `web` with `docker compose up -d web`, allow that address and port through the local firewall, and use the same LAN address in the Dart define. Local HTTP is enabled in the Android debug build. MLflow, Prefect and Node-RED keep their loopback bindings.

## Operations and verification

- **Reload** — the API resolves the champion alias on new live scoring requests. The cache is keyed by immutable MLflow version. Held-out and later replay queues use their recorded scores. A disconnected or missing model produces an unscored live queue.
- **Rollback** — run `docker compose exec api python -m deliverywatch.manage rollback <version>`. The command probes the target through FastAPI and updates the alias only after the score matches. Previously logged scores keep their original versions.
- **Stop** — `docker compose down` stops services and preserves PostgreSQL, MLflow, Prefect and Node-RED storage. Host evidence and monitoring files remain in `artifacts/`.
- **Checks** — run `python -m pytest -q`, `npm --prefix web ci`, `npm --prefix web run build`, and from `mobile/` run `flutter analyze` and `flutter test`.

See the [model card](docs/model-card.md), [data dictionary](docs/data-dictionary.md), [architecture](docs/architecture.md), [Orange canvas guide](docs/orange-canvas.md), [ML roadmap](docs/ml-roadmap.md) and [Node-RED export](ops/node-red-flows.json).
