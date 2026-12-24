# The gateway in a container:
#   docker build -t offline-anonymizer .
#   docker run --rm -p 127.0.0.1:8090:8090 offline-anonymizer
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --extra gateway --extra names --no-editable --no-cache

RUN useradd --uid 10001 --no-create-home app
USER 10001
ENV PYTHONDONTWRITEBYTECODE=1 TLDEXTRACT_CACHE=/tmp/tldextract
EXPOSE 8090
# 0.0.0.0 is inside the container: publish it on 127.0.0.1, as above
CMD ["/app/.venv/bin/offline-anonymizer", "gateway", "--host", "0.0.0.0"]
