# Hosted demo of the dashboard (Hugging Face Spaces, Docker SDK). No API key is needed:
# see configs/demo.yaml. Local use: docker build -t marl-agents . && docker run -p 7860:7860 marl-agents

# ---- 1. build the React dashboard ----
FROM node:22-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python API serving the built dashboard ----
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    MARL_PUBLIC_DEMO=true MARL_LLM__PROVIDER=mock ANONYMIZED_TELEMETRY=False
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install -e ".[api,llm,reports,analysis]" "chromadb>=0.5"
COPY configs/ configs/
COPY experiments/ experiments/
COPY --from=frontend /build/dist frontend/dist
RUN mkdir -p data && chown -R user:user /app
USER user
EXPOSE 7860
CMD ["python", "-m", "marl_agents.cli", "serve", "--config", "configs/demo.yaml", "--host", "0.0.0.0", "--port", "7860"]
