"""Live sync: watch raw_records for changes (insert/update/delete) via MongoDB
Change Streams and immediately reflect them in the flattened articles collection.

Requires MongoDB to run as a replica set (change streams don't work on a
standalone instance) - see docker-compose.yml (`--replSet rs0`).

Run continuously, e.g. as a background service:
    python3 scripts/sync_change_stream.py
"""

import json
import os
import sys
from datetime import datetime, timezone

from pymongo import DeleteMany, InsertOne, MongoClient

from flatten_lib import flatten_document

MONGO_URI = os.environ.get(
    "MONGO_URI", "mongodb://admin:admin123@localhost:27017/trdizin?authSource=admin"
)
DB_NAME = "trdizin"
SOURCE_COLLECTION = "raw_records"
TARGET_COLLECTION = "articles"
RESUME_TOKEN_PATH = os.environ.get(
    "RESUME_TOKEN_PATH", os.path.join(os.path.dirname(__file__), ".sync_resume_token.json")
)


def log(msg):
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def load_resume_token():
    if os.path.exists(RESUME_TOKEN_PATH):
        try:
            with open(RESUME_TOKEN_PATH) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return None
    return None


def save_resume_token(token):
    with open(RESUME_TOKEN_PATH, "w") as f:
        json.dump(token, f)


def apply_upsert(target, doc):
    source_id = str(doc.get("_id"))
    flats = flatten_document(doc)
    ops = [DeleteMany({"source_id": source_id})]
    ops += [InsertOne(flat) for flat in flats]
    target.bulk_write(ops, ordered=True)
    return len(flats)


def apply_delete(target, source_id):
    result = target.delete_many({"source_id": source_id})
    return result.deleted_count


def main():
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]
    source = db[SOURCE_COLLECTION]
    target = db[TARGET_COLLECTION]

    resume_token = load_resume_token()
    watch_kwargs = {"full_document": "updateLookup"}
    if resume_token:
        watch_kwargs["resume_after"] = resume_token
        log(f"Kaldığı yerden devam ediliyor (resume token bulundu).")
    else:
        log("Baştan başlanıyor (resume token yok).")

    log(f"'{SOURCE_COLLECTION}' koleksiyonu canlı olarak izleniyor... (Ctrl+C ile durdurun)")

    try:
        with source.watch(**watch_kwargs) as stream:
            for change in stream:
                op = change["operationType"]

                if op == "insert":
                    n = apply_upsert(target, change["fullDocument"])
                    log(f"INSERT: yeni doküman -> {n} makale eklendi")

                elif op in ("update", "replace"):
                    full_doc = change.get("fullDocument")
                    if full_doc is not None:
                        n = apply_upsert(target, full_doc)
                        log(f"UPDATE: doküman güncellendi -> {n} makale yeniden yazıldı")
                    else:
                        source_id = str(change["documentKey"]["_id"])
                        deleted = apply_delete(target, source_id)
                        log(f"UPDATE: kaynak doküman artık bulunamıyor, {deleted} makale silindi")

                elif op == "delete":
                    source_id = str(change["documentKey"]["_id"])
                    deleted = apply_delete(target, source_id)
                    log(f"DELETE: doküman silindi -> {deleted} makale silindi")

                else:
                    log(f"Atlanan olay tipi: {op}")
                    continue

                save_resume_token(change["_id"])

    except KeyboardInterrupt:
        log("Durduruldu.")
        sys.exit(0)


if __name__ == "__main__":
    main()
