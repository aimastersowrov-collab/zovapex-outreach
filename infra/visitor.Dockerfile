# The website visitor: Chromium and nothing of ours but its own code. See zovapex/visitor.
FROM python:3.13-slim-bookworm AS build
RUN pip install --no-cache-dir uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --extra visitor --no-install-project
COPY apps/api/ ./
RUN uv sync --frozen --no-dev --extra visitor --no-editable

FROM python:3.13-slim-bookworm
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/browsers
COPY --from=build /app/.venv /app/.venv
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk fonts-noto-color-emoji \
    && playwright install --with-deps --only-shell chromium && rm -rf /var/lib/apt/lists/*
RUN useradd --system --create-home --uid 10002 visitor
WORKDIR /home/visitor
USER visitor
EXPOSE 8200
# Run with --security-opt seccomp=infra/chromium-seccomp.json --cap-add SYS_CHROOT, or Chromium's
# sandbox cannot start.
CMD ["uvicorn", "zovapex.visitor.app:app", "--host", "0.0.0.0", "--port", "8200", "--no-access-log"]
