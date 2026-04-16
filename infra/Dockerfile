FROM python:3.11-slim

WORKDIR /srv/app

COPY pyproject.toml README.md /srv/app/
COPY app /srv/app/app
COPY workers /srv/app/workers

RUN pip install --no-cache-dir .

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "app.mcp.server"]

