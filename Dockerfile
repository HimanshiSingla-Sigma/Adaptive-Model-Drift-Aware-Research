# AMDA backend (FastAPI) for container hosts such as Render.
# The frontend is deployed separately (Vercel). Secrets are never baked into the image: the host injects them as
# environment variables (see DEPLOYMENT.md). Run exactly one instance: the model registry lock and background
# adaptation runs live inside the process.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    AMDA_ENV=production

WORKDIR /app

# Dependencies first (cached between deploys); prebuilt wheels only, nothing is compiled
COPY requirements-deploy.txt .
RUN pip install --only-binary=:all: -r requirements-deploy.txt

# Application code and the files it reads at runtime
COPY src ./src
COPY configs ./configs
COPY protocol_v1.yaml ./
COPY data/samples ./data/samples
# ELEC2 research benchmark used by the LangGraph & XAI screen
COPY amda_notebook.ipynb/electricity-normalized.csv ./amda_notebook.ipynb/electricity-normalized.csv
COPY artifacts/models/ELEC2_Champion_Classifier ./artifacts/models/ELEC2_Champion_Classifier

# Unprivileged user; artifacts/ and data/uploads/ are a local cache (durable copies live in Supabase Storage
# when AMDA_STORAGE_BACKEND=supabase)
RUN useradd --create-home --uid 10001 amda \
    && mkdir -p artifacts/preprocessors artifacts/mlflow_local data/uploads \
    && chown -R amda:amda /app
USER amda

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/v1/health', timeout=4)"

# Render (and most hosts) provide $PORT; one worker by design
CMD ["sh", "-c", "exec uvicorn amda.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
