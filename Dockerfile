FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first, so a code change doesn't reinstall Django.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --group prod

COPY . .

# DEBUG=False here so collectstatic builds the compressed copies WhiteNoise serves.
RUN DEBUG=False python manage.py collectstatic --noinput

# Apply migrations on every start, then serve. 1 worker with threads fits a 1 GB VM.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn officequeue_config.wsgi:application --bind 0.0.0.0:8000 --workers 1 --threads 4 --access-logfile -"]
