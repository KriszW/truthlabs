FROM python:3.13-slim AS build
RUN pip install --no-cache-dir "uv>=0.11,<1"
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
# Dependencies change less often than the code, so they get their own layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY truthlabs ./truthlabs
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13-slim
COPY --from=build /app/.venv /app/.venv
# Everything worth keeping is in /data: the database and the downloaded speech model.
RUN useradd --system --uid 10001 truthlabs && install -d -o truthlabs /data
USER truthlabs
WORKDIR /data
VOLUME /data
# int8 is about twice as fast on a CPU as the default, and needs less memory.
ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/data/models \
    TRUTHLABS_DATABASE_URL=sqlite+aiosqlite:////data/truthlabs.db \
    TRUTHLABS_WHISPER_COMPUTE_TYPE=int8

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["uvicorn", "truthlabs.main:app", "--host", "0.0.0.0", "--port", "8000"]
