FROM python:3.12-slim
WORKDIR /app
COPY services/anomaly-detection/requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.txt
COPY ml ./ml
COPY services/anomaly-detection/inference.py .
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["python", "-m", "uvicorn", "inference:app", "--host", "0.0.0.0", "--port", "8000"]
