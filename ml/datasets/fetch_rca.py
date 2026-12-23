"""Download the pinned RCAEval case index and 25 RE1-OB adservice metric traces."""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REVISION = "8b6c06a7a15bcecdbf70b611a13b789c5925dc17"
BASE = f"https://huggingface.co/datasets/phamquiluan/RCAEval/resolve/{REVISION}"
ROOT = Path(__file__).resolve().parent / "rcaeval" / REVISION
CASES = [
    f"re1ob_adservice_{fault}_{run}"
    for fault in ("cpu", "mem", "delay", "disk", "loss")
    for run in range(1, 6)
]


def fetch(name: str) -> None:
    path = ROOT / name
    if path.exists():
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".part")
    subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--retry",
            "4",
            "--retry-all-errors",
            "--max-time",
            "90",
            "-o",
            str(tmp),
            f"{BASE}/{name}",
        ],
        check=True,
    )
    with tmp.open("rb") as stream:
        if stream.read(4) != b"PAR1":
            raise ValueError(f"Invalid parquet file for {name}")
    tmp.replace(path)
    print(name, path.stat().st_size, flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                fetch, ["cases.parquet"] + [f"{case}/metrics.parquet" for case in CASES]
            )
        )
