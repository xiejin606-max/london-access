FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy
RUN pip install --no-cache-dir uv==0.13.1
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
COPY deploy/start.py ./deploy/start.py
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8080
CMD ["python", "deploy/start.py"]
