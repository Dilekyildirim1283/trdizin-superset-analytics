"""One-shot batch flatten: read all of raw_records, (re)build the articles collection.

For ongoing/live sync as new documents arrive, see sync_change_stream.py instead.
"""

import os

from pymongo import InsertOne, MongoClient

from flatten_lib import flatten_document

MONGO_URI = os.environ.get(
    "MONGO_URI", "mongodb://admin:admin123@localhost:27017/trdizin?authSource=admin"
)
DB_NAME = "trdizin"
SOURCE_COLLECTION = "raw_records"
TARGET_COLLECTION = "articles"
BATCH_SIZE = 500


def main():
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]
    source = db[SOURCE_COLLECTION]
    target = db[TARGET_COLLECTION]

    target.delete_many({})

    total = source.count_documents({})
    print(f"{total} kaynak doküman bulundu, düzleştirme başlıyor...")

    ops = []
    processed = 0
    inserted = 0

    for doc in source.find({}, no_cursor_timeout=True).batch_size(200):
        for flat in flatten_document(doc):
            ops.append(InsertOne(flat))
            inserted += 1

        processed += 1
        if len(ops) >= BATCH_SIZE:
            target.bulk_write(ops, ordered=False)
            ops = []
            print(f"  {processed}/{total} işlendi, {inserted} makale yazıldı", end="\r")

    if ops:
        target.bulk_write(ops, ordered=False)

    print(f"\nTamamlandı: {processed} doküman işlendi, {inserted} makale 'articles' koleksiyonuna yazıldı.")

    target.create_index("year")
    target.create_index("journal")
    target.create_index("publishers")
    target.create_index("institutions")
    target.create_index("subjects")
    target.create_index("open_access_gold")
    target.create_index("source_id")
    print("İndeksler oluşturuldu.")


if __name__ == "__main__":
    main()
