# Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim

# git is needed to clone repositories for assessment
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /var/lib/deploywise \
    && chown appuser /var/lib/deploywise

# Same layout as the repository, so the policy file is found in ../data
WORKDIR /srv/backend
COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY data /srv/data
RUN pip install --no-cache-dir .

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
