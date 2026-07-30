# TR Dizin BI Analytics

TR Dizin / Web of Science (WOS) formatındaki yayın verisinin MongoDB'ye aktarılıp, Trino üzerinden Apache Superset ile görselleştirilmesi.

## Mimari

```
ulakbim.json (ham WOS verisi)
      │  mongoimport (tek seferlik ilk yükleme)
      ▼
MongoDB: trdizin.raw_records   (ham, iç içe geçmiş WOS kayıtları)
      │
      ├─ scripts/flatten_to_articles.py   (tek seferlik/toplu: hepsini baştan yeniden oluşturur)
      │
      └─ scripts/sync_change_stream.py    (sürekli çalışan servis: yeni/değişen/silinen
      │                                     kayıtları CANLI olarak articles'a yansıtır)
      ▼
MongoDB: trdizin.articles      (düzleştirilmiş, sorgulanabilir alanlar)
      │
      ▼
Trino (mongodb connector)      (MongoDB'yi SQL ile sorgulanabilir hale getirir)
      │
      ▼
Apache Superset                (dashboard / grafikler)
```

Superset MongoDB'ye doğrudan bağlanamadığı için (SQL tabanlı değil), aradaki köprü **Trino**'dur.

`raw_records` → `articles` dönüşümü iki şekilde çalışabilir: `flatten_to_articles.py`
tüm koleksiyonu baştan okuyup `articles`'ı sıfırdan yeniden oluşturur (toplu/tek
seferlik). `sync_change_stream.py` ise MongoDB **Change Streams** kullanarak
`raw_records`'daki her ekleme/güncelleme/silme olayını anında (canlı) `articles`'a
yansıtır — `docker compose up -d` ile birlikte `trdizin-sync-worker` servisi olarak
sürekli arka planda çalışır.

## Gereksinimler

- Docker Desktop
- Python 3.9+
- Homebrew (macOS)

## Kurulum

### 0. Ortam değişkenleri

```bash
cp .env.example .env
```

