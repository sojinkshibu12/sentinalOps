# Infrastructure anomaly detection lab

Open the [executed notebook](experiments.ipynb) to inspect the data, train two detectors and compare errors by scenario. The lab runs independently of Docker, Kafka and the live incident service. It produces offline models and never sends alerts.

## Reproduce the experiment

Run from the repository root in Ubuntu WSL2 with Python 3.12, venv, curl and util-linux. Reuse the root virtual environment if it already exists.

```bash
test -d .venv || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r ml/requirements.txt
python ml/datasets/fetch_rca.py
python -m unittest ml.test_experiments
python ml/run_notebook.py
```

The runner starts a local Python kernel and saves the notebook after successful execution. For interactive work, open it in VS Code with the Jupyter extension and select the root .venv kernel. The included [local recording](datasets/local.csv) makes workload generation optional.

To collect fresh measurements, run the following commands. Collection takes about three minutes and replaces the CSV after all six runs finish. Expect different machine timings and scores.

```bash
python ml/lab/collect.py
python -m unittest ml.test_experiments
python ml/run_notebook.py
```

## What gets measured

The driver starts a fresh FastAPI worker per run on a temporary private Unix socket. The worker has a 256 MiB address space limit and a 25-second soft CPU time limit. The endpoint intentionally blocks during stress tests. Keep it private. SQLite runs in memory. The driver measures worker resources with psutil and responses with HTTPX. The worker also exposes Prometheus counters and a histogram at `/metrics` on the socket.

Each run begins with 12 baseline windows, shuffles five active interventions and ends with a stopped worker. Each intervention lasts six windows. Windows target 0.5 seconds and include the last request's completion time.

| Scenario | Intervention |
|---|---|
| normal | 9–15 requests per second with an indexed lookup |
| high_traffic | 65–90 requests per second on the same path |
| cpu | 35 ms of arithmetic per request |
| memory | Hold an extra 48 MiB |
| slow_db | Aggregate a 750 × 750 SQLite cross join |
| http_errors | Return HTTP 503 on alternate requests |
| failure | Stop only the worker and continue probing |

CPU is a fraction of one core. Memory is RSS divided by a 128 MiB reference budget. Throughput counts completed HTTP responses, including 503s. Latency is mean client time in milliseconds. Error rate counts 5xx responses divided by completed responses. Offline windows have zero throughput and four unavailable measurements out of five, giving 80% missing. The intervention label describes the workload and does not establish customer impact.

## RCAEval and evaluation design

