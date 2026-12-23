"""Measure time to first model alert for three isolated, sustained faults."""

from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pandas as pd
import psutil

from ml.lab.collect import observe, server, stop
from ml.predict import load_detector, transform
from ml.training.data import ML

FAULTS = ("memory", "http_errors", "failure")
TRACE = ML / "evaluation/persistent.csv"


def trial(fault, model, config):
    rows = []
    with server() as (process, client):
        worker = psutil.Process(process.pid)
        origin = monotonic()
        start = None
        while start is None or monotonic() - start < 92:
            if len(rows) == 12:
                start = monotonic()
                if fault == "failure":
                    stop(process)
                    worker = None
            mode = fault if start is not None else "normal"
            sample = observe(client, worker, mode, 12)
            # Use elapsed time for rate features even if the system clock adjusts.
            sample["elapsed"] = monotonic() - origin
            sample.update(case=fault, scenario=mode)
            rows.append(sample)
            history = pd.DataFrame(rows[-config["rolling_windows"] :])
            history["observed_at"] = pd.to_datetime(history.elapsed, unit="s", utc=True)
            x = transform(history, config).tail(1)
            sample["score"] = -model.score_samples(x)[0]
            sample["alert"] = sample["score"] >= config["threshold"]
            sample["delay_s"] = monotonic() - start if start is not None else None
            sample["threshold"] = config["threshold"]
    return pd.DataFrame(rows)


def main():
    model, config = load_detector()
    with ThreadPoolExecutor(max_workers=3) as pool:
        frames = list(pool.map(lambda fault: trial(fault, model, config), FAULTS))
    pd.concat(frames, ignore_index=True).to_csv(TRACE, index=False)


if __name__ == "__main__":
    main()
