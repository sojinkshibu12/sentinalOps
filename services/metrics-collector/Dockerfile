FROM python:3.12-slim AS deps
WORKDIR /build
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip python -m venv --without-pip /opt/venv && \
    python -m pip --python /opt/venv install --no-compile --only-binary=:all: -r requirements.txt

FROM deps AS worker-deps
COPY requirements-endpoints.txt .
RUN --mount=type=cache,target=/root/.cache/pip python -m pip --python /opt/venv install --no-compile --only-binary=:all: -r requirements-endpoints.txt

FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PATH="/opt/venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1

FROM runtime AS endpoint-worker
COPY --from=worker-deps /opt/venv /opt/venv
COPY endpoints.py services/metrics-collector/endpoints.py
USER 10001:10001
HEALTHCHECK --interval=15s --start-period=45s CMD ["python","-c","import os,time,sys; sys.exit(time.time()-os.stat('/tmp/heartbeat').st_mtime>90)"]
CMD ["python","services/metrics-collector/endpoints.py","--standalone"]

FROM runtime AS metrics-collector
COPY --from=deps /opt/venv /opt/venv
RUN mkdir /data && chown 10001:10001 /data
COPY collector.py .
ENV COLLECTOR_DB=/data/events.db
USER 10001:10001
HEALTHCHECK --interval=15s --start-period=45s CMD ["python","-c","import os,time,sys; sys.exit(time.time()-os.stat(os.environ['COLLECTOR_DB']).st_mtime>75)"]
CMD ["python","collector.py"]