The [RCAEval dataset by Pham et al.](https://huggingface.co/datasets/phamquiluan/RCAEval) supplies real benchmark traces. The [downloader](datasets/fetch_rca.py) pins revision `8b6c06a7a15bcecdbf70b611a13b789c5925dc17` and caches the case index and 25 RE1-OB Online Boutique adservice metric files. Five repetitions each cover CPU, memory, delay, disk and packet loss. Only adservice and frontend CPU and memory are used. The loader averages measurements in 30-second wall-clock windows, dropping partial endpoints and windows spanning injection. Post-injection windows are labeled positive. These labels approximate impact and cannot identify root cause.

| Dataset | Train | Validation | Test |
|---|---|---|---|
| Local | Runs 1–4 | Run 5 | Run 6 |
| RCAEval | Repetitions 1–3 | Repetition 4 | Repetition 5 |

Each dataset has its own feature units, sampling rate and fitted models. Split by whole experiment before fitting. Medians come from the fitting rows alone. Isolation Forest learns from baseline rows, while the random forest classifier uses both classes. Validation labels select a threshold for each model. See [split metrics](evaluation/results.csv) and [per-scenario alerts](evaluation/alerts.csv).

In the recorded run, Isolation Forest missed all six local outage windows and all eleven RCAEval delay windows. Healthy training data had no missing values or HTTP errors locally, so isolation splits could not learn those signals. Keep direct availability checks. The small test sets and repeated workloads limit generalization to unseen services.

The notebook writes local Parquet data, four joblib bundles under `ml/models` and a local MLflow SQLite database. Each bundle includes the preprocessing pipeline, feature order, model kind and threshold. Use positive-class probability for the classifier and the negative of `score_samples` for Isolation Forest. Only load trusted bundles. To explore runs from the repository root, use `mlflow ui --backend-store-uri sqlite:///ml/mlflow.db --host 127.0.0.1`.

## Chronological Isolation Forest

Days 11–12 use a separate training pipeline. Running the notebook alone still reproduces the original six-run experiment. From the repository root, use the environment and dependencies above.

```bash
source .venv/bin/activate
python ml/datasets/fetch_rca.py
python -m ml.training.prepare
python -m ml.training.train
python -m unittest discover -s ml -t .
```

The two CSV files are included. To replace both recordings, run `python ml/lab/collect.py` followed by `python ml/lab/collect.py --extra` before preparing. The second command records four more independent runs in `local_extra.csv`.

### Splits and features

[Preparation](training/prepare.py) orders whole experiments by UTC start time and rejects overlapping cases. Each cell below gives experiments / windows. The allocation is 60/20/20 by experiment. RCAEval traces differ in length, so the window counts are uneven.

| Dataset | Train | Validation | Test |
|---|---:|---:|---:|
| Local | 6 / 288 | 2 / 96 | 2 / 96 |
| RCAEval | 15 / 1,492 | 5 / 110 | 5 / 111 |

- Remove exact duplicates before aggregation. Reject conflicting measurements for the same timestamp within a case, nonfinite observed values, negative metrics and local ratios above one. RCAEval CPU and memory retain their original units.
- Use the current and up to four preceding windows within a case to calculate means and population standard deviations over available values. Divide the signed change between adjacent observations by elapsed seconds. History resets at each experiment.
- Preserve the missing fraction and fill unavailable features, including initial rates, with medians fitted only on healthy training windows. Labels, timestamps, case IDs and scenarios are excluded from model inputs.
- Each directory under `ml/datasets/processed/` contains train, validation and test Parquet files plus a JSON manifest with feature order, medians, experiment IDs and SHA-256 checksums. Training checks each file before reading it.

### Training and evaluation

[Training](training/train.py) fits only healthy training windows. The initial configuration uses 200 trees, up to 256 samples per tree and seed 42. The local training set has only 72 healthy windows. Four candidate configurations each get a cutoff maximizing validation balanced accuracy. The best validation configuration wins, with ties favoring the first. The test set is opened after selection.

Fixed rules alert when any configured limit is reached. Both datasets use a 50% missing threshold. Local limits are 85% CPU or memory, 100 ms latency and 5% errors. RCAEval limits are 85 CPU units or 512 MiB memory for either service. These are illustrative defaults. Static AUC uses binary alerts.

| Held-out data | Model balanced accuracy | Static balanced accuracy | Model recall |
|---|---:|---:|---:|
| [Local](evaluation/local-isolation.csv) | 74.31% | 66.67% | 81.94% |
| [RCAEval](evaluation/rcaeval-isolation.csv) | 78.57% | 50.00% | 57.14% |

The local model flagged 8 of 24 healthy windows and detected only 4 of 12 outages. Keep an independent availability rule. RCAEval validation contains packet loss and test contains disk faults. The selected cutoff detected 32 of 56 disk fault windows. These results measure transfer across different faults and cannot be compared directly with the notebook's repetition split.

### Inspect the saved model

The MLflow experiment `chronological-isolation` holds one run per dataset with metrics, tuning results and artifacts. For local inspection, each directory under `ml/models/isolation/` contains `anomaly_model.pkl`, `preprocessing.json` and `scores.parquet`. Rebuilding replaces these local outputs. MLflow retains prior runs. The following example uses already processed test features from the same run.

```python
import json
from pathlib import Path
import joblib
from ml.training.train import load_split

folder = Path("ml/models/isolation/local")
config = json.loads((folder / "preprocessing.json").read_text())
model = joblib.load(folder / "anomaly_model.pkl")
test = load_split(Path("ml/datasets/processed/local"), config, "test")
scores = -model.score_samples(test[config["columns"]])
print(
    test[["observed_at", "scenario"]].assign(
        score=scores, alert=scores >= config["threshold"]
    )
)
```

The two models require their respective signal definitions and sample intervals. The local model is used by the inference service. The RCAEval model remains offline.

## Predict with the local model

After training, run the following from the project root to replay the additional lab runs without retraining.

```bash
.venv/bin/python -m ml.predict
```

Optionally supply a recording path, for example `.venv/bin/python -m ml.predict ml/datasets/local.csv`. Use the lab CSV format with run_id, observed_at and the five local signals. Labels are ignored. The command sorts by time within each run and checks for half-second sampling with some timing jitter. Use at least two rows per run.

The command uses the local Isolation Forest's feature order, rolling window, training medians and cutoff. The CSV output includes the anomaly score, a model decision and a separate missing-data flag. A true missing-data flag means at least half the signals were unavailable. The command publishes no incidents. The live collector's 30-second snapshots and two-minute rates require a separately calibrated model.

## Day 13 evaluation

Run from the repository root with the trained local model and processed test set. The [report](evaluation/day13.json) uses the frozen validation threshold. The [sustained fault trace](evaluation/persistent.csv) records three separate trials.

```bash
source .venv/bin/activate
python -m ml.lab.persistent
python -m ml.evaluate
```

The first command replaces the trace using three concurrent private workers for about 100 seconds. Skip it to replay the recorded trials with the original model. Rerun both commands after retraining. The second command checks replayed scores, updates the report and logs metrics in MLflow under `local-model-evaluation`.

- Classification uses only held-out runs 9 and 10. Positive means any intervention, including high traffic. False alarm rate is false positives divided by all healthy windows. PR-AUC integrates the precision-recall curve with trapezoids. Average precision is reported separately.
- Inference latency measures 96 single-row calls to the loaded model after one warm-up. The target applies to p95. This excludes feature engineering, model loading and transport.
- Each sustained trial starts with 12 baseline windows followed by at least 92 seconds of one fault. Delay runs from starting the intervention to the first new transition from normal to alert, including sampling and preprocessing. An existing alert cannot count as a new detection. A missed fault has a null delay and fails the target. The separate missing-data rule is excluded.
- In the recorded trials the model flagged 31 of 36 baseline windows. The service outage started during an existing false alarm, which cleared after three fault windows and never returned. Keep independent availability checks. One trial per scenario cannot establish production performance.
