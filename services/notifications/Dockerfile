FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/
WORKDIR /app/notifications
COPY --from=events . /contracts/events/v1
COPY service_passes /app/service_passes
COPY notifications/pyproject.toml notifications/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY notifications/ .
EXPOSE 8000
CMD ["uv", "run", "--locked", "--no-sync", "python", "manage.py", "runserver", "0.0.0.0:8000"]
