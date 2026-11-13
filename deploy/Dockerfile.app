FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /srv/app
COPY deploy/requirements-app.lock /tmp/requirements-app.lock
RUN python -m pip install --no-cache-dir -r /tmp/requirements-app.lock \
    && useradd --uid 10001 --no-create-home app \
    && mkdir -p /runtime/model-runtime \
    && chown -R 10001:10001 /runtime
COPY app/ /srv/app/app/
USER 10001:10001
