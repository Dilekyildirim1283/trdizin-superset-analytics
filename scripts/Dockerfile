FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY flatten_lib.py sync_change_stream.py ./

CMD ["python3", "sync_change_stream.py"]
