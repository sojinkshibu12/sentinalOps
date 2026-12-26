FROM python:3.12-slim AS deps
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
FROM python:3.12-slim
COPY --from=deps /install /usr/local
WORKDIR /app
COPY shop.py index.html ./
USER 10001:10001
CMD ["python","-B","-m","uvicorn","shop:app","--host","0.0.0.0","--port","3105"]
