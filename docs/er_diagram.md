# VoyageStay Entity-Relationship Diagram

The diagram below matches the SQLite schema in
[schema.sql](../database/schema.sql).

```mermaid
erDiagram
    hotels {
        INTEGER hotel_id PK
        TEXT hotel_code UK
        TEXT name
        TEXT location_area
        TEXT address
        TEXT city
        INTEGER star_rating
        TEXT phone
        TEXT email UK
        TEXT created_at
    }

    rooms {
        INTEGER room_id PK
        INTEGER hotel_id FK
        TEXT room_number
        TEXT room_type
        INTEGER capacity
        REAL base_rate_inr
        TEXT status
    }

    guests {
        INTEGER guest_id PK
        TEXT full_name
        TEXT email UK
        TEXT phone
        TEXT country
        TEXT id_type
        TEXT id_number
        TEXT created_at
    }

    reservations {
        INTEGER reservation_id PK
        TEXT booking_ref UK
        INTEGER room_id FK
        INTEGER guest_id FK
        TEXT check_in_date
        TEXT check_out_date
        INTEGER num_guests
        REAL nightly_rate_inr
        TEXT status
        TEXT created_at
    }

    exchange_rates {
        INTEGER rate_id PK
        TEXT currency_code
        TEXT rate_date
        REAL inr_per_unit
        TEXT source
        TEXT fetched_at
    }

    payments {
        INTEGER payment_id PK
        INTEGER reservation_id FK
        INTEGER exchange_rate_id FK
        TEXT payment_date
        REAL amount_original
        TEXT currency_code
        REAL amount_inr
        TEXT payment_method
        TEXT payment_status
        TEXT transaction_ref UK
    }

    hotels ||--o{ rooms : "has"
    rooms ||--o{ reservations : "booked_for"
    guests ||--o{ reservations : "makes"
    reservations ||--o{ payments : "settled_by"
    exchange_rates ||--o{ payments : "converts"
```
