FROM python:3.12-slim AS deps
WORKDIR /build
COPY services/anomaly-detection/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip python -m venv --without-pip /opt/venv && \
    python -m pip --python /opt/venv install --no-compile --only-binary=:all: -r requirements.txt

FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PATH="/opt/venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY --from=deps /opt/venv /opt/venv
COPY ml ./ml
COPY services/anomaly-detection/inference.py .
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready',timeout=3)"]
CMD ["python", "-m", "uvicorn", "inference:app", "--host", "0.0.0.0", "--port", "8000"]
