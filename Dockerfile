FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_FILE=/state/twiggy.db
WORKDIR /srv
COPY requirements.txt requirements.lock ./
RUN python -m pip install --no-cache-dir -c requirements.lock -r requirements.txt && useradd --create-home --uid 10001 twiggy && mkdir /state && chown twiggy /state
COPY *.py ./
COPY api/ api/
COPY policies/ policies/
COPY web/ web/
COPY data/ data/
USER twiggy
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=6s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health/ready',timeout=4)"
CMD ["sh","-c","python store.py && exec python -m uvicorn api.index:app --host 0.0.0.0 --port 8000"]
