# ERD dan kamus data

ERD ini mengikuti skema `app.py`. Sistem menyimpan data contoh/simulasi; tabel
transaksi tidak boleh diisi dengan data pelanggan atau transaksi nyata.

```mermaid
erDiagram
    USERS ||--o{ AUDIT_LOG : performs
    CUSTOMERS ||--o{ RENTAL_TRANSACTIONS : rents
    RENTAL_TRANSACTIONS ||--o{ RENTAL_PAYMENTS : records
    RENTAL_TRANSACTIONS ||--o{ RENTAL_DETAILS : contains
    RENTAL_TRANSACTIONS ||--o{ RENTAL_UNIT_DETAILS : allocates
    CATEGORIES ||--o{ EQUIPMENT : groups
    EQUIPMENT ||--o{ RENTAL_DETAILS : rented
    EQUIPMENT_UNITS ||--o{ RENTAL_UNIT_DETAILS : assigned
    RENTAL_UNIT_DETAILS ||--o| RENTAL_UNIT_RETURNS : returned
    STOCK_RECEIPTS ||--o{ STOCK_RECEIPT_DETAILS : contains
    EQUIPMENT ||--o{ STOCK_RECEIPT_DETAILS : received

    USERS {
        int id PK
        string username
        string password_hash
        string role
        bool is_active
        datetime created_at
    }
    CATEGORIES {
        int id PK
        string code
        string name
        string description
    }
    EQUIPMENT {
        int id PK
        string code
        string equipment_name
        int category_id FK
        int stock
        int daily_rate
    }
    EQUIPMENT_UNITS {
        int id PK
        int equipment_id FK
        int unit_number
        string unit_code
        bool is_active
    }
    CUSTOMERS {
        int id PK
        string name
        string address
        string phone
    }
    RENTAL_TRANSACTIONS {
        int id PK
        string code
        int customer_id FK
        date rent_date
        date due_date
        int total
        string status
        string customer_name
        string customer_address
        string customer_phone
        datetime returned_at
        int fine
        datetime created_at
        string created_by
        string cancelled_by
        datetime cancelled_at
        string cancellation_note
    }
    RENTAL_DETAILS {
        int id PK
        int transaction_id FK
        int equipment_id FK
        int quantity
        int daily_rate
        int subtotal
    }
    RENTAL_UNIT_DETAILS {
        int transaction_id PK
        int equipment_unit_id PK
    }
    RENTAL_UNIT_RETURNS {
        int transaction_id PK
        int equipment_unit_id PK
        datetime returned_at
        int fine
    }
    RENTAL_PAYMENTS {
        int id PK
        int transaction_id FK
        string kind
        int amount
        datetime paid_at
        string method
        string note
    }
    STOCK_RECEIPTS {
        int id PK
        string code
        datetime received_at
        string note
        datetime created_at
    }
    STOCK_RECEIPT_DETAILS {
        int id PK
        int receipt_id FK
        int equipment_id FK
        int quantity
    }
    AUDIT_LOG {
        int id PK
        int actor_user_id FK
        string action
        string entity_type
        string entity_id
        string details
        datetime created_at
    }
    APP_SETTINGS {
        string key PK
        string value
    }
```

![Diagram ERD lengkap](erd_inhara_camp.png)

`audit_log.entity_type` dan `entity_id` menunjuk entitas secara polimorfik dan
bukan foreign key langsung ke `rental_transactions`. `created_by` dan
`cancelled_by` pada transaksi adalah snapshot username, bukan foreign key.
`rental_unit_details` dan `rental_unit_returns` menggunakan primary key komposit
yang ditunjukkan oleh dua atribut bertanda `PK`.

## Kamus data inti

| Tabel | Kolom penting | Keterangan |
|---|---|---|
| `users` | `username`, `password_hash`, `role`, `is_active` | Akun individu; role saat ini `Petugas`, `Kepala`, atau `Owner`; sandi disimpan sebagai hash PBKDF2. |
| `categories` | `code`, `name`, `description` | Kategori alat camping. |
| `equipment` | `code`, `equipment_name`, `category_id`, `stock`, `daily_rate` | Master alat dan tarif sewa per hari. |
| `equipment_units` | `equipment_id`, `unit_number`, `unit_code`, `is_active` | Unit fisik inventaris dengan kode unik. |
| `customers` | `name`, `address`, `phone` | Identitas contoh yang digunakan transaksi simulasi. |
| `rental_transactions` | `code`, `customer_id`, `customer_name`, `customer_address`, `customer_phone`, `rent_date`, `due_date`, `total`, `status`, `returned_at`, `fine`, `created_at` | Header penyewaan dan snapshot identitas penyewa; transaksi batal tetap disimpan. |
| `rental_transactions` | `created_by`, `cancelled_by`, `cancelled_at`, `cancellation_note` | Jejak pembuat dan pembatal, waktu, serta alasan; username disalin agar jejak tetap terbaca saat akun dinonaktifkan. |
| `rental_details` | `transaction_id`, `equipment_id`, `quantity`, `daily_rate`, `subtotal` | Rincian alat dan snapshot tarif transaksi. |
| `rental_unit_details` | `transaction_id`, `equipment_unit_id` | Unit inventaris yang dialokasikan ke penyewaan. |
| `rental_unit_returns` | `transaction_id`, `equipment_unit_id`, `returned_at`, `fine` | Pengembalian unit dan denda. |
| `rental_payments` | `transaction_id`, `kind`, `amount`, `paid_at`, `method`, `note` | Pembayaran, uang jaminan, dan pengembalian uang jaminan. |
| `stock_receipts` | `code`, `received_at`, `note`, `created_at` | Header pencatatan barang masuk. |
| `stock_receipt_details` | `receipt_id`, `equipment_id`, `quantity` | Jumlah barang masuk per alat pada satu nota penerimaan. |
| `audit_log` | `actor_user_id`, `action`, `entity_type`, `entity_id`, `details`, `created_at` | Jejak aktivitas akun dan perubahan bisnis. |
| `app_settings` | `key`, `value` | Versi seed katalog dan penanda seed data simulasi. |

`created_by` dan `cancelled_by` adalah snapshot username, sedangkan `audit_log`
tetap menyimpan relasi ke akun yang melakukan aksi melalui `actor_user_id`.
`entity_type` dan `entity_id` pada audit log adalah referensi polimorfik, bukan
relasi foreign key. Dengan demikian, transaksi tidak dihapus fisik saat
dibatalkan.