`.env` dosyasını açıp şifreleri kendinize göre değiştirin (özellikle
`SUPERSET_SECRET_KEY`'i rastgele bir değerle değiştirin). `.env` dosyası
`.gitignore`'dadır, repoya gitmez.

### 1. MongoDB Database Tools kurulumu

```bash
brew tap mongodb/brew
brew install mongodb-database-tools
brew install mongodb/brew/mongosh
```

### 1b. MongoDB replica set keyfile'ı (yalnızca ilk kurulumda)

MongoDB **Change Streams** (canlı senkronizasyon) özelliği, MongoDB'nin bir
**replica set** olarak çalışmasını gerektirir (standalone modda çalışmaz).
Auth açıkken replica set üyeleri arası kimlik doğrulaması için bir keyfile
gerekiyor; bunu host dosya sisteminde değil, doğrudan bir Docker volume
içinde (sahiplik/izin sorunlarından kaçınmak için) oluşturuyoruz:

```bash
docker volume create trdizin_mongo_keyfile
docker run --rm -v trdizin_mongo_keyfile:/keyfile-dir mongo:7 sh -c "
  openssl rand -base64 756 > /keyfile-dir/keyfile &&
  chown 999:999 /keyfile-dir/keyfile &&
  chmod 400 /keyfile-dir/keyfile
"
```

### 2. Servisleri ayağa kaldırma

```bash
docker compose up -d
```

Bu, şu container'ları başlatır:
- `trdizin-mongo` — MongoDB (port 27017, kullanıcı/şifre `.env` dosyasından okunur)
- `trdizin-trino` — Trino (port 8080)
- `trdizin-sync-worker` — `raw_records` → `articles` canlı senkronizasyon servisi
- `trdizin-superset-db` — Superset'in kendi metadata veritabanı (Postgres)
- `trdizin-superset` — Superset (port 8088, `superset/Dockerfile` ile Trino sürücüsü dahil edilerek build edilir)

Durumu kontrol edin:
```bash
docker ps
```

### 2b. Replica set'i devreye alma (yalnızca ilk kurulumda)

```bash
docker exec trdizin-mongo mongosh --quiet -u admin -p admin123 --authenticationDatabase admin \
  --eval "rs.initiate({_id: 'rs0', members: [{_id: 0, host: 'mongodb:27017'}]})"
```

(`admin123` yerine `.env`'de belirlediğiniz `MONGO_ROOT_PASSWORD` değerini kullanın.
Host olarak `localhost:27017` **değil**, Docker network'ündeki servis adı olan
`mongodb:27017` kullanılmalı — aksi halde diğer container'lar [Trino, sync-worker]
replica set'e bağlanamaz.)

### 3. Superset ilk kurulumu (yalnızca ilk seferde)

```bash
docker exec -it trdizin-superset superset db upgrade
docker exec -it trdizin-superset superset fab create-admin \
  --username admin --firstname Admin --lastname User \
  --email admin@example.com --password admin
docker exec -it trdizin-superset superset init
```

### 4. Veriyi indirme ve yerleştirme

WOS formatındaki `.json` dosyasını indirip şuraya koyun:
```
data/raw/ulakbim.json
```

### 5. Ham veriyi MongoDB'ye import etme

```bash
mongoimport --uri="mongodb://admin:admin123@localhost:27017/trdizin?authSource=admin" \
  --collection=raw_records --file="data/raw/ulakbim.json" --jsonArray
```

### 6. Veriyi düzleştirme

```bash
python3 -m venv venv
source venv/bin/activate
pip install pymongo
python3 scripts/flatten_to_articles.py
```

Bu script `raw_records` koleksiyonundaki ham, iç içe geçmiş WOS kayıtlarını okuyup
`year`, `journal`, `publishers`, `institutions`, `subjects`, `countries`, `doctypes`,
`open_access_gold` gibi düz alanlar içeren `articles` koleksiyonuna yazar.

### 6b. Hazır dashboard'ları içe aktarma (kısayol)

Yukarıdaki adımlarla oluşturulan tüm dashboard, chart ve dataset tanımları
`superset/dashboards_export.zip` dosyasında saklanır (şifreler maskelenmiş
olarak export edilir, `docker exec` ile MySQL bağlantı şifresini export
sonrası siz elle güncellemeniz gerekir). Sıfırdan Adım 7-8'i tekrar yapmak
yerine, Superset arayüzünde:

**Settings → Import Dashboards** (veya **Dashboards → Import**) → `superset/
dashboards_export.zip` dosyasını seçin → içe aktarın.

MySQL bağlantısı import sonrası şifre istenirse, `trdizin-grobid-project`'in
`.env` dosyasındaki `MYSQL_USER` / `MYSQL_PASSWORD` değerlerini girin.

### 7. Superset'te veritabanı bağlantısı (sıfırdan kurulum için)

1. `http://localhost:8088` adresine gidin, `admin` / `admin` ile giriş yapın.
2. **Data → Databases → + Database → Trino**
3. SQLAlchemy URI: `trino://admin@trino:8080/mongodb`
4. **Test Connection** → **Connect**

### 8. Dataset ve grafik oluşturma

`articles` tablosundaki düz alanlar (`year`, `journal`, `open_access_gold`) doğrudan
dataset olarak eklenebilir. Array alanlar (`publishers`, `institutions`, `subjects`,
`countries`, `doctypes`) için SQL Lab'da `UNNEST` kullanarak sanal (virtual) dataset
oluşturulması gerekir, örnek:

```sql
SELECT publisher, COUNT(*) AS article_count
FROM articles
CROSS JOIN UNNEST(publishers) AS t(publisher)
GROUP BY publisher
ORDER BY article_count DESC
```

### 9. İkinci bir kaynak: MySQL (trdizin-grobid-project)

Superset'in tek bir aracın hem MongoDB (Trino üzerinden) hem de doğrudan bir
ilişkisel veritabanına (MySQL/MariaDB/PostgreSQL) aynı anda bağlanabildiğini
göstermek için, `trdizin-grobid-project`'in MySQL veritabanına da bağlanılabilir.

1. `trdizin-grobid-project` klasöründe `docker compose up -d` ile MySQL'in
   çalıştığından emin olun (port 3306, `.env` dosyasındaki `MYSQL_USER` /
   `MYSQL_PASSWORD` bilgileri).
2. Superset **Settings → Database Connections → + Database → Other**, SQLAlchemy URI:
   ```
   mysql+pymysql://<MYSQL_USER>:<MYSQL_PASSWORD>@host.docker.internal:3306/trdizin_live
   ```
   (`host.docker.internal`, Docker Desktop'ta container'ın host makinedeki başka bir
   Docker Compose projesine ait servise ulaşmasını sağlar — iki proje ayrı Docker
   network'lerinde olduğu için gerekli.)
3. **Bilinen sorun:** Superset'in MySQL engine spec'i, `pymysql` sürücüsü kullanılsa
   bile tip tespiti (`get_datatype`) için ayrıca `MySQLdb` (`mysqlclient`) paketini
   de import etmeye çalışır. `superset/Dockerfile` bu yüzden hem `pymysql` hem
   `mysqlclient` kurar (ikincisi için `default-libmysqlclient-dev` ve
   `build-essential` apt paketleri gerekir).
4. `processing_runs`, `comparison_matches` gibi tabloları dataset olarak ekleyip
   GROBID işlem durumu, eşleşme performansı, eşleşme skor dağılımı gibi grafikler
   oluşturulabilir — bkz. **"GROBID Performans Dashboard"**.

### 10. Canlı senkronizasyonu test etme

`trdizin-sync-worker` servisi sürekli `raw_records`'ı dinler. Test etmek için:

```bash
docker exec trdizin-mongo mongosh --quiet -u admin -p admin123 --authenticationDatabase admin trdizin --eval '
db.raw_records.insertOne({
  Data: { Records: { records: { REC: [{
    UID: "WOS:DENEME0001",
    static_data: {
      summary: {
        pub_info: { pubyear: 2026, journal_oas_gold: "Y" },
        titles: { title: [{type:"source", content:"Deneme Dergi"}, {type:"item", content:"Deneme Makale"}] },
        publishers: { publisher: { names: { name: { full_name: "Deneme Yayinevi" } } } }
      },
      fullrecord_metadata: {
        addresses: { address_name: { address_spec: { country: "Turkiye", organizations: { organization: [{pref:"Y", content:"Deneme Universitesi"}] } } } },
        category_info: { subjects: { subject: [{content:"Test"}] } }
      }
    }
  }]}}}
})'
```

Ardından `docker logs trdizin-sync-worker --tail 5` ile bir `INSERT` log satırı
görmelisiniz, ve Superset'te ilgili dashboard'u yenilediğinizde yeni kayıt
istatistiklere yansımış olmalı. Test kaydını silmek için:

```bash
docker exec trdizin-mongo mongosh --quiet -u admin -p admin123 --authenticationDatabase admin trdizin \
  --eval 'db.raw_records.deleteOne({"Data.Records.records.REC.UID": "WOS:DENEME0001"})'
```

## Mevcut Dashboard'lar

**"TR Dizin BI Dashboard"** aşağıdaki grafikleri içerir:

- Toplam makale / dergi / kurum / ülke sayısı (KPI kutuları)
- Yıllara göre makale sayısı
- Dergi bazında dağılım
- Yayıncı bazında dağılım
- Kurum bazında dağılım
- Konu bazında dağılım
- Ülke bazında dağılım (World Map)
- Open Access dağılımı
- Yıllara göre Open Access trendi

**"GROBID Performans Dashboard"** (MySQL kaynağı, `trdizin-grobid-project`) aşağıdaki
grafikleri içerir:

- GROBID İşlem Durumu Dağılımı
- Eşleşme Performansı (Ortalama)
- Eşleşme Skor Dağılımı

## Bilinen Kısıtlar

- WOS verisindeki ülke isimleri standart olmayan yazımlar içeriyor (örn. "Turkiye" /
  "Turkey", "Peoples R China", "USA"). `country_distribution` dataset'i bunları
  normalize eden bir `CASE WHEN` içerir; yeni ülke varyasyonları çıkarsa bu listeye
  eklenmesi gerekebilir.
- World Map görselleştirmesi (Superset'in legacy chart tipi) renk şeması
  özelleştirmesine izin vermiyor.
- Replica set'i **`localhost:27017`** host'uyla initiate ederseniz, sadece
  `trdizin-mongo` container'ının kendi içinden bağlanan client'lar (örn. `docker
  exec` ile mongosh) çalışır; Trino ve `sync-worker` gibi **başka container'lardan**
  gelen bağlantılar `localhost:27017`'ye ulaşamadığı için `ServerSelectionTimeoutError`
  hatası alır. Bu yüzden replica set host'u mutlaka Docker network servis adı olan
  **`mongodb:27017`** olmalı (bkz. Adım 2b).

## Proje Yapısı

```
trdizin-superset-analytics/
├── docker-compose.yml
├── data/raw/               # ham .json dosyası (git'e eklenmez)
├── scripts/
│   └── flatten_to_articles.py
├── superset/
│   └── Dockerfile          # Trino sürücüsü dahil Superset imajı
└── trino/etc/               # Trino konfigürasyonu ve MongoDB connector ayarı
```
