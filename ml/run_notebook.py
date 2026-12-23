"""Execute the notebook from the active virtual environment and save on success."""

import os
from pathlib import Path

import nbformat
from nbclient import NotebookClient

root = Path(__file__).resolve().parent
os.environ.update(
    MPLCONFIGDIR=str(root / ".cache/matplotlib"),
    MPLBACKEND="Agg",
    MLFLOW_DISABLE_TELEMETRY="true",
    MLFLOW_DISABLE_AGENT_HINT="1",
    OPENBLAS_NUM_THREADS="1",
    OMP_NUM_THREADS="1",
    MKL_NUM_THREADS="1",
)
path = root / "experiments.ipynb"
book = nbformat.read(path, as_version=4)
NotebookClient(book, kernel_name="python3", timeout=180).execute(cwd=str(root))
nbformat.write(book, path)
