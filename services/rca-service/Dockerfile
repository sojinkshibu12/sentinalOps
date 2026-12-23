FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY analysis_api.py .
USER 10001:10001
CMD ["python","-B","-m","uvicorn","analysis_api:app","--host","0.0.0.0","--port","8001","--limit-concurrency","40","--timeout-graceful-shutdown","10"]
