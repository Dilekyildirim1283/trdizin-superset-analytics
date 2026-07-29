"""Flatten raw WOS records (raw_records) into a query-friendly `articles` collection."""

from pymongo import MongoClient, InsertOne

MONGO_URI = "mongodb://admin:admin123@localhost:27017/trdizin?authSource=admin"
DB_NAME = "trdizin"
SOURCE_COLLECTION = "raw_records"
TARGET_COLLECTION = "articles"
BATCH_SIZE = 500


def to_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def get_path(doc, *keys, default=None):
    current = doc
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def extract_title(titles):
    journal = None
    article_title = None
    for t in to_list(titles):
        if not isinstance(t, dict):
            continue
        if t.get("type") == "source" and not journal:
            journal = t.get("content")
        if t.get("type") == "item" and not article_title:
            article_title = t.get("content")
    return journal, article_title


def extract_publishers(publishers_node):
    names = []
    for pub in to_list(publishers_node):
        name_node = get_path(pub, "names", "name")
        for n in to_list(name_node):
            if isinstance(n, dict):
                full = n.get("unified_name") or n.get("full_name")
                if full:
                    names.append(full)
    return names


def extract_institutions(addresses_node):
    institutions = set()
    countries = set()
    for addr in to_list(addresses_node):
        spec = get_path(addr, "address_spec", default={})
        country = spec.get("country")
        if country:
            countries.add(country)
        orgs = get_path(spec, "organizations", "organization")
        preferred = None
        for org in to_list(orgs):
            if not isinstance(org, dict):
                continue
            content = org.get("content")
            if not content:
                continue
            if org.get("pref") == "Y":
                preferred = content
            institutions.add(content)
        if preferred:
            institutions.add(preferred)
    return sorted(institutions), sorted(countries)


def extract_subjects(category_info):
    subjects = set()
    for subj in to_list(get_path(category_info, "subjects", "subject")):
        if isinstance(subj, dict) and subj.get("content"):
            subjects.add(subj["content"])
    return sorted(subjects)


def extract_identifiers(identifiers_node):
    doi = None
    issn = None
    eissn = None
    for ident in to_list(identifiers_node):
        if not isinstance(ident, dict):
            continue
        t = ident.get("type")
        v = ident.get("value")
        if t == "doi" and not doi:
            doi = v
        elif t == "issn" and not issn:
            issn = v
        elif t == "eissn" and not eissn:
            eissn = v
    return doi, issn, eissn


def flatten_record(rec):
    static = get_path(rec, "static_data", default={})
    summary = get_path(static, "summary", default={})
    pub_info = get_path(summary, "pub_info", default={})
    fullrecord = get_path(static, "fullrecord_metadata", default={})
    dynamic = get_path(rec, "dynamic_data", default={})

    journal, article_title = extract_title(get_path(summary, "titles", "title"))
    publishers = extract_publishers(get_path(summary, "publishers", "publisher"))
    institutions, countries = extract_institutions(
        get_path(fullrecord, "addresses", "address_name")
    )
    subjects = extract_subjects(get_path(fullrecord, "category_info", default={}))
    doi, issn, eissn = extract_identifiers(
        get_path(dynamic, "cluster_related", "identifiers", "identifier")
    )

    doctypes = [d for d in to_list(get_path(summary, "doctypes", "doctype")) if isinstance(d, str)]
    languages = [
        lang.get("content")
        for lang in to_list(get_path(fullrecord, "languages", "language"))
        if isinstance(lang, dict) and lang.get("type") == "primary"
    ]

    oa_gold = pub_info.get("journal_oas_gold") == "Y"

    return {
        "uid": rec.get("UID"),
        "title": article_title,
        "journal": journal,
        "publishers": publishers,
        "institutions": institutions,
        "countries": countries,
        "subjects": subjects,
        "doctypes": doctypes,
        "languages": languages,
        "year": pub_info.get("pubyear"),
        "pubtype": pub_info.get("pubtype"),
        "open_access_gold": oa_gold,
        "doi": doi,
        "issn": issn,
        "eissn": eissn,
        "citation_count": get_path(
            dynamic, "citation_related", "tc_list", "silo_tc", "local_count"
        ),
    }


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
        recs = to_list(get_path(doc, "Data", "Records", "records", "REC"))
        for rec in recs:
            if not isinstance(rec, dict):
                continue
            flat = flatten_record(rec)
            flat["source_id"] = str(doc.get("_id"))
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
    print("İndeksler oluşturuldu.")


if __name__ == "__main__":
    main()
