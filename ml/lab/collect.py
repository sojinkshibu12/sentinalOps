"""Run six independent experiments without exposing any load or fault endpoint to TCP."""

import csv
import random
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psutil

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parent / "datasets" / "local.csv"
WINDOW = 0.5
RUNS = 6
MEMORY_LIMIT = 128 * 1024 * 1024
MODES = ("high_traffic", "cpu", "memory", "slow_db", "http_errors")
SIGNALS = ("cpu", "memory", "requests_per_second", "error_rate", "latency_ms")


def stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def server() -> Iterator[tuple[subprocess.Popen[bytes], httpx.Client]]:
    with tempfile.TemporaryDirectory(prefix="sentinel-lab-") as directory:
        socket = str(Path(directory) / "app.sock")
        process = subprocess.Popen(
            [
                "prlimit",
                "--as=268435456",
                "--cpu=25:26",
                "--",
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--uds",
                socket,
                "--no-access-log",
                "--log-level",
                "warning",
                "--loop",
                "asyncio",
            ],
            cwd=HERE,
        )
        try:
            with httpx.Client(
                transport=httpx.HTTPTransport(uds=socket),
                timeout=1,
                base_url="http://lab",
            ) as client:
                for _ in range(200):
                    if process.poll() is not None:
                        raise RuntimeError("Worker failed during startup")
                    if Path(socket).exists():
                        try:
                            client.get("/metrics").raise_for_status()
                            break
                        except httpx.TransportError:
                            pass
                    time.sleep(0.05)
                else:
                    raise TimeoutError("Worker readiness timed out")
                yield process, client
        finally:
            stop(process)


def observe(
    client: httpx.Client, worker: psutil.Process | None, mode: str, rps: int
) -> dict:
    """Measure resource use of the worker and response rates seen by the driver."""
    if worker:
        worker.cpu_percent()
    durations = []
    errors = attempts = 0
    started = time.monotonic()
    deadline = started + WINDOW
    endpoint = "normal" if mode in ("high_traffic", "failure") else mode
    while time.monotonic() < deadline:
        before = time.monotonic()
        attempts += 1
        try:
            result = client.get("/work/" + endpoint)
        except httpx.TransportError:
            if worker:
                raise
        else:
            if worker is None:
                raise RuntimeError("The offline worker answered")
            durations.append((time.monotonic() - before) * 1000)
            errors += int(result.status_code >= 500)
        time.sleep(max(0, min(deadline, started + attempts / rps) - time.monotonic()))
    elapsed = time.monotonic() - started
    count = len(durations)
    metrics = {
        "cpu": min(worker.cpu_percent() / 100, 1) if worker else None,
        "memory": worker.memory_info().rss / MEMORY_LIMIT if worker else None,
        "requests_per_second": count / elapsed,
        "error_rate": errors / count if count else None,
        "latency_ms": sum(durations) / count if count else None,
    }
    return dict(
        observed_at=datetime.now(UTC).isoformat(),
        attempts=attempts,
        responses=count,
        **metrics,
        missing_metric_percentage=100
        * sum(v is None for v in metrics.values())
        / len(SIGNALS),
    )


def run(first: int = 1, last: int = RUNS, output: Path = OUTPUT) -> None:
    rows = []
    for run_id in range(first, last + 1):
        rng = random.Random(42 + run_id)
        phases = list(MODES)
        rng.shuffle(phases)
        with server() as (process, client):
            worker = psutil.Process(process.pid)
            for mode in ["normal", *phases, "failure"]:
                if mode == "failure":
                    stop(process)
                else:
                    # Clear the previous phase and warm the new path before sampling.
                    client.get("/work/normal").raise_for_status()
                    client.get(
                        "/work/" + ("normal" if mode == "high_traffic" else mode)
                    )
                for _ in range(12 if mode == "normal" else 6):
                    rate = (
                        rng.randint(65, 90)
                        if mode == "high_traffic"
                        else rng.randint(9, 15)
                    )
                    stats = observe(
                        client, None if mode == "failure" else worker, mode, rate
                    )
                    rows.append(dict(run_id=run_id, scenario=mode, **stats))
                print(f"Run {run_id}: {mode} complete", flush=True)
    tmp = output.with_suffix(".tmp")
    with tmp.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(output)
    print(f"Captured {len(rows)} windows in {output}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--extra",
        action="store_true",
        help="Collect runs 7–10 for the chronological pipeline",
    )
    if parser.parse_args().extra:
        run(7, 10, OUTPUT.with_name("local_extra.csv"))
    else:
        run()
