FROM apache/superset:latest

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    default-libmysqlclient-dev build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*
RUN uv pip install --python /app/.venv/bin/python3 --no-cache "trino[sqlalchemy]" "pymysql" "mysqlclient"
USER superset
