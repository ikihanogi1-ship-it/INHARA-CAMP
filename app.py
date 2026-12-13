from __future__ import annotations

import csv
import hashlib
import hmac
import io
import logging
import os
import re
import sqlite3
from base64 import b64decode, b64encode
from contextlib import contextmanager
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

import pandas as pd
import psycopg
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError
from psycopg.pq import TransactionStatus
from streamlit.runtime.scriptrunner import get_script_run_ctx
from PIL import Image, ImageDraw, ImageFont
from pandas.io.formats.style import Styler


DB_PATH = Path(__file__).with_name("inhara_camp.db")
BACKUP_DIR = Path(__file__).with_name("backups")
BACKUP_RETENTION = 30
DEFAULT_CATALOG_VERSION = "1"
LOGO_PATH = Path(__file__).with_name("Logo Inhara.png")
LOGGER = logging.getLogger(__name__)
FINE_RATE_PERCENT = 20
PAYMENT_METHODS = ("Tunai", "QRIS")
USER_ROLES = ("Petugas", "Kepala", "Owner")
MONTH_NAMES_ID = (
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)
PASSWORD_HASH_ITERATIONS = 600_000
TRANSACTION_STATUS_STYLES = {
    "Dibatalkan": (
        "background-color: #edf0ee; color: #52615a; "
        "font-weight: 650; text-align: center;"
    ),
    "Akan datang": (
        "background-color: #e8f1fb; color: #285b91; "
        "font-weight: 650; text-align: center;"
    ),
    "Sedang disewa": (
        "background-color: #e4f3ed; color: #1b765e; "
        "font-weight: 650; text-align: center;"
    ),
    "Terlambat": (
        "background-color: #fde8e7; color: #a3312c; "
        "font-weight: 700; text-align: center;"
    ),
    "Dikembalikan": (
        "background-color: #edf0ee; color: #52615a; "
        "font-weight: 600; text-align: center;"
    ),
    "Lunas": (
        "background-color: #e4f3ed; color: #1b765e; "
        "font-weight: 650; text-align: center;"
    ),
    "Belum lunas": (
        "background-color: #fff3d8; color: #805b16; "
        "font-weight: 650; text-align: center;"
    ),
    "DP": (
        "background-color: #fff3d8; color: #805b16; "
        "font-weight: 650; text-align: center;"
    ),
    "Belum dicatat": (
        "background-color: #edf0ee; color: #52615a; "
        "font-weight: 600; text-align: center;"
    ),
    "Kelebihan bayar": (
        "background-color: #fde8e7; color: #a3312c; "
        "font-weight: 700; text-align: center;"
    ),
}

DEFAULT_CATEGORIES = (
    ("Tenda", "Tenda dan pelindung area tidur."),
    ("Perlengkapan Tidur", "Perlengkapan untuk tidur di area camping."),
    ("Memasak", "Kompor dan perlengkapan memasak."),
    ("Penerangan", "Lampu dan alat penerangan camping."),
    ("Tas & Carrier", "Tas dan carrier untuk membawa perlengkapan."),
    ("Furnitur Camping", "Meja dan kursi lipat untuk area camping."),
    ("Peralatan Makan", "Peralatan makan dan minum yang dapat digunakan ulang."),
    ("Navigasi & Keselamatan", "Peralatan navigasi dan keselamatan dasar."),
    ("Perlengkapan Hujan", "Perlengkapan perlindungan dari hujan."),
)

DEFAULT_EQUIPMENT = (
    ("Tenda", "Tenda 4 Orang", 20, 50000),
    ("Tenda", "Tenda Dome 2 Orang", 15, 35000),
    ("Tenda", "Flysheet 3 x 4 Meter", 15, 12000),
    ("Perlengkapan Tidur", "Sleeping Bag", 20, 15000),
    ("Perlengkapan Tidur", "Matras Camping", 20, 10000),
    ("Perlengkapan Tidur", "Bantal Camping", 15, 5000),
    ("Memasak", "Kompor Portable", 15, 20000),
    ("Memasak", "Nesting Set", 15, 15000),
    ("Memasak", "Ketel Camping", 15, 10000),
    ("Penerangan", "Lampu Tenda LED", 20, 10000),
    ("Penerangan", "Senter Kepala", 15, 8000),
    ("Penerangan", "Lentera Camping", 15, 12000),
    ("Tas & Carrier", "Carrier 50 Liter", 15, 25000),
    ("Tas & Carrier", "Carrier 60 Liter", 15, 30000),
    ("Furnitur Camping", "Kursi Lipat Camping", 20, 10000),
    ("Furnitur Camping", "Meja Lipat Camping", 15, 20000),
    ("Peralatan Makan", "Set Alat Makan Camping", 20, 5000),
    ("Peralatan Makan", "Jeriken Air 10 Liter", 15, 8000),
    ("Navigasi & Keselamatan", "Trekking Pole", 20, 10000),
    ("Navigasi & Keselamatan", "Kompas", 15, 5000),
    ("Perlengkapan Hujan", "Jas Hujan Ponco", 20, 8000),
)


def logo_data_uri() -> str:
    with Image.open(LOGO_PATH) as image:
        image = image.convert("RGBA")
        bounds = image.getchannel("A").getbbox()
        if bounds is None:
            raise ValueError(f"Logo tidak memiliki gambar yang terlihat: {LOGO_PATH}")
        cropped = image.crop(bounds)
        image_buffer = io.BytesIO()
        cropped.save(image_buffer, format="PNG")
    encoded = b64encode(image_buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return "$".join(
        (
            "pbkdf2_sha256",
            str(PASSWORD_HASH_ITERATIONS),
            b64encode(salt).decode("ascii"),
            b64encode(digest).decode("ascii"),
        )
    )


def verify_password_hash(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iteration_text, salt_text, digest_text = stored_hash.split("$")
        iterations = int(iteration_text)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= iterations <= 1_000_000:
            return False
        salt = b64decode(salt_text, validate=True)
        expected_digest = b64decode(digest_text, validate=True)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(candidate, expected_digest)


def bootstrap_admin_credentials() -> tuple[str, str] | None:
    try:
        credentials = st.secrets["auth"]
    except (KeyError, StreamlitSecretNotFoundError):
        return None
    username = str(credentials.get("username", "")).strip().lower()
    password = str(credentials.get("password", ""))
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", username):
        raise RuntimeError(
            "Username awal pada bagian [auth] harus 3–32 karakter: huruf, angka, "
            "titik, garis bawah, atau tanda hubung."
        )
    if not password:
        raise RuntimeError(
            "Password awal pada bagian [auth] wajib diisi."
        )
    if len(password) < 12:
        raise RuntimeError(
            "Password awal pada bagian [auth] harus terdiri dari minimal 12 karakter."
        )
    return username, password


def authenticate_user(username: str, password: str) -> DatabaseRow | None:
    with connect_db() as connection:
        user = connection.execute(
            """
            SELECT id, username, password_hash, role, is_active
            FROM users WHERE username = ?
            """,
            (username.strip().lower(),),
        ).fetchone()
    if (
        user
        and user["role"] in USER_ROLES
        and user["is_active"]
        and verify_password_hash(password, user["password_hash"])
    ):
        return user
    return None


def authenticate_user_session() -> bool:
    session_user_id = st.session_state.get("user_id")
    if session_user_id is not None:
        with connect_db() as connection:
            user = connection.execute(
                """
                SELECT id, username, role, is_active
                FROM users WHERE id = ?
                """,
                (session_user_id,),
            ).fetchone()
        if user and user["role"] in USER_ROLES and user["is_active"]:
            st.session_state["username"] = user["username"]
            st.session_state["role"] = user["role"]
            return True
        for key in ("user_id", "username", "role"):
            st.session_state.pop(key, None)

    with connect_db() as connection:
        user_count = connection.execute(
            "SELECT COUNT(*) FROM users WHERE is_active = 1"
        ).fetchone()[0]
    st.title("INHARA CAMP")
    st.subheader("Login")
    if not user_count:
        st.error(
            "Belum ada akun. Konfigurasikan [auth] pada Secrets untuk membuat "
            "akun Kepala pertama."
        )
        return False

    with st.form("user_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Masuk", type="primary")

    if submitted:
        user = authenticate_user(username, password)
        if user:
            st.session_state["user_id"] = user["id"]
            st.session_state["username"] = user["username"]
            st.session_state["role"] = user["role"]
            st.rerun()
        st.error("Username atau password salah.")
    return False


def is_kepala() -> bool:
    return st.session_state.get("role") == "Kepala"


def is_owner() -> bool:
    return st.session_state.get("role") == "Owner"


def current_role() -> str | None:
    role = st.session_state.get("role")
    return role if role in USER_ROLES else None


def require_kepala_access() -> bool:
    if is_kepala():
        return True
    st.error("Fitur ini hanya dapat diakses oleh Kepala.")
    return False


class PostgresRow(dict[str, object]):
    def __getitem__(self, key: str | int) -> object:
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


class PostgresCursor:
    def __init__(self, cursor: psycopg.Cursor):
        self._cursor = cursor

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    def _row(self, values: tuple[object, ...] | None) -> PostgresRow | None:
        if values is None:
            return None
        columns = self._cursor.description
        return PostgresRow(
            (column.name, value) for column, value in zip(columns, values)
        )

    def fetchone(self) -> PostgresRow | None:
        return self._row(self._cursor.fetchone())

    def fetchall(self) -> list[PostgresRow]:
        return [
            row
            for values in self._cursor.fetchall()
            if (row := self._row(values)) is not None
        ]


class PostgresConnection:
    is_postgres = True

    def __init__(self, connection: psycopg.Connection):
        self._connection = connection

    @property
    def in_transaction(self) -> bool:
        return (
            self._connection.info.transaction_status != TransactionStatus.IDLE
        )

    def _prepare_query(self, query: str) -> str:
        query = re.sub(r"\?", "%s", query)
        return re.sub(
            r"\bGROUP_CONCAT\s*\(",
            "STRING_AGG(",
            query,
            flags=re.IGNORECASE,
        )

    def execute(
        self, query: str, parameters: tuple[object, ...] = ()
    ) -> PostgresCursor:
        if query.strip().upper() == "BEGIN IMMEDIATE":
            cursor = self._connection.execute("BEGIN")
            self._connection.execute(
                "SELECT pg_advisory_xact_lock(%s)", (8675309,)
            )
            return PostgresCursor(cursor)
        return PostgresCursor(
            self._connection.execute(self._prepare_query(query), parameters)
        )

    def executemany(
        self, query: str, parameters: Iterable[tuple[object, ...]]
    ) -> PostgresCursor:
        cursor = self._connection.cursor()
        cursor.executemany(self._prepare_query(query), parameters)
        return PostgresCursor(cursor)

    def executescript(self, script: str) -> None:
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


DatabaseConnection = sqlite3.Connection | PostgresConnection
DatabaseRow = sqlite3.Row | PostgresRow


def get_database_url() -> str | None:
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_url

    try:
        database_secrets = st.secrets["database"]
    except (KeyError, StreamlitSecretNotFoundError):
        return None

    database_url = database_secrets.get("url")
    if not isinstance(database_url, str) or not database_url.strip():
        raise RuntimeError(
            "Tambahkan database.url yang valid pada Streamlit Secrets."
        )
    return database_url


@contextmanager
def connect_db() -> Iterator[DatabaseConnection]:
    database_url = get_database_url()
    if database_url:
        connection: DatabaseConnection = PostgresConnection(
            psycopg.connect(database_url, connect_timeout=10)
        )
    else:
        sqlite_connection = sqlite3.connect(DB_PATH, timeout=10)
        sqlite_connection.row_factory = sqlite3.Row
        sqlite_connection.execute("PRAGMA foreign_keys = ON")
        connection = sqlite_connection
    try:
        yield connection
        if connection.in_transaction:
            connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def current_user_id() -> int | None:
    if get_script_run_ctx(suppress_warning=True) is None:
        return None
    return st.session_state.get("user_id")


def current_username() -> str | None:
    if get_script_run_ctx(suppress_warning=True) is None:
        return None
    username = st.session_state.get("username")
    return username if isinstance(username, str) and username else None


def record_audit(
    connection: DatabaseConnection,
    action: str,
    entity_type: str,
    entity_id: object,
    details: str = "",
) -> None:
    connection.execute(
        """
        INSERT INTO audit_log
            (actor_user_id, action, entity_type, entity_id, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            current_user_id(),
            action,
            entity_type,
            str(entity_id),
            details,
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
def validate_new_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password harus terdiri dari minimal 12 karakter.")


def require_kepala_role(actor_role: str | None) -> None:
    if actor_role != "Kepala":
        raise ValueError("Hanya Kepala yang dapat mengelola akun pengguna.")


def require_operational_role(actor_role: str | None) -> None:
    if actor_role not in {"Petugas", "Kepala"}:
        raise ValueError("Tindakan ini hanya dapat dilakukan oleh Petugas atau Kepala.")


def require_owner_role(actor_role: str | None) -> None:
    if actor_role != "Owner":
        raise ValueError("Dasbor bisnis hanya dapat diakses oleh Owner.")


def create_user_account(
    username: str,
    password: str,
    role: str = "Petugas",
    actor_role: str | None = None,
) -> None:
    require_kepala_role(actor_role)
    if role not in {"Petugas", "Owner"}:
        raise ValueError("Kepala hanya dapat membuat akun Petugas atau Owner.")
    normalized_username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", normalized_username):
        raise ValueError(
            "Username harus 3–32 karakter dan hanya berisi huruf, angka, titik, "
            "garis bawah, atau tanda hubung."
        )
    validate_new_password(password)
    with connect_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (username, password_hash, role, is_active, created_at)
            VALUES (?, ?, ?, 1, ?)
            RETURNING id
            """,
            (
                normalized_username,
                hash_password(password),
                role,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        user_id = cursor.fetchone()["id"]
        record_audit(connection, f"buat akun {role}", "user", user_id)


def change_user_password(
    user_id: int,
    current_password: str,
    new_password: str,
    confirmation: str,
    actor_user_id: int | None = None,
) -> None:
    if actor_user_id != user_id:
        raise ValueError("Anda hanya dapat mengganti password akun sendiri.")
    if new_password != confirmation:
        raise ValueError("Konfirmasi password baru tidak cocok.")
    validate_new_password(new_password)
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            "SELECT password_hash FROM users WHERE id = ? AND is_active = 1",
            (user_id,),
        ).fetchone()
        if user is None or not verify_password_hash(
            current_password, user["password_hash"]
        ):
            raise ValueError("Password saat ini tidak benar.")
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        record_audit(connection, "ganti password", "user", user_id)


def reset_user_password(
    user_id: int, new_password: str, actor_role: str | None = None
) -> None:
    require_kepala_role(actor_role)
    validate_new_password(new_password)
    with connect_db() as connection:
        cursor = connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ? AND is_active = 1",
            (hash_password(new_password), user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Akun aktif tidak ditemukan.")
        record_audit(connection, "reset password", "user", user_id)


def set_user_active(
    user_id: int, is_active: bool, actor_role: str | None = None
) -> None:
    require_kepala_role(actor_role)
    if not is_active and user_id == current_user_id():
        raise ValueError("Anda tidak dapat menonaktifkan akun sendiri.")
    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            "SELECT role, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user is None:
            raise ValueError("Akun tidak ditemukan.")
        if not is_active and user["role"] == "Kepala" and user["is_active"]:
            kepala_count = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'Kepala' AND is_active = 1"
            ).fetchone()[0]
            if kepala_count <= 1:
                raise ValueError("Setidaknya harus ada satu Kepala aktif.")
        connection.execute(
            "UPDATE users SET is_active = ? WHERE id = ?",
            (int(is_active), user_id),
        )
        record_audit(
            connection,
            "aktifkan akun" if is_active else "nonaktifkan akun",
            "user",
            user_id,
        )


def load_user_rows() -> list[DatabaseRow]:
    with connect_db() as connection:
        return connection.execute(
            "SELECT id, username, role, is_active, created_at FROM users "
            "ORDER BY role, username"
        ).fetchall()


def load_audit_rows(limit: int = 200) -> list[DatabaseRow]:
    with connect_db() as connection:
        return connection.execute(
            """
            SELECT a.created_at, COALESCE(u.username, 'akun tidak tersedia') AS username,
                   a.action, a.entity_type, a.entity_id, a.details
            FROM audit_log a
            LEFT JOIN users u ON u.id = a.actor_user_id
            ORDER BY a.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def create_daily_backup(
    database_path: Path | None = None,
    backup_dir: Path | None = None,
    backup_date: date | None = None,
) -> Path | None:
    source_path = database_path or DB_PATH
    target_dir = backup_dir or BACKUP_DIR
    snapshot_date = backup_date or date.today()
    if not source_path.exists():
        return None

    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"inhara_camp_{snapshot_date:%Y%m%d}.sqlite3"
    if not target_path.exists():
        temporary_path = target_path.with_suffix(".sqlite3.tmp")
        source = sqlite3.connect(source_path, timeout=10)
        try:
            destination = sqlite3.connect(temporary_path, timeout=10)
            try:
                source.backup(destination)
            finally:
                destination.close()
            os.replace(temporary_path, target_path)
        except (OSError, sqlite3.Error):
            if temporary_path.exists():
                temporary_path.unlink()
            raise
        finally:
            source.close()

    valid_backups = sorted(
        (
            path
            for path in target_dir.iterdir()
            if path.is_file()
            and re.fullmatch(r"inhara_camp_\d{8}\.sqlite3", path.name)
        ),
        key=lambda path: path.name,
        reverse=True,
    )
    for outdated_path in valid_backups[BACKUP_RETENTION:]:
        outdated_path.unlink()
    return target_path


def next_business_code(
    connection: DatabaseConnection, table: str, prefix: str, width: int = 3
) -> str:
    if isinstance(connection, PostgresConnection):
        sequence = connection.execute(
            "SELECT nextval(pg_get_serial_sequence(?, 'id')) AS seq",
            (table,),
        ).fetchone()
        next_id = sequence["seq"]
    else:
        sequence = connection.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)
        ).fetchone()
        next_id = (sequence["seq"] if sequence else 0) + 1
    return f"{prefix}{next_id:0{width}d}"


def business_id_from_code(code: str, prefix: str) -> int:
    return int(code[len(prefix) :])


def seed_default_catalog(connection: DatabaseConnection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    seeded = connection.execute(
        "SELECT value FROM app_settings WHERE key = 'default_catalog_version'"
    ).fetchone()
    if seeded and seeded["value"] == DEFAULT_CATALOG_VERSION:
        return

    category_ids = {}
    for name, description in DEFAULT_CATEGORIES:
        category_code = next_business_code(connection, "categories", "KAT")
        category_id = business_id_from_code(category_code, "KAT")
        connection.execute(
            """
            INSERT INTO categories (id, code, name, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (
                category_id,
                category_code,
                name,
                description,
            ),
        )
        row = connection.execute(
            "SELECT id FROM categories WHERE name = ?", (name,)
        ).fetchone()
        category_ids[name] = row["id"]

    for category_name, equipment_name, stock, daily_rate in DEFAULT_EQUIPMENT:
        existing = connection.execute(
            """
            SELECT id FROM equipment
            WHERE LOWER(equipment_name) = LOWER(?)
            """,
            (equipment_name,),
        ).fetchone()
        if existing:
            continue
        equipment_code = next_business_code(connection, "equipment", "ALT")
        equipment_id = business_id_from_code(equipment_code, "ALT")
        connection.execute(
            """
            INSERT INTO equipment
                (id, code, equipment_name, category_id, stock, daily_rate)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                equipment_id,
                equipment_code,
                equipment_name,
                category_ids[category_name],
                stock,
                daily_rate,
            ),
        )
        sync_equipment_units(connection, equipment_id, stock)

    connection.execute(
        """
        INSERT INTO app_settings (key, value)
        VALUES ('default_catalog_version', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (DEFAULT_CATALOG_VERSION,),
    )


POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS equipment (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    equipment_name TEXT NOT NULL DEFAULT '',
    category_id BIGINT NOT NULL REFERENCES categories(id),
    stock INTEGER NOT NULL CHECK (stock >= 0),
    daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0)
);
CREATE TABLE IF NOT EXISTS customers (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS rental_transactions (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    customer_id BIGINT NOT NULL REFERENCES customers(id),
    customer_name TEXT NOT NULL,
    customer_address TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    rent_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    total INTEGER NOT NULL CHECK (total >= 0),
    status TEXT NOT NULL DEFAULT 'Aktif',
    returned_at TEXT,
    cancelled_at TEXT,
    cancellation_note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    cancelled_by TEXT NOT NULL DEFAULT '',
    fine INTEGER NOT NULL DEFAULT 0 CHECK (fine >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rental_details (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    transaction_id BIGINT NOT NULL
        REFERENCES rental_transactions(id) ON DELETE CASCADE,
    equipment_id BIGINT NOT NULL REFERENCES equipment(id),
    quantity INTEGER NOT NULL CHECK (quantity >= 1),
    daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    UNIQUE (transaction_id, equipment_id)
);
CREATE TABLE IF NOT EXISTS equipment_units (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    equipment_id BIGINT NOT NULL
        REFERENCES equipment(id) ON DELETE CASCADE,
    unit_number INTEGER NOT NULL CHECK (unit_number >= 1),
    unit_code TEXT NOT NULL UNIQUE,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (equipment_id, unit_number)
);
CREATE TABLE IF NOT EXISTS rental_unit_details (
    transaction_id BIGINT NOT NULL
        REFERENCES rental_transactions(id) ON DELETE CASCADE,
    equipment_unit_id BIGINT NOT NULL REFERENCES equipment_units(id),
    PRIMARY KEY (transaction_id, equipment_unit_id)
);
CREATE TABLE IF NOT EXISTS rental_unit_returns (
    transaction_id BIGINT NOT NULL,
    equipment_unit_id BIGINT NOT NULL,
    returned_at TEXT NOT NULL,
    fine INTEGER NOT NULL DEFAULT 0 CHECK (fine >= 0),
    PRIMARY KEY (transaction_id, equipment_unit_id),
    FOREIGN KEY (transaction_id, equipment_unit_id)
        REFERENCES rental_unit_details(transaction_id, equipment_unit_id)
        ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS rental_payments (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    transaction_id BIGINT NOT NULL
        REFERENCES rental_transactions(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (
        kind IN ('Pembayaran', 'Uang jaminan', 'Pengembalian jaminan')
    ),
    amount INTEGER NOT NULL CHECK (amount > 0),
    paid_at TEXT NOT NULL,
    method TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS stock_receipts (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    received_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stock_receipt_details (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    receipt_id BIGINT NOT NULL
        REFERENCES stock_receipts(id) ON DELETE CASCADE,
    equipment_id BIGINT NOT NULL REFERENCES equipment(id),
    quantity INTEGER NOT NULL CHECK (quantity >= 1),
    UNIQUE (receipt_id, equipment_id)
);
CREATE TABLE IF NOT EXISTS users (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('Petugas', 'Kepala', 'Owner')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    actor_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rental_unit_details_unit
    ON rental_unit_details(equipment_unit_id);
CREATE INDEX IF NOT EXISTS idx_rental_payments_transaction
    ON rental_payments(transaction_id, paid_at, id);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at
    ON audit_log(created_at, id);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _finish_database_setup(connection: DatabaseConnection) -> None:
    migrate_transaction_actor_columns(connection)
    seed_default_catalog(connection)
    for equipment in connection.execute(
        "SELECT id, stock FROM equipment ORDER BY id"
    ).fetchall():
        active_count = connection.execute(
            """
            SELECT COUNT(*) FROM equipment_units
            WHERE equipment_id = ? AND is_active = 1
            """,
            (equipment["id"],),
        ).fetchone()[0]
        if active_count < equipment["stock"]:
            sync_equipment_units(connection, equipment["id"], equipment["stock"])

    backfill_rental_unit_details(connection)
    backfill_rental_unit_returns(connection)
    seed_bootstrap_admin(connection)
    seed_demo_accounts(connection)


def migrate_transaction_actor_columns(connection: DatabaseConnection) -> None:
    if isinstance(connection, PostgresConnection):
        transaction_columns = {
            row["column_name"]
            for row in connection.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'rental_transactions'
                  AND table_schema = current_schema()
                """
            ).fetchall()
        }
    else:
        transaction_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(rental_transactions)"
            ).fetchall()
        }

    if "created_by" not in transaction_columns:
        connection.execute(
            "ALTER TABLE rental_transactions "
            "ADD COLUMN created_by TEXT NOT NULL DEFAULT ''"
        )
    if "cancelled_by" not in transaction_columns:
        connection.execute(
            "ALTER TABLE rental_transactions "
            "ADD COLUMN cancelled_by TEXT NOT NULL DEFAULT ''"
        )

    connection.execute(
        """
        UPDATE rental_transactions
        SET created_by = COALESCE((
            SELECT u.username
            FROM audit_log a
            JOIN users u ON u.id = a.actor_user_id
            WHERE a.entity_type = 'rental'
              AND a.entity_id = CAST(rental_transactions.id AS TEXT)
              AND a.action = 'buat transaksi'
            ORDER BY a.id
            LIMIT 1
        ), 'Tidak tercatat')
        WHERE created_by = ''
        """
    )
    connection.execute(
        """
        UPDATE rental_transactions
        SET cancelled_by = COALESCE((
            SELECT u.username
            FROM audit_log a
            JOIN users u ON u.id = a.actor_user_id
            WHERE a.entity_type = 'rental'
              AND a.entity_id = CAST(rental_transactions.id AS TEXT)
              AND a.action = 'batalkan transaksi'
            ORDER BY a.id DESC
            LIMIT 1
        ), 'Tidak tercatat')
        WHERE status = 'Dibatalkan' AND cancelled_by = ''
        """
    )


def migrate_multi_role_users(connection: DatabaseConnection) -> None:
    if isinstance(connection, PostgresConnection):
        constraint = connection.execute(
            """
            SELECT pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE conrelid = 'users'::regclass
              AND conname = 'users_role_check'
            """
        ).fetchone()
        if constraint:
            connection.execute(
                "ALTER TABLE users DROP CONSTRAINT users_role_check"
            )
        connection.execute(
            """
            UPDATE users
            SET role = CASE
                    WHEN role = 'Admin' THEN 'Kepala'
                    WHEN role IN ('Petugas', 'Kepala', 'Owner') THEN role
                    ELSE 'Kepala'
                END,
                is_active = CASE
                    WHEN role IN ('Admin', 'Petugas', 'Kepala', 'Owner')
                    THEN is_active ELSE 0
                END
            """
        )
        connection.execute(
            """
            ALTER TABLE users
            ADD CONSTRAINT users_role_check
            CHECK (role IN ('Petugas', 'Kepala', 'Owner'))
            """
        )
        return

    users_schema = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    if users_schema is None:
        return
    schema_sql = users_schema["sql"].casefold()
    if all(role.casefold() in schema_sql for role in USER_ROLES):
        connection.execute(
            "UPDATE users SET role = 'Kepala' WHERE role = 'Admin'"
        )
        return

    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE users_multi_role (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (
                    role IN ('Petugas', 'Kepala', 'Owner')
                ),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO users_multi_role
                (id, username, password_hash, role, is_active, created_at)
            SELECT id, username, password_hash,
                   CASE
                       WHEN role = 'Admin' THEN 'Kepala'
                       WHEN role IN ('Petugas', 'Kepala', 'Owner') THEN role
                       ELSE 'Kepala'
                   END,
                   CASE
                       WHEN role IN ('Admin', 'Petugas', 'Kepala', 'Owner')
                       THEN is_active ELSE 0
                   END,
                   created_at
            FROM users
            """
        )
        connection.execute("DROP TABLE users")
        connection.execute("ALTER TABLE users_multi_role RENAME TO users")
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def seed_bootstrap_admin(connection: DatabaseConnection) -> None:
    active_kepala = connection.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'Kepala' AND is_active = 1"
    ).fetchone()[0]
    if active_kepala:
        return
    credentials = bootstrap_admin_credentials()
    if credentials is None:
        return
    username, password = credentials
    existing_user = connection.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()
    if existing_user:
        connection.execute(
            """
            UPDATE users
            SET password_hash = ?, role = 'Kepala', is_active = 1
            WHERE id = ?
            """,
            (hash_password(password), existing_user["id"]),
        )
    else:
        connection.execute(
            """
            INSERT INTO users (username, password_hash, role, is_active, created_at)
            VALUES (?, ?, 'Kepala', 1, ?)
            """,
            (
                username,
                hash_password(password),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def demo_account_credentials() -> tuple[tuple[str, str, str], ...]:
    try:
        settings = st.secrets["demo_accounts"]
    except (KeyError, StreamlitSecretNotFoundError):
        return ()

    accounts = []
    account_settings = (
        ("Kepala", "kepala_username", "kepala_password", True),
        ("Petugas", "petugas_username", "petugas_password", False),
        ("Owner", "owner_username", "owner_password", False),
    )
    for role, username_key, password_key, optional in account_settings:
        username = str(settings.get(username_key, "")).strip().lower()
        password = str(settings.get(password_key, ""))
        if optional and not username and not password:
            continue
        if not re.fullmatch(r"[a-z0-9._-]{3,32}", username):
            raise RuntimeError(f"Username demo {role} pada Secrets tidak valid.")
        if len(password) < 12:
            raise RuntimeError(
                f"Password demo {role} pada Secrets harus minimal 12 karakter."
            )
        accounts.append((username, password, role))
    return tuple(accounts)


def seed_demo_accounts(connection: DatabaseConnection) -> None:
    for username, password, role in demo_account_credentials():
        existing = connection.execute(
            "SELECT role, is_active FROM users WHERE username = ?", (username,)
        ).fetchone()
        if existing:
            if existing["role"] != role or not existing["is_active"]:
                LOGGER.warning(
                    "Configured demo account %r is inactive or has role %r "
                    "(expected %r); leaving the existing account unchanged.",
                    username,
                    existing["role"],
                    role,
                )
            continue
        cursor = connection.execute(
            """
            INSERT INTO users (username, password_hash, role, is_active, created_at)
            VALUES (?, ?, ?, 1, ?)
            RETURNING id
            """,
            (
                username,
                hash_password(password),
                role,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        user_id = cursor.fetchone()["id"]
        record_audit(connection, f"buat akun demo {role}", "user", user_id)


def _init_postgres_db() -> None:
    with connect_db() as connection:
        if not isinstance(connection, PostgresConnection):
            raise RuntimeError("Koneksi PostgreSQL tidak tersedia.")
        connection.executescript(POSTGRES_SCHEMA)
        migrate_multi_role_users(connection)
        _finish_database_setup(connection)


def init_db(seed_simulation: bool = False) -> None:
    if get_database_url():
        _init_postgres_db()
        if seed_simulation:
            seed_simulation_data()
        return

    with connect_db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS equipment (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                equipment_name TEXT NOT NULL DEFAULT '',
                category_id INTEGER NOT NULL REFERENCES categories(id),
                stock INTEGER NOT NULL CHECK (stock >= 0),
                daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0)
            );
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                address TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS rental_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                customer_id INTEGER NOT NULL REFERENCES customers(id),
                customer_name TEXT NOT NULL,
                customer_address TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                rent_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                total INTEGER NOT NULL CHECK (total >= 0),
                status TEXT NOT NULL DEFAULT 'Aktif',
                returned_at TEXT,
                cancelled_at TEXT,
                cancellation_note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL DEFAULT '',
                cancelled_by TEXT NOT NULL DEFAULT '',
                fine INTEGER NOT NULL DEFAULT 0 CHECK (fine >= 0),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rental_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL
                    REFERENCES rental_transactions(id) ON DELETE CASCADE,
                equipment_id INTEGER NOT NULL REFERENCES equipment(id),
                quantity INTEGER NOT NULL CHECK (quantity >= 1),
                daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0),
                subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
                UNIQUE (transaction_id, equipment_id)
            );
            CREATE TABLE IF NOT EXISTS equipment_units (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                equipment_id INTEGER NOT NULL
                    REFERENCES equipment(id) ON DELETE CASCADE,
                unit_number INTEGER NOT NULL CHECK (unit_number >= 1),
                unit_code TEXT NOT NULL UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                UNIQUE (equipment_id, unit_number)
            );
            CREATE TABLE IF NOT EXISTS rental_unit_details (
                transaction_id INTEGER NOT NULL
                    REFERENCES rental_transactions(id) ON DELETE CASCADE,
                equipment_unit_id INTEGER NOT NULL
                    REFERENCES equipment_units(id),
                PRIMARY KEY (transaction_id, equipment_unit_id)
            );
            CREATE TABLE IF NOT EXISTS rental_unit_returns (
                transaction_id INTEGER NOT NULL,
                equipment_unit_id INTEGER NOT NULL,
                returned_at TEXT NOT NULL,
                fine INTEGER NOT NULL DEFAULT 0 CHECK (fine >= 0),
                PRIMARY KEY (transaction_id, equipment_unit_id),
                FOREIGN KEY (transaction_id, equipment_unit_id)
                    REFERENCES rental_unit_details(transaction_id, equipment_unit_id)
                    ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS rental_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL
                    REFERENCES rental_transactions(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (
                    kind IN ('Pembayaran', 'Uang jaminan', 'Pengembalian jaminan')
                ),
                amount INTEGER NOT NULL CHECK (amount > 0),
                paid_at TEXT NOT NULL,
                method TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS stock_receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                received_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS stock_receipt_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_id INTEGER NOT NULL
                    REFERENCES stock_receipts(id) ON DELETE CASCADE,
                equipment_id INTEGER NOT NULL REFERENCES equipment(id),
                quantity INTEGER NOT NULL CHECK (quantity >= 1),
                UNIQUE (receipt_id, equipment_id)
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (
                    role IN ('Petugas', 'Kepala', 'Owner')
                ),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_rental_unit_details_unit
                ON rental_unit_details(equipment_unit_id);
            CREATE INDEX IF NOT EXISTS idx_rental_payments_transaction
                ON rental_payments(transaction_id, paid_at, id);
            CREATE INDEX IF NOT EXISTS idx_audit_log_created_at
                ON audit_log(created_at, id);
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        transaction_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(rental_transactions)"
            )
        }
        if "cancelled_at" not in transaction_columns:
            connection.execute(
                "ALTER TABLE rental_transactions ADD COLUMN cancelled_at TEXT"
            )
        if "cancellation_note" not in transaction_columns:
            connection.execute(
                """
                ALTER TABLE rental_transactions
                ADD COLUMN cancellation_note TEXT NOT NULL DEFAULT ''
                """
            )
        if "created_by" not in transaction_columns:
            connection.execute(
                "ALTER TABLE rental_transactions "
                "ADD COLUMN created_by TEXT NOT NULL DEFAULT ''"
            )
        if "cancelled_by" not in transaction_columns:
            connection.execute(
                "ALTER TABLE rental_transactions "
                "ADD COLUMN cancelled_by TEXT NOT NULL DEFAULT ''"
            )

        equipment_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(equipment)")
        }
        if "equipment_name" not in equipment_columns:
            connection.execute(
                "ALTER TABLE equipment ADD COLUMN equipment_name TEXT NOT NULL DEFAULT ''"
            )
            connection.execute(
                "UPDATE equipment SET equipment_name = name WHERE equipment_name = ''"
            )
            equipment_columns.add("equipment_name")
        if "name" in equipment_columns:
            connection.execute("PRAGMA foreign_keys = OFF")
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """
                    CREATE TABLE equipment_without_type (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        code TEXT NOT NULL UNIQUE,
                        equipment_name TEXT NOT NULL DEFAULT '',
                        category_id INTEGER NOT NULL REFERENCES categories(id),
                        stock INTEGER NOT NULL CHECK (stock >= 0),
                        daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0)
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO equipment_without_type
                        (id, code, equipment_name, category_id, stock, daily_rate)
                    SELECT id, code, equipment_name, category_id, stock, daily_rate
                    FROM equipment
                    """
                )
                connection.execute("DROP TABLE equipment")
                connection.execute(
                    "ALTER TABLE equipment_without_type RENAME TO equipment"
                )
                connection.commit()
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise
            finally:
                connection.execute("PRAGMA foreign_keys = ON")

        migrate_multi_role_users(connection)
        _finish_database_setup(connection)

    if seed_simulation:
        seed_simulation_data()


def seed_simulation_data() -> bool:
    now = datetime.now().isoformat(timespec="seconds")
    today = date.today()
    current_month = today.replace(day=1)
    previous_month = current_month - timedelta(days=1)
    two_months_ago = previous_month.replace(day=1) - timedelta(days=1)
    simulation_periods = (two_months_ago.replace(day=1), previous_month.replace(day=1))
    historical_starts = [
        month_start + timedelta(days=2)
        for month_start in simulation_periods
    ] + [
        month_start + timedelta(days=7)
        for month_start in simulation_periods
    ]
    historical_starts.sort()
    entries: list[tuple[date, date, str, str]] = [
        (start, start + timedelta(days=2), "Selesai", "")
        for start in historical_starts
    ]
    completed_start = today - timedelta(days=min(10, max(2, today.day - 1)))
    entries.append(
        (completed_start, completed_start + timedelta(days=2), "Selesai", "")
    )
    overdue_start = today - timedelta(days=4)
    entries.append(
        (overdue_start, today - timedelta(days=2), "Aktif", "")
    )
    future_start = today + timedelta(days=2)
    entries.append(
        (
            future_start,
            future_start + timedelta(days=2),
            "Dibatalkan",
            "Pembatalan contoh untuk uji sistem.",
        )
    )

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        seed_state = connection.execute(
            "SELECT value FROM app_settings WHERE key = 'simulation_seed_version'"
        ).fetchone()
        if seed_state:
            return False
        existing_transactions = connection.execute(
            "SELECT COUNT(*) FROM rental_transactions"
        ).fetchone()[0]
        if existing_transactions:
            connection.execute(
                """
                INSERT INTO app_settings (key, value)
                VALUES ('simulation_seed_version', 'existing-data')
                """
            )
            return False

        equipment = connection.execute(
            """
            SELECT e.id, e.code, e.equipment_name, e.daily_rate
            FROM equipment e
            WHERE e.stock > 0
            ORDER BY e.id
            LIMIT 1
            """
        ).fetchone()
        if equipment is None:
            raise RuntimeError("Data simulasi tidak dapat dibuat tanpa stok alat.")
        for index, (start, due, status, cancellation_note) in enumerate(
            entries, start=1
        ):
            customer_name = f"Penyewa Simulasi {index:02d}"
            customer_phone = f"SIMULASI-{index:04d}"
            connection.execute(
                """
                INSERT INTO customers (name, address, phone)
                VALUES (?, ?, ?)
                ON CONFLICT(phone) DO NOTHING
                """,
                (
                    customer_name,
                    "Alamat contoh, bukan alamat nyata",
                    customer_phone,
                ),
            )
            customer = connection.execute(
                "SELECT id FROM customers WHERE phone = ?", (customer_phone,)
            ).fetchone()
            transaction_code = next_business_code(
                connection, "rental_transactions", "TRX", 6
            )
            transaction_id = business_id_from_code(transaction_code, "TRX")
            quantity = 1
            subtotal = equipment["daily_rate"] * rental_days(start, due) * quantity
            cancelled_at = now if status == "Dibatalkan" else None
            created_at = datetime.combine(start, datetime.min.time()).isoformat()
            connection.execute(
                """
                INSERT INTO rental_transactions (
                    id, code, customer_id, customer_name, customer_address,
                    customer_phone, rent_date, due_date, total, status,
                    returned_at, cancelled_at, cancellation_note, created_by,
                    cancelled_by, fine, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    transaction_id,
                    transaction_code,
                    customer["id"],
                    customer_name,
                    "Alamat contoh, bukan alamat nyata",
                    customer_phone,
                    start.isoformat(),
                    due.isoformat(),
                    subtotal,
                    status,
                    due.isoformat() if status == "Selesai" else None,
                    cancelled_at,
                    cancellation_note,
                    "SIMULASI",
                    "SIMULASI" if status == "Dibatalkan" else "",
                    created_at,
                ),
            )
            connection.execute(
                """
                INSERT INTO rental_details
                    (transaction_id, equipment_id, quantity, daily_rate, subtotal)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    transaction_id,
                    equipment["id"],
                    quantity,
                    equipment["daily_rate"],
                    subtotal,
                ),
            )
            available_units = get_available_equipment_unit_ids(
                connection, equipment["id"], start, due
            )
            if not available_units:
                raise RuntimeError(
                    "Stok contoh tidak cukup untuk membuat jadwal simulasi."
                )
            unit_id = available_units[0]
            connection.execute(
                """
                INSERT INTO rental_unit_details (transaction_id, equipment_unit_id)
                VALUES (?, ?)
                """,
                (transaction_id, unit_id),
            )
            if status == "Selesai":
                connection.execute(
                    """
                    INSERT INTO rental_unit_returns
                        (transaction_id, equipment_unit_id, returned_at, fine)
                    VALUES (?, ?, ?, 0)
                    """,
                    (transaction_id, unit_id, due.isoformat()),
                )
            payment_amount = (
                subtotal
                if status in {"Selesai", "Dibatalkan"}
                else minimum_down_payment(subtotal)
            )
            connection.execute(
                """
                INSERT INTO rental_payments
                    (transaction_id, kind, amount, paid_at, method, note)
                VALUES (?, 'Pembayaran', ?, ?, 'Tunai', 'Data simulasi')
                """,
                (transaction_id, payment_amount, start.isoformat()),
            )
            connection.execute(
                """
                INSERT INTO audit_log
                    (actor_user_id, action, entity_type, entity_id, details, created_at)
                VALUES (NULL, 'buat transaksi', 'rental', ?, ?, ?)
                """,
                (str(transaction_id), transaction_code, created_at),
            )
            if status == "Dibatalkan":
                connection.execute(
                    """
                    INSERT INTO audit_log
                        (actor_user_id, action, entity_type, entity_id, details, created_at)
                    VALUES (NULL, 'batalkan transaksi', 'rental', ?, ?, ?)
                    """,
                    (str(transaction_id), cancellation_note, now),
                )

        connection.execute(
            """
            INSERT INTO app_settings (key, value)
            VALUES ('simulation_seed_version', 'uas-2026-v1')
            """
        )
    return True


def rental_days(start: date, due: date) -> int:
    return max(1, (due - start).days)


def minimum_down_payment(total: int) -> int:
    return (total + 1) // 2


def calculate_fine(late_days: int, quantity: int, daily_rate: int) -> int:
    amount = late_days * quantity * daily_rate * FINE_RATE_PERCENT
    return (amount + 50) // 100


def create_equipment_units(
    connection: DatabaseConnection, equipment_id: int, quantity: int
) -> None:
    equipment = connection.execute(
        "SELECT code FROM equipment WHERE id = ?", (equipment_id,)
    ).fetchone()
    if equipment is None:
        raise ValueError("Alat tidak ditemukan.")
    last_number = connection.execute(
        "SELECT COALESCE(MAX(unit_number), 0) FROM equipment_units WHERE equipment_id = ?",
        (equipment_id,),
    ).fetchone()[0]
    connection.executemany(
        """
        INSERT INTO equipment_units (equipment_id, unit_number, unit_code)
        VALUES (?, ?, ?)
        """,
        [
            (equipment_id, number, f"{equipment['code']}-{number:03d}")
            for number in range(last_number + 1, last_number + quantity + 1)
        ],
    )


def sync_equipment_units(
    connection: DatabaseConnection, equipment_id: int, target_stock: int
) -> None:
    active_count = connection.execute(
        "SELECT COUNT(*) FROM equipment_units WHERE equipment_id = ? AND is_active = 1",
        (equipment_id,),
    ).fetchone()[0]
    if target_stock > active_count:
        inactive_units = connection.execute(
            """
            SELECT id FROM equipment_units
            WHERE equipment_id = ? AND is_active = 0
            ORDER BY unit_number
            LIMIT ?
            """,
            (equipment_id, target_stock - active_count),
        ).fetchall()
        connection.executemany(
            "UPDATE equipment_units SET is_active = 1 WHERE id = ?",
            [(row["id"],) for row in inactive_units],
        )
        remaining = target_stock - active_count - len(inactive_units)
        if remaining:
            create_equipment_units(connection, equipment_id, remaining)
    elif target_stock < active_count:
        units_to_deactivate = active_count - target_stock
        unused_units = connection.execute(
            """
            SELECT u.id
            FROM equipment_units u
            WHERE u.equipment_id = ? AND u.is_active = 1
              AND NOT EXISTS (
                  SELECT 1
                  FROM rental_unit_details ru
                  WHERE ru.equipment_unit_id = u.id
                    AND NOT EXISTS (
                        SELECT 1
                        FROM rental_unit_returns rr
                        WHERE rr.transaction_id = ru.transaction_id
                          AND rr.equipment_unit_id = ru.equipment_unit_id
                    )
              )
            ORDER BY u.unit_number DESC
            LIMIT ?
            """,
            (equipment_id, units_to_deactivate),
        ).fetchall()
        if len(unused_units) != units_to_deactivate:
            raise ValueError(
                "Stok tidak dapat dikurangi karena unit masih disewa "
                "atau memiliki jadwal penyewaan."
            )
        connection.executemany(
            "UPDATE equipment_units SET is_active = 0 WHERE id = ?",
            [(row["id"],) for row in unused_units],
        )


def save_stock_receipt(
    received_at: date,
    note: str,
    quantities: dict[int, int],
    actor_role: str | None = None,
) -> str:
    require_operational_role(actor_role)
    if received_at > date.today():
        raise ValueError("Tanggal barang masuk tidak boleh di masa depan.")
    if not note.strip():
        raise ValueError("Catatan atau nomor nota wajib diisi.")
    if not quantities or any(quantity < 1 for quantity in quantities.values()):
        raise ValueError("Pilih alat dan jumlah barang masuk yang valid.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        code = next_business_code(connection, "stock_receipts", "MSK", 6)
        receipt_id = business_id_from_code(code, "MSK")
        connection.execute(
            """
            INSERT INTO stock_receipts (id, code, received_at, note, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                receipt_id,
                code,
                received_at.isoformat(),
                note.strip(),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        for equipment_id, quantity in quantities.items():
            equipment = connection.execute(
                "SELECT stock FROM equipment WHERE id = ?", (equipment_id,)
            ).fetchone()
            if equipment is None:
                raise ValueError("Salah satu alat yang dipilih tidak ditemukan.")
            new_stock = equipment["stock"] + quantity
            connection.execute(
                "UPDATE equipment SET stock = ? WHERE id = ?",
                (new_stock, equipment_id),
            )
            sync_equipment_units(connection, equipment_id, new_stock)
            connection.execute(
                """
                INSERT INTO stock_receipt_details
                    (receipt_id, equipment_id, quantity)
                VALUES (?, ?, ?)
                """,
                (receipt_id, equipment_id, quantity),
            )
        record_audit(
            connection,
            "catat barang masuk",
            "stock_receipt",
            code,
            note.strip(),
        )
    return code


def load_stock_receipt_rows() -> list[DatabaseRow]:
    with connect_db() as connection:
        return connection.execute(
            """
            SELECT r.code, r.received_at, r.note,
                   e.code AS equipment_code, e.equipment_name, d.quantity
            FROM stock_receipts r
            JOIN stock_receipt_details d ON d.receipt_id = r.id
            JOIN equipment e ON e.id = d.equipment_id
            ORDER BY r.received_at DESC, r.id DESC, e.equipment_name
            """
        ).fetchall()


def backfill_rental_unit_details(connection: DatabaseConnection) -> None:
    details = connection.execute(
        """
        SELECT d.transaction_id, d.equipment_id, d.quantity,
               t.rent_date, t.due_date, t.returned_at
        FROM rental_details d
        JOIN rental_transactions t ON t.id = d.transaction_id
        ORDER BY t.rent_date, t.id, d.equipment_id
        """
    ).fetchall()
    for detail in details:
        assigned_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM rental_unit_details ru
            JOIN equipment_units u ON u.id = ru.equipment_unit_id
            WHERE ru.transaction_id = ? AND u.equipment_id = ?
            """,
            (detail["transaction_id"], detail["equipment_id"]),
        ).fetchone()[0]
        missing_count = detail["quantity"] - assigned_count
        while missing_count > 0:
            units = connection.execute(
                """
                SELECT id FROM equipment_units
                WHERE equipment_id = ? AND is_active = 1
                ORDER BY unit_number
                """,
                (detail["equipment_id"],),
            ).fetchall()
            available_units = get_available_equipment_unit_ids(
                connection,
                detail["equipment_id"],
                date.fromisoformat(detail["rent_date"]),
                date.fromisoformat(detail["due_date"]),
            )
            unit_id = next(
                (unit["id"] for unit in units if unit["id"] in available_units),
                None,
            )
            if unit_id is None:
                equipment = connection.execute(
                    "SELECT stock FROM equipment WHERE id = ?",
                    (detail["equipment_id"],),
                ).fetchone()
                create_equipment_units(connection, detail["equipment_id"], 1)
                unit_id = connection.execute(
                    """
                    SELECT id FROM equipment_units
                    WHERE equipment_id = ?
                    ORDER BY unit_number DESC LIMIT 1
                    """,
                    (detail["equipment_id"],),
                ).fetchone()["id"]
                connection.execute(
                    "UPDATE equipment SET stock = ? WHERE id = ?",
                    (equipment["stock"] + 1, detail["equipment_id"]),
                )
            connection.execute(
                """
                INSERT INTO rental_unit_details (transaction_id, equipment_unit_id)
                VALUES (?, ?)
                """,
                (detail["transaction_id"], unit_id),
            )
            missing_count -= 1


def backfill_rental_unit_returns(connection: DatabaseConnection) -> None:
    completed = connection.execute(
        """
        SELECT id, returned_at, fine, due_date
        FROM rental_transactions
        WHERE returned_at IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM rental_unit_returns
              WHERE transaction_id = rental_transactions.id
          )
        """
    ).fetchall()
    for transaction in completed:
        late_days = max(
            0,
            (
                date.fromisoformat(transaction["returned_at"])
                - date.fromisoformat(transaction["due_date"])
            ).days,
        )
        units = connection.execute(
            """
            SELECT ru.equipment_unit_id, d.daily_rate
            FROM rental_unit_details ru
            JOIN equipment_units u ON u.id = ru.equipment_unit_id
            JOIN rental_details d
              ON d.transaction_id = ru.transaction_id
             AND d.equipment_id = u.equipment_id
            WHERE ru.transaction_id = ?
            ORDER BY u.equipment_id, u.unit_number
            """,
            (transaction["id"],),
        ).fetchall()
        if not units:
            continue
        calculated_fines = [
            calculate_fine(late_days, 1, unit["daily_rate"])
            for unit in units
        ]
        calculated_total = sum(calculated_fines)
        if calculated_total:
            allocated_fines = [
                transaction["fine"] * amount // calculated_total
                for amount in calculated_fines
            ]
            allocated_fines[-1] += transaction["fine"] - sum(allocated_fines)
        else:
            allocated_fines = [0] * len(units)
            allocated_fines[-1] = transaction["fine"]
        connection.executemany(
            """
            INSERT INTO rental_unit_returns
                (transaction_id, equipment_unit_id, returned_at, fine)
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    transaction["id"],
                    unit["equipment_unit_id"],
                    transaction["returned_at"],
                    fine,
                )
                for unit, fine in zip(units, allocated_fines)
            ],
        )


def _exclusive_end(start: date, end: date) -> date:
    return max(end, start + timedelta(days=1))


def available_stock(
    stock: int,
    start: date,
    due: date,
    bookings: Iterable[tuple[date, date, date | None, int]],
) -> int:
    """Return the minimum stock available at any point in the requested period."""
    period_end = _exclusive_end(start, due)
    intervals: list[tuple[date, date, int]] = []

    for booking_start, planned_end, returned_at, quantity in bookings:
        actual_end = (
            returned_at + timedelta(days=1)
            if returned_at is not None
            else date.max
        )
        booking_end = _exclusive_end(booking_start, actual_end)
        if booking_start < period_end and booking_end > start:
            intervals.append((booking_start, booking_end, quantity))

    checkpoints = {start}
    checkpoints.update(
        booking_start
        for booking_start, _, _ in intervals
        if start < booking_start < period_end
    )
    most_reserved = max(
        (
            sum(
                quantity
                for booking_start, booking_end, quantity in intervals
                if booking_start <= checkpoint < booking_end
            )
            for checkpoint in checkpoints
        ),
        default=0,
    )
    return max(0, stock - most_reserved)


def get_available_equipment_unit_ids(
    connection: DatabaseConnection,
    equipment_id: int,
    start: date,
    due: date,
) -> list[int]:
    units = connection.execute(
        """
        SELECT id FROM equipment_units
        WHERE equipment_id = ? AND is_active = 1
        ORDER BY unit_number
        """,
        (equipment_id,),
    ).fetchall()
    available_ids = []
    for unit in units:
        rows = connection.execute(
            """
            SELECT t.rent_date, t.due_date,
                   COALESCE(rr.returned_at, t.returned_at) AS returned_at
            FROM rental_unit_details ru
            JOIN rental_transactions t ON t.id = ru.transaction_id
            LEFT JOIN rental_unit_returns rr
              ON rr.transaction_id = ru.transaction_id
             AND rr.equipment_unit_id = ru.equipment_unit_id
            WHERE ru.equipment_unit_id = ?
              AND t.status != 'Dibatalkan'
            """,
            (unit["id"],),
        ).fetchall()
        bookings = [
            (
                date.fromisoformat(row["rent_date"]),
                date.fromisoformat(row["due_date"]),
                date.fromisoformat(row["returned_at"])
                if row["returned_at"]
                else None,
                1,
            )
            for row in rows
        ]
        if available_stock(1, start, due, bookings):
            available_ids.append(unit["id"])
    return available_ids


def get_available_stock(
    equipment_id: int, start: date, due: date
) -> int:
    with connect_db() as connection:
        return len(
            get_available_equipment_unit_ids(connection, equipment_id, start, due)
        )


def equipment_unit_status(
    unit_id: int, is_active: bool, today: date
) -> str:
    if not is_active:
        return "Tidak aktif"
    with connect_db() as connection:
        bookings = connection.execute(
            """
            SELECT t.rent_date, t.due_date,
                   COALESCE(rr.returned_at, t.returned_at) AS returned_at
            FROM rental_unit_details ru
            JOIN rental_transactions t ON t.id = ru.transaction_id
            LEFT JOIN rental_unit_returns rr
              ON rr.transaction_id = ru.transaction_id
             AND rr.equipment_unit_id = ru.equipment_unit_id
            WHERE ru.equipment_unit_id = ?
              AND t.status != 'Dibatalkan'
            ORDER BY t.rent_date
            """,
            (unit_id,),
        ).fetchall()
    parsed_bookings = [
        (
            date.fromisoformat(row["rent_date"]),
            date.fromisoformat(row["due_date"]),
            date.fromisoformat(row["returned_at"])
            if row["returned_at"]
            else None,
            1,
        )
        for row in bookings
    ]
    for booking in parsed_bookings:
        if not available_stock(1, today, today, [booking]):
            start, due, returned_at, _ = booking
            if returned_at == today:
                return "Dikembalikan hari ini"
            if returned_at is None and due < today:
                return "Terlambat"
            if start <= today:
                return "Sedang disewa"
    if any(start > today for start, _, _, _ in parsed_bookings):
        return "Akan datang"
    return "Tersedia"


def load_equipment_unit_rows(today: date) -> list[dict[str, object]]:
    with connect_db() as connection:
        units = connection.execute(
            """
            SELECT u.id, u.unit_code, u.is_active,
                   e.equipment_name, e.daily_rate, c.name AS category
            FROM equipment_units u
            JOIN equipment e ON e.id = u.equipment_id
            JOIN categories c ON c.id = e.category_id
            ORDER BY c.name, e.equipment_name, u.unit_number
            """
        ).fetchall()
    return [
        {
            "Kode unit": unit["unit_code"],
            "Nama alat": unit["equipment_name"],
            "Kategori": unit["category"],
            "Status": equipment_unit_status(
                unit["id"], bool(unit["is_active"]), today
            ),
            "Tarif / hari": rupiah(unit["daily_rate"]),
        }
        for unit in units
    ]


def load_stock_summary(today: date) -> list[dict[str, object]]:
    with connect_db() as connection:
        equipment = connection.execute(
            """
            SELECT e.id, e.equipment_name, e.stock, c.name AS category
            FROM equipment e
            JOIN categories c ON c.id = e.category_id
            ORDER BY c.name, e.equipment_name
            """
        ).fetchall()
    summary = []
    for item in equipment:
        available = get_available_stock(item["id"], today, today)
        summary.append(
            {
                "Nama alat": item["equipment_name"],
                "Kategori": item["category"],
                "Stok total": item["stock"],
                "Sedang disewa": item["stock"] - available,
                "Sisa tersedia": available,
            }
        )
    return summary


def filter_stock_summary(
    stock_summary: list[dict[str, object]], search: str
) -> list[dict[str, object]]:
    query = search.strip().casefold()
    return [
        item
        for item in stock_summary
        if not query
        or query
        in f"{item['Nama alat']} {item['Kategori']}".casefold()
    ]


def filter_equipment_rows(
    equipment: list[DatabaseRow], search: str
) -> list[DatabaseRow]:
    query = search.strip().casefold()
    return [
        row
        for row in equipment
        if not query
        or query
        in f"{row['code']} {row['equipment_name']} {row['category_name']}".casefold()
    ]


def rupiah(amount: int) -> str:
    return f"Rp{amount:,}".replace(",", ".")


def format_date(value: str | None) -> str:
    if not value:
        return "—"
    return date.fromisoformat(value).strftime("%d-%m-%Y")


def transaction_status(row: DatabaseRow) -> str:
    if row["status"] == "Dibatalkan":
        return "Dibatalkan"
    if row["status"] == "Selesai":
        return "Dikembalikan"
    today = date.today()
    rent_date = date.fromisoformat(row["rent_date"])
    due_date = date.fromisoformat(row["due_date"])
    if rent_date > today:
        return "Akan datang"
    if due_date < today:
        return "Terlambat"
    return "Sedang disewa"


def style_status_columns(
    rows: list[dict[str, object]], columns: list[str]
) -> Styler:
    frame = pd.DataFrame(rows)
    styled = frame.style
    for column in columns:
        styled = styled.apply(
            lambda statuses: statuses.map(TRANSACTION_STATUS_STYLES).fillna(""),
            subset=[column],
        )
    return styled


def load_transactions() -> list[DatabaseRow]:
    with connect_db() as connection:
        payment_methods_aggregation = (
            "STRING_AGG(method, ', ' ORDER BY first_id)"
            if isinstance(connection, PostgresConnection)
            else "GROUP_CONCAT(method, ', ')"
        )
        return connection.execute(
            f"""
            SELECT t.*,
                   COALESCE((
                       SELECT SUM(p.amount) FROM rental_payments p
                       WHERE p.transaction_id = t.id AND p.kind = 'Pembayaran'
                   ), 0) AS payment_total,
                   COALESCE((
                       SELECT SUM(p.amount) FROM rental_payments p
                       WHERE p.transaction_id = t.id AND p.kind = 'Uang jaminan'
                   ), 0) AS deposit_received,
                   COALESCE((
                       SELECT SUM(p.amount) FROM rental_payments p
                       WHERE p.transaction_id = t.id
                         AND p.kind = 'Pengembalian jaminan'
                   ), 0) AS deposit_refunded,
                   COALESCE((
                       SELECT {payment_methods_aggregation}
                       FROM (
                           SELECT p.method AS method, MIN(p.id) AS first_id
                           FROM rental_payments p
                           WHERE p.transaction_id = t.id
                             AND p.kind = 'Pembayaran'
                           GROUP BY p.method
                           ORDER BY first_id
                       ) AS methods
                   ), '') AS payment_methods
            FROM rental_transactions t
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()


def cancel_transaction(
    transaction_id: int, note: str, actor_role: str | None = None
) -> None:
    require_kepala_role(actor_role)
    cancellation_note = note.strip()
    if not cancellation_note:
        raise ValueError("Alasan pembatalan wajib diisi.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        transaction = connection.execute(
            "SELECT status, rent_date FROM rental_transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if transaction is None:
            raise ValueError("Transaksi tidak ditemukan.")
        if transaction["status"] == "Dibatalkan":
            raise ValueError("Transaksi ini sudah dibatalkan.")
        if transaction["status"] == "Selesai":
            raise ValueError("Transaksi yang sudah selesai tidak dapat dibatalkan.")
        if date.fromisoformat(transaction["rent_date"]) <= date.today():
            raise ValueError(
                "Transaksi hanya dapat dibatalkan sebelum tanggal sewa dimulai."
            )
        connection.execute(
            """
            UPDATE rental_transactions
            SET status = 'Dibatalkan', cancelled_at = ?, cancellation_note = ?,
                cancelled_by = ?
            WHERE id = ?
            """,
            (
                datetime.now().isoformat(timespec="seconds"),
                cancellation_note,
                current_username() or actor_role or "Tidak diketahui",
                transaction_id,
            ),
        )
        record_audit(
            connection,
            "batalkan transaksi",
            "rental",
            transaction_id,
            cancellation_note,
        )


def load_transaction_details(transaction_id: int) -> list[DatabaseRow]:
    with connect_db() as connection:
        unit_codes_aggregation = (
            "STRING_AGG(u.unit_code, ', ' ORDER BY u.unit_number)"
            if isinstance(connection, PostgresConnection)
            else "GROUP_CONCAT(u.unit_code, ', ')"
        )
        return connection.execute(
            f"""
            SELECT e.code, e.equipment_name,
                   d.quantity, d.daily_rate, d.subtotal,
                   c.name AS category,
                   {unit_codes_aggregation} AS unit_codes
            FROM rental_details d
            JOIN equipment e ON e.id = d.equipment_id
            JOIN categories c ON c.id = e.category_id
            LEFT JOIN rental_unit_details ru ON ru.transaction_id = d.transaction_id
            LEFT JOIN equipment_units u
                ON u.id = ru.equipment_unit_id AND u.equipment_id = e.id
            WHERE d.transaction_id = ?
            GROUP BY d.id
            ORDER BY c.name, e.equipment_name
            """,
            (transaction_id,),
        ).fetchall()


def add_page_style() -> None:
    st.markdown(
        """
        <style>
        :root {
            --forest: #1b765e;
            --forest-light: #2a9274;
            --moss: #e4f3ed;
            --amber: #e6a84b;
            --ink: #26332e;
            --muted: #68766f;
            --paper: #ffffff;
            --line: #dfe7e2;
        }
        .stApp {
            background: #f3f5f4;
            color: var(--ink);
        }
        [data-testid="stHeader"] { background: transparent; }
        [data-testid="stSidebar"] {
            background: #176b56;
            border-right: 1px solid rgba(0, 0, 0, .08);
        }
        [data-testid="stSidebar"] * { color: #f3f5ef; }
        [data-testid="stSidebar"] [data-testid="stForm"] label,
        [data-testid="stSidebar"] [data-testid="stForm"] label *,
        [data-testid="stSidebar"] [data-testid="stForm"] input,
        [data-testid="stSidebar"] [data-testid="stForm"] textarea {
            color: var(--ink) !important;
        }
        [data-testid="stSidebar"] [data-testid="stForm"] input::placeholder,
        [data-testid="stSidebar"] [data-testid="stForm"] textarea::placeholder {
            color: var(--muted) !important;
        }
        [data-testid="stSidebar"] [data-testid="stForm"] button {
            color: var(--forest) !important;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] * {
            color: var(--ink) !important;
        }
        [data-testid="stSidebar"] [data-testid="stForm"] button:disabled {
            border-color: #c3d0c8 !important;
            background: #e8eeea !important;
            opacity: 1 !important;
        }
        [data-testid="stSidebar"] [data-testid="stAlert"],
        [data-testid="stSidebar"] [data-testid="stAlert"] * {
            color: var(--ink) !important;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
            color: rgba(243, 245, 239, .7);
        }
        [data-testid="stSidebar"] [data-testid="stButton"] > button {
            justify-content: flex-start;
            min-height: 2.8rem;
            padding: .68rem .8rem;
            border: 1px solid transparent;
            border-radius: 11px;
            background: transparent;
            color: #f3f5ef;
            text-align: left;
            transition: background .18s ease, border-color .18s ease;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] > button:hover {
            background: rgba(255, 255, 255, .09);
            transform: none;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] > button[kind="primary"] {
            border-color: rgba(255, 255, 255, .3);
            background: #edf4f0;
            box-shadow: none;
            color: #1b765e !important;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] > button[kind="primary"] * {
            color: #1b765e !important;
        }
        .block-container { padding-top: 1.15rem; padding-bottom: 2rem; }
        .st-key-app_surface {
            min-height: calc(100vh - 3.2rem);
            padding: .45rem .7rem 1rem;
            background: transparent;
        }
        h1, h2, h3 { color: var(--forest); letter-spacing: -.025em; }
        h1 { font-weight: 750; }
        [data-testid="stCaptionContainer"] { color: var(--muted); }
        .page-heading {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 1rem;
            margin: .1rem 0 1.15rem;
            padding: 0 0 .2rem .9rem;
            border-left: 4px solid #42b889;
        }
        .page-title {
            margin: 0;
            color: #1c624f;
            font-size: clamp(1.55rem, 2.5vw, 2rem);
            font-weight: 800;
            letter-spacing: -.025em;
        }
        .page-subtitle { margin: .3rem 0 0; color: var(--muted); font-size: .9rem; }
        .page-date {
            flex: 0 0 auto;
            padding: .55rem .85rem;
            border: 1px solid #d5eae1;
            border-radius: 8px;
            color: var(--forest);
            background: rgba(255, 255, 255, .82);
            font-size: .8rem;
            font-weight: 650;
        }
        [class*="st-key-page_panel_"] {
            margin: .25rem 0 1rem;
            padding: 1rem 1.1rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: var(--paper);
            box-shadow: 0 1px 3px rgba(31, 50, 42, .035);
        }
        [class*="st-key-page_panel_"] [data-testid="stForm"] {
            margin: .5rem 0;
            background: #f7fcf9;
        }
        .section-heading {
            margin: 0 0 .25rem;
            color: var(--forest);
            font-size: 1.05rem;
            font-weight: 750;
        }
        .section-description { margin: 0 0 .8rem; color: var(--muted); font-size: .82rem; }
        .brand-card {
            overflow: hidden;
            margin: .1rem 0 1.45rem;
            padding: 1rem .9rem .8rem;
            border: 1px solid rgba(255, 255, 255, .13);
            border-radius: 12px;
            background: rgba(255, 255, 255, .06);
            text-align: center;
        }
        .brand-logo-wrap {
            display: grid;
            place-items: center;
            min-height: 76px;
            padding: .8rem;
            border-radius: 12px;
            background: #fff;
        }
        .brand-logo {
            display: block;
            width: min(100%, 210px);
            height: auto;
        }
        .brand-caption {
            margin: .7rem 0 0;
            color: rgba(243, 245, 239, .72);
            font-size: .69rem;
            font-weight: 700;
            letter-spacing: .11em;
        }
        .dashboard-heading {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 1rem;
            margin: .25rem 0 1rem;
        }
        .dashboard-title {
            margin: 0;
            color: #1c624f;
            font-size: clamp(1.55rem, 2.5vw, 2rem);
            font-weight: 800;
            letter-spacing: -.04em;
        }
        .dashboard-subtitle {
            margin: .3rem 0 0;
            color: var(--muted);
            font-size: .9rem;
        }
        .dashboard-date {
            flex: 0 0 auto;
            padding: .55rem .85rem;
            border: 1px solid var(--line);
            border-radius: 10px;
            color: var(--forest);
            background: rgba(255, 255, 255, .72);
            font-size: .8rem;
            font-weight: 650;
        }
        [class*="st-key-gear_card_"] {
            min-height: 140px;
            padding: 1rem 1rem .75rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: #fff;
            box-shadow: 0 1px 3px rgba(31, 50, 42, .04);
        }
        [class*="st-key-dashboard_panel_"] {
            min-height: 265px;
            padding: .95rem 1rem .75rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: #fff;
            box-shadow: 0 1px 3px rgba(31, 50, 42, .04);
        }
        .team-members {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 1rem;
        }
        .team-member {
            display: grid;
            grid-template-columns: 2.25rem minmax(0, 1fr);
            align-items: center;
            gap: .75rem;
            min-height: 4.5rem;
            padding: .75rem .85rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: #fff;
        }
        .team-member-number {
            display: grid;
            place-items: center;
            width: 2.25rem;
            height: 2.25rem;
            border-radius: 50%;
            background: #e4f3ed;
            color: var(--forest);
            font-size: .75rem;
            font-weight: 800;
        }
        .team-member-name {
            color: #285346;
            font-size: .9rem;
            font-weight: 700;
            line-height: 1.35;
        }
        .team-academic-value {
            color: #285346;
            font-weight: 700;
            overflow-wrap: anywhere;
        }
        .team-member-id {
            margin-top: .2rem;
            color: #58756b;
            font-size: .78rem;
        }
        .team-academic-details {
            display: grid;
            grid-template-columns: 1.5fr 1fr;
            gap: .65rem;
        }
        .team-academic-detail {
            padding: .75rem .85rem;
            border: 1px solid var(--line);
            border-left: 3px solid #42b889;
            border-radius: 10px;
            background: #f7fcf9;
        }
        .team-academic-label {
            margin-bottom: .2rem;
            color: var(--muted);
            font-size: .7rem;
            font-weight: 750;
            letter-spacing: .08em;
            text-transform: uppercase;
        }
        .gear-category {
            color: #35896d;
            font-size: .7rem;
            font-weight: 750;
            letter-spacing: .1em;
            text-transform: uppercase;
        }
        .gear-name {
            margin: .3rem 0 .15rem;
            color: #285346;
            font-size: 1rem;
            font-weight: 750;
        }
        .gear-meta { color: var(--muted); font-size: .78rem; }
        .section-kicker {
            margin: .5rem 0 .6rem;
            color: #58756b;
            font-size: .73rem;
            font-weight: 750;
            letter-spacing: .1em;
            text-transform: uppercase;
        }
        div[data-testid="stMetric"] {
            min-height: 102px;
            padding: 1rem 1.1rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: var(--paper);
            box-shadow: 0 1px 3px rgba(31, 50, 42, .04);
        }
        div[data-testid="stMetricLabel"] { color: var(--muted); font-weight: 600; }
        div[data-testid="stMetricValue"] { color: var(--forest); font-weight: 800; }
        [data-testid="stDataFrame"], [data-testid="stTable"] {
            overflow: hidden;
            border: 1px solid var(--line);
            border-radius: 9px;
            background: var(--paper);
        }
        [data-testid="stForm"] {
            padding: 1rem;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: #fff;
        }
        [data-testid="stTextInput"] input,
        [data-testid="stTextArea"] textarea,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        [data-testid="stMultiSelect"] [data-baseweb="select"] > div {
            border-color: #d9e8e1;
            border-radius: 10px;
            background: #fff;
        }
        [data-testid="stTextInput"] input:focus,
        [data-testid="stTextArea"] textarea:focus,
        [data-testid="stNumberInput"] input:focus {
            border-color: #35a980;
            box-shadow: 0 0 0 1px #35a980;
        }
        [data-testid="stTabs"] [role="tablist"] {
            gap: .35rem;
            padding: .35rem;
            border: 1px solid #d5e8df;
            border-radius: 10px;
            background: #edf2ef;
        }
        [data-testid="stTabs"] button[role="tab"] {
            min-height: 2.5rem;
            padding: .45rem .9rem;
            border-radius: 7px;
        }
        [data-testid="stTabs"] button[aria-selected="true"] {
            color: #1b765e;
            background: #fff;
            box-shadow: none;
        }
        [data-testid="stExpander"] {
            overflow: hidden;
            border: 1px solid #e0ece6;
            border-radius: 9px;
            background: #fff;
        }
        .stButton > button, .stDownloadButton > button,
        [data-testid="stFormSubmitButton"] > button {
            border-radius: 8px;
            font-weight: 650;
        }
        [data-testid="stFormSubmitButton"] > button[kind="primary"],
        .stButton > button[kind="primary"] {
            border-color: #1b765e;
            background: #1b765e;
            color: white;
        }
        .stButton > button:focus-visible,
        .stDownloadButton > button:focus-visible,
        [data-testid="stFormSubmitButton"] > button:focus-visible {
            outline: 3px solid #f0bf67;
            outline-offset: 2px;
        }
        [data-testid="stTabs"] button[role="tab"] { font-weight: 650; }
        [data-testid="stTabs"] button[aria-selected="true"] { color: var(--forest); }
        @media (max-width: 700px) {
            .block-container { padding-top: 1.25rem; }
            .dashboard-heading { align-items: flex-start; }
            .page-heading { align-items: flex-start; }
            .dashboard-date { font-size: .7rem; }
            .page-date { font-size: .7rem; }
            [class*="st-key-dashboard_panel_"] { min-height: unset; }
            .st-key-app_surface { padding: .35rem 0 .75rem; }
            [class*="st-key-page_panel_"] { padding: .85rem .75rem; border-radius: 10px; }
            .team-members, .team-academic-details { grid-template-columns: 1fr; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_heading(title: str, subtitle: str) -> None:
    today = date.today()
    st.markdown(
        f"""
        <div class="page-heading">
            <div>
                <h1 class="page-title">{title}</h1>
                <p class="page-subtitle">{subtitle}</p>
            </div>
            <div class="page-date">{today.strftime("%d-%m-%Y")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_dashboard() -> None:
    if is_owner():
        render_owner_dashboard()
    elif current_role() in {"Petugas", "Kepala"}:
        render_dashboard_content()
    else:
        st.error("Silakan masuk dengan akun yang aktif.")


def previous_month_period(start: date, end: date) -> tuple[date, date]:
    if start.day != 1 or end < start:
        raise ValueError("Periode harus dimulai pada tanggal pertama bulan.")
    this_month_end = (
        (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        - timedelta(days=1)
    )
    if end > this_month_end:
        raise ValueError("Tanggal akhir periode berada di luar bulan terpilih.")

    previous_month_end = start - timedelta(days=1)
    previous_month_start = previous_month_end.replace(day=1)
    is_full_month = end == this_month_end
    comparison_end = (
        previous_month_end
        if is_full_month
        else previous_month_start.replace(
            day=min(end.day, previous_month_end.day)
        )
    )
    return previous_month_start, comparison_end


def active_period_transactions(
    transactions: list[DatabaseRow], start: date, end: date
) -> list[DatabaseRow]:
    return [
        row
        for row in filter_transactions_by_period(transactions, start, end)
        if row["status"] != "Dibatalkan"
    ]


def summarize_rentals(detail_rows: list[DatabaseRow]) -> dict[str, int]:
    return {
        "count": len({int(row["transaction_id"]) for row in detail_rows}),
        "rental_value": sum(int(row["subtotal"]) for row in detail_rows),
    }


def owner_report_csv(detail_rows: list[DatabaseRow]) -> str:
    columns = (
        "Kode transaksi",
        "Tanggal sewa",
        "Tanggal kembali",
        "Penyewa simulasi",
        "Kode alat",
        "Nama alat",
        "Kategori",
        "Jumlah unit",
        "Subtotal nonbatal (Rp)",
        "Status",
    )
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    for row in detail_rows:
        writer.writerow(
            {
                "Kode transaksi": row["code"],
                "Tanggal sewa": row["rent_date"],
                "Tanggal kembali": row["due_date"],
                "Penyewa simulasi": row["customer_name"],
                "Kode alat": row["equipment_code"],
                "Nama alat": row["equipment_name"],
                "Kategori": row["category"],
                "Jumlah unit": int(row["quantity"]),
                "Subtotal nonbatal (Rp)": int(row["subtotal"]),
                "Status": transaction_status(row),
            }
        )
    return buffer.getvalue()


def load_owner_detail_rows(transaction_ids: list[int]) -> list[DatabaseRow]:
    if not transaction_ids:
        return []
    placeholders = ", ".join("?" for _ in transaction_ids)
    with connect_db() as connection:
        return connection.execute(
            f"""
            SELECT t.id AS transaction_id, t.code, t.customer_name,
                   t.rent_date, t.due_date, t.status,
                   e.code AS equipment_code, e.equipment_name,
                   c.name AS category, d.quantity, d.subtotal
            FROM rental_details d
            JOIN rental_transactions t ON t.id = d.transaction_id
            JOIN equipment e ON e.id = d.equipment_id
            JOIN categories c ON c.id = e.category_id
            WHERE d.transaction_id IN ({placeholders})
            ORDER BY t.rent_date, t.code, e.equipment_name
            """,
            tuple(transaction_ids),
        ).fetchall()


def rank_equipment(detail_rows: list[DatabaseRow]) -> list[dict[str, object]]:
    totals: dict[str, dict[str, object]] = {}
    for row in detail_rows:
        equipment_code = row["equipment_code"]
        item = totals.setdefault(
            equipment_code,
            {
                "code": equipment_code,
                "equipment_name": row["equipment_name"],
                "category": row["category"],
                "rented_units": 0,
                "rental_value": 0,
            },
        )
        item["rented_units"] = int(item["rented_units"]) + int(row["quantity"])
        item["rental_value"] = int(item["rental_value"]) + int(row["subtotal"])
    return sorted(
        totals.values(),
        key=lambda item: (
            -int(item["rented_units"]),
            -int(item["rental_value"]),
            str(item["equipment_name"]),
        ),
    )[:10]


def load_owner_dashboard_data(
    start: date,
    end: date,
    today: date | None = None,
    actor_role: str | None = None,
) -> dict[str, object]:
    require_owner_role(actor_role)
    comparison_start, comparison_end = previous_month_period(start, end)
    today = today or date.today()
    all_transactions = load_transactions()
    period_transactions = active_period_transactions(all_transactions, start, end)
    comparison_transactions = active_period_transactions(
        all_transactions, comparison_start, comparison_end
    )
    period_ids = [int(row["id"]) for row in period_transactions]
    comparison_ids = [int(row["id"]) for row in comparison_transactions]
    period_detail_rows = load_owner_detail_rows(period_ids)
    comparison_detail_rows = load_owner_detail_rows(comparison_ids)
    ranking = rank_equipment(period_detail_rows)

    active_today = [
        row
        for row in all_transactions
        if row["status"] not in {"Dibatalkan", "Selesai"}
    ]
    overdue = [
        row
        for row in active_today
        if date.fromisoformat(row["due_date"]) < today
    ]
    stock_summary = load_stock_summary(today)
    with connect_db() as connection:
        unit_count = int(
            connection.execute(
                "SELECT COALESCE(SUM(stock), 0) FROM equipment"
            ).fetchone()[0]
        )

    return {
        "comparison_start": comparison_start,
        "comparison_end": comparison_end,
        "period_transactions": period_transactions,
        "comparison_transactions": comparison_transactions,
        "period_detail_rows": period_detail_rows,
        "comparison_detail_rows": comparison_detail_rows,
        "period_summary": summarize_rentals(period_detail_rows),
        "comparison_summary": summarize_rentals(comparison_detail_rows),
        "ranking": ranking,
        "overdue": overdue,
        "available_units": sum(int(item["Sisa tersedia"]) for item in stock_summary),
        "unit_count": unit_count,
    }


def comparison_delta(current: int, previous: int, unit: str) -> str:
    if previous == 0:
        return "Tidak ada data pembanding"
    difference = current - previous
    if difference == 0:
        return f"Tidak berubah dibanding {unit}"
    sign = "+" if difference > 0 else "-"
    return f"{sign}{abs(difference):,} {unit}".replace(",", ".")


def render_owner_dashboard() -> None:
    if not is_owner():
        st.error("Dasbor ini hanya dapat diakses oleh Owner.")
        return
    render_page_heading(
        "Dasbor Owner",
        "Pantau nilai penyewaan, perlengkapan, dan tindak lanjut operasional.",
    )
    today = date.today()
    month_starts = [
        (today.replace(day=1) - timedelta(days=day)).replace(day=1)
        for day in range(0, 730, 28)
    ]
    months = sorted(set(month_starts), reverse=True)
    period_mode = st.radio(
        "Jenis periode",
        ("Sampai tanggal setara", "Bulan penuh"),
        horizontal=True,
    )
    selected_month = st.selectbox(
        "Bulan laporan",
        months,
        index=0,
        format_func=lambda value: f"{MONTH_NAMES_ID[value.month - 1]} {value.year}",
    )
    month_end = (
        (selected_month.replace(day=28) + timedelta(days=4)).replace(day=1)
        - timedelta(days=1)
    )
    period_start = selected_month
    period_end = (
        month_end
        if period_mode == "Bulan penuh"
        else selected_month.replace(day=min(today.day, month_end.day))
    )
    report = load_owner_dashboard_data(
        period_start, period_end, today, actor_role=current_role()
    )
    comparison_start = report["comparison_start"]
    comparison_end = report["comparison_end"]
    period_summary = report["period_summary"]
    comparison_summary = report["comparison_summary"]
    current_count = int(period_summary["count"])
    previous_count = int(comparison_summary["count"])
    current_value = int(period_summary["rental_value"])
    previous_value = int(comparison_summary["rental_value"])

    st.caption(
        f"Periode terpilih: {format_date(period_start.isoformat())}–"
        f"{format_date(period_end.isoformat())}. Pembanding setara: "
        f"{format_date(comparison_start.isoformat())}–"
        f"{format_date(comparison_end.isoformat())}."
    )
    if not current_count:
        st.info("Tidak ada transaksi aktif pada periode terpilih.")
    if not previous_count:
        st.info(
            "Tidak ada transaksi aktif pada periode pembanding. "
            "Persentase perubahan tidak dihitung."
        )

    metrics = st.columns(4)
    metrics[0].metric(
        "Penyewaan tidak batal · periode",
        f"{current_count} transaksi",
        comparison_delta(current_count, previous_count, "transaksi"),
        help="Transaksi selesai dan berjalan dihitung; transaksi batal dikecualikan.",
    )
    value_difference = current_value - previous_value
    value_delta = (
        "Tidak ada data pembanding"
        if previous_value == 0
        else (
            "Tidak berubah dibanding periode setara"
            if value_difference == 0
            else (
                f"{'+' if value_difference > 0 else '-'}"
                f"{rupiah(abs(value_difference))} dibanding periode setara"
            )
        )
    )
    metrics[1].metric(
        "Nilai sewa tidak batal · periode",
        rupiah(current_value),
        value_delta,
        help="Jumlah subtotal rincian transaksi bukan batal berdasarkan tanggal sewa.",
    )
    metrics[2].metric(
        "Terlambat · kondisi saat ini",
        f"{len(report['overdue'])} transaksi",
    )
    metrics[3].metric(
        "Unit tersedia · kondisi saat ini",
        f"{report['available_units']} dari {report['unit_count']} unit",
    )

    st.subheader("Perbandingan nilai sewa")
    chart = pd.DataFrame(
        {
            "Nilai sewa (Rp)": [previous_value, current_value],
        },
        index=["Pembanding setara", "Periode terpilih"],
    )
    st.bar_chart(chart, y_label="Nilai sewa (Rupiah)")
    st.caption(
        "Sumbu batang dimulai dari nol. Nilai berasal dari transaksi bukan batal "
        "pada rekap periode yang sama dengan kartu dan CSV."
    )

    ranking = report["ranking"]
    st.subheader("Peringkat alat paling sering disewa")
    if ranking:
        st.dataframe(
            [
                {
                    "Peringkat": index,
                    "Kode alat": row["code"],
                    "Nama alat": row["equipment_name"],
                    "Kategori": row["category"],
                    "Unit disewakan": int(row["rented_units"]),
                    "Nilai sewa (Rp)": int(row["rental_value"]),
                }
                for index, row in enumerate(ranking, start=1)
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Tindak lanjut: cek ketersediaan dan kondisi fisik alat yang paling "
            "sering disewa sebelum menerima pesanan berikutnya."
        )
    else:
        st.info("Belum ada alat yang disewa pada periode ini.")

    st.subheader("Prioritas operasional saat ini")
    overdue_rows = sorted(
        report["overdue"],
        key=lambda row: (row["due_date"], row["code"]),
    )
    if overdue_rows:
        st.dataframe(
            [
                {
                    "Kode transaksi": row["code"],
                    "Penyewa simulasi": row["customer_name"],
                    "Jatuh tempo": format_date(row["due_date"]),
                    "Hari terlambat": (today - date.fromisoformat(row["due_date"])).days,
                    "Tindakan": "Hubungi penyewa dan jadwalkan pengembalian",
                }
                for row in overdue_rows[:10]
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.success("Tidak ada penyewaan terlambat yang perlu ditindaklanjuti.")

    st.download_button(
        "Unduh rekap periode CSV",
        data=owner_report_csv(report["period_detail_rows"]),
        file_name=f"rekap_owner_{period_start:%Y%m}.csv",
        mime="text/csv",
    )
    st.caption(
        "CSV berisi rincian transaksi bukan batal periode terpilih; transaksi batal tidak "
        "masuk perhitungan nilai sewa."
    )

    with st.expander("Empat pertanyaan uji dasbor"):
        st.markdown(
            """
            - **Siapa dan keputusan apa?** Owner menentukan tindak lanjut armada
              alat dan penyewaan yang terlambat.
            - **Apa rumus dan sumber KPI?** Jumlah transaksi berbeda dan jumlah
              subtotal rincian nonbatal, bersumber dari `rental_transactions`
              dan `rental_details`; transaksi batal dikecualikan.
            - **Kapan periodenya?** Bulan penuh dibanding bulan penuh, atau
              tanggal awal bulan sampai tanggal setara dibanding bulan
              sebelumnya sampai tanggal yang sama.
            - **Lalu apa?** Prioritaskan penyewaan terlambat dan alat dengan
              frekuensi sewa tertinggi; periksa hasilnya pada laporan operasional.
            """
        )
    render_permission_matrix()


def render_permission_matrix() -> None:
    st.subheader("Tentukan izin per tindakan")
    st.caption("Ringkasan akses untuk akun Petugas, Kepala, dan Owner.")
    st.dataframe(
        [
            {
                "Tindakan": "Lihat barang, riwayat, dan dasbor operasional",
                "Petugas": "Boleh",
                "Kepala": "Boleh",
                "Owner": "Tidak",
            },
            {
                "Tindakan": "Catat nota masuk atau keluar",
                "Petugas": "Boleh",
                "Kepala": "Boleh",
                "Owner": "Tidak",
            },
            {
                "Tindakan": "Ubah data barang atau batalkan nota",
                "Petugas": "Tidak",
                "Kepala": "Boleh",
                "Owner": "Tidak",
            },
            {
                "Tindakan": "Kelola akun Petugas dan Owner",
                "Petugas": "Tidak",
                "Kepala": "Boleh",
                "Owner": "Tidak",
            },
            {
                "Tindakan": "Buka Dasbor Owner",
                "Petugas": "Tidak",
                "Kepala": "Tidak",
                "Owner": "Boleh",
            },
            {
                "Tindakan": "Ganti sandi sendiri",
                "Petugas": "Boleh",
                "Kepala": "Boleh",
                "Owner": "Boleh",
            },
        ],
        hide_index=True,
        width="stretch",
    )
    st.info(
        "Owner tidak mewarisi izin Kepala: aksesnya baca-saja untuk data bisnis."
    )


def render_dashboard_content() -> None:
    today = date.today()
    render_page_heading(
        "Ringkasan",
        "Pantau aktivitas dan perlengkapan INHARA CAMP.",
    )
    period_start_col, period_end_col = st.columns(2)
    with period_start_col:
        period_start = st.date_input(
            "Dari tanggal sewa",
            value=today.replace(day=1),
            key="dashboard_period_start",
        )
    with period_end_col:
        period_end = st.date_input(
            "Sampai tanggal sewa",
            value=today,
            key="dashboard_period_end",
        )
    if period_start > period_end:
        st.error("Tanggal awal periode tidak boleh melewati tanggal akhir.")
        return
    with connect_db() as connection:
        units_count = connection.execute(
            "SELECT COALESCE(SUM(stock), 0) FROM equipment"
        ).fetchone()[0]

    transactions = filter_transactions_by_period(
        load_transactions(), period_start, period_end
    )
    upcoming = [row for row in transactions if transaction_status(row) == "Akan datang"]
    active = [row for row in transactions if transaction_status(row) == "Sedang disewa"]
    overdue = [row for row in transactions if transaction_status(row) == "Terlambat"]
    stock_summary = load_stock_summary(today)
    available_count = sum(int(item["Sisa tersedia"]) for item in stock_summary)

    metrics = st.columns(4)
    metrics[0].metric("Akan datang", len(upcoming))
    metrics[1].metric("Sedang disewa", len(active))
    metrics[2].metric("Terlambat", len(overdue))
    metrics[3].metric("Unit tersedia", available_count, f"dari {units_count} unit")

    if overdue:
        st.warning(f"Ada {len(overdue)} transaksi yang terlambat dikembalikan.")

    st.subheader("Penyewaan terkini")
    rows = [
        {
            "Kode": row["code"],
            "Penyewa": row["customer_name"],
            "Periode": (
                f"{format_date(row['rent_date'])} — {format_date(row['due_date'])}"
            ),
            "Status": transaction_status(row),
            "Nominal dibayar": rupiah(row["payment_total"]),
            "Status pembayaran": payment_status(
                row["payment_total"], row["total"], row["fine"]
            ),
        }
        for row in transactions[:5]
    ]
    if rows:
        st.dataframe(
            style_status_columns(rows, ["Status", "Status pembayaran"]),
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Belum ada transaksi penyewaan.")

    st.subheader("Ketersediaan alat hari ini")
    if stock_summary:
        stock_search = st.text_input(
            "Cari perlengkapan",
            placeholder="Nama alat atau kategori",
            key="dashboard_stock_search",
        )
        filtered_stock = filter_stock_summary(stock_summary, stock_search)
        if filtered_stock:
            st.dataframe(
                [
                    {
                        "Perlengkapan": item["Nama alat"],
                        "Kategori": item["Kategori"],
                        "Tersedia": f'{item["Sisa tersedia"]} / {item["Stok total"]}',
                    }
                    for item in filtered_stock
                ],
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("Tidak ada perlengkapan yang cocok dengan pencarian.")
    else:
        st.info("Belum ada data alat. Tambahkan perlengkapan pada menu Data alat.")
    render_permission_matrix()


def render_project_identity() -> None:
    with st.expander("Tentang aplikasi & tim pengembang"):
        st.markdown(
            """
            <div class="section-heading">Tim Pengembang</div>
            <p class="section-description">Identitas akademik aplikasi INHARA CAMP.</p>
            <div class="team-members">
                <div class="team-member">
                    <span class="team-member-number">01</span>
                    <div>
                        <div class="team-member-name">Iki Hanogi</div>
                        <div class="team-member-id">NIM 4.52.24.3.13</div>
                    </div>
                </div>
                <div class="team-member">
                    <span class="team-member-number">02</span>
                    <div>
                        <div class="team-member-name">Muhammad Aufa Hanif</div>
                        <div class="team-member-id">NIM 4.52.24.3.17</div>
                    </div>
                </div>
                <div class="team-member">
                    <span class="team-member-number">03</span>
                    <div>
                        <div class="team-member-name">Nadia Khairunnisa</div>
                        <div class="team-member-id">NIM 4.52.24.3.18</div>
                    </div>
                </div>
                <div class="team-member">
                    <span class="team-member-number">04</span>
                    <div>
                        <div class="team-member-name">Rangga Putra Winawan</div>
                        <div class="team-member-id">NIM 4.52.24.3.23</div>
                    </div>
                </div>
            </div>
            <div class="team-academic-details">
                <div class="team-academic-detail">
                    <div class="team-academic-label">Mata Kuliah</div>
                    <div class="team-academic-value">
                        BT-3D Pemograman Bisnis &amp; Perancangan Sistem Administrasi
                    </div>
                </div>
                <div class="team-academic-detail">
                    <div class="team-academic-label">Dosen Pengampu</div>
                    <div class="team-academic-value">
                        Dwi Budi Santoso, S.Kom., M.Kom.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_categories() -> None:
    if not require_kepala_access():
        return
    st.markdown('<div class="section-heading">Kategori alat</div>', unsafe_allow_html=True)
    st.markdown('<p class="section-description">Kelompokkan perlengkapan camping agar inventaris lebih rapi.</p>', unsafe_allow_html=True)
    def load_categories() -> list[DatabaseRow]:
        with connect_db() as connection:
            return connection.execute(
                "SELECT * FROM categories ORDER BY name"
            ).fetchall()

    categories = load_categories()

    with st.expander("Tambah kategori", expanded=not categories):
        with st.form("add_category", clear_on_submit=True):
            name = st.text_input("Nama kategori")
            description = st.text_input("Keterangan")
            submitted = st.form_submit_button("Simpan kategori", type="primary")
        if submitted:
            if not name.strip():
                st.error("Nama kategori wajib diisi.")
            else:
                try:
                    with connect_db() as connection:
                        category_code = next_business_code(
                            connection, "categories", "KAT"
                        )
                        category_id = business_id_from_code(category_code, "KAT")
                        connection.execute(
                            """
                            INSERT INTO categories (id, code, name, description)
                            VALUES (?, ?, ?, ?)
                            """,
                            (
                                category_id,
                                category_code,
                                name.strip(),
                                description.strip(),
                            ),
                        )
                        record_audit(
                            connection,
                            "tambah kategori",
                            "category",
                            category_id,
                        )
                    categories = load_categories()
                    st.success("Kategori berhasil ditambahkan.")
                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    st.error("Nama kategori tersebut sudah digunakan.")

    if not categories:
        st.info("Belum ada kategori. Tambahkan kategori terlebih dahulu.")
        return

    labels = {row["id"]: f"{row['code']} — {row['name']}" for row in categories}
    selected_id = st.selectbox(
        "Pilih kategori untuk diubah atau dihapus",
        options=list(labels),
        format_func=lambda value: labels[value],
        key="category_to_edit",
    )
    selected = next(row for row in categories if row["id"] == selected_id)
    left, right = st.columns([3, 1])
    with left:
        with st.form("edit_category"):
            new_name = st.text_input(
                "Nama kategori",
                value=selected["name"],
                key=f"edit_category_name_{selected_id}",
            )
            new_description = st.text_input(
                "Keterangan",
                value=selected["description"],
                key=f"edit_category_description_{selected_id}",
            )
            save = st.form_submit_button("Simpan perubahan")
        if save:
            if not new_name.strip():
                st.error("Nama kategori wajib diisi.")
            else:
                try:
                    with connect_db() as connection:
                        cursor = connection.execute(
                            "UPDATE categories SET name = ?, description = ? WHERE id = ?",
                            (new_name.strip(), new_description.strip(), selected_id),
                        )
                        if cursor.rowcount == 1:
                            record_audit(
                                connection,
                                "ubah kategori",
                                "category",
                                selected_id,
                            )
                    if cursor.rowcount != 1:
                        st.error("Kategori tidak ditemukan, perubahan tidak disimpan.")
                    else:
                        categories = load_categories()
                        st.success("Kategori berhasil diperbarui.")
                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    st.error("Nama kategori tersebut sudah digunakan.")

    st.dataframe(
        [
            {
                "Kode": row["code"],
                "Nama kategori": row["name"],
                "Keterangan": row["description"] or "—",
            }
            for row in categories
        ],
        hide_index=True,
        width="stretch",
    )

    with right:
        st.write("")
        st.write("")
        confirm_delete = st.checkbox(
            "Yakin ingin menghapus kategori ini?",
            key=f"confirm_category_delete_{selected_id}",
        )
        if st.button("Hapus kategori", disabled=not confirm_delete):
            try:
                with connect_db() as connection:
                    connection.execute(
                        "DELETE FROM categories WHERE id = ?", (selected_id,)
                    )
                    record_audit(
                        connection,
                        "hapus kategori",
                        "category",
                        selected_id,
                    )
                st.success("Kategori berhasil dihapus.")
                st.rerun()
            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                st.error("Kategori tidak bisa dihapus selama masih memiliki alat.")


def render_equipment() -> None:
    if not require_kepala_access():
        return
    st.markdown('<div class="section-heading">Perlengkapan camping</div>', unsafe_allow_html=True)
    st.markdown(
        '<p class="section-description">Kelola data alat dan tarif. '
        'Penambahan stok dicatat melalui Barang masuk.</p>',
        unsafe_allow_html=True,
    )
    with connect_db() as connection:
        categories = connection.execute(
            "SELECT id, name FROM categories ORDER BY name"
        ).fetchall()
        equipment = connection.execute(
            """
            SELECT e.*, c.name AS category_name
            FROM equipment e JOIN categories c ON c.id = e.category_id
            ORDER BY c.name, e.equipment_name
            """
        ).fetchall()

    if not categories:
        st.info("Tambahkan kategori terlebih dahulu sebelum menambah alat.")
        return

    category_ids = [row["id"] for row in categories]
    category_names = {row["id"]: row["name"] for row in categories}
    with st.expander("Tambah alat", expanded=not equipment):
        with st.form("add_equipment", clear_on_submit=True):
            equipment_name = st.text_input("Nama alat")
            category_id = st.selectbox(
                "Kategori", category_ids, format_func=lambda value: category_names[value]
            )
            stock = st.number_input("Stok awal", min_value=0, step=1, value=1)
            daily_rate = st.number_input(
                "Tarif sewa per hari (Rp)", min_value=0, step=1000, value=0
            )
            submitted = st.form_submit_button("Simpan alat", type="primary")
        if submitted:
            if not equipment_name.strip():
                st.error("Nama alat wajib diisi.")
            else:
                try:
                    with connect_db() as connection:
                        equipment_code = next_business_code(
                            connection, "equipment", "ALT"
                        )
                        equipment_id = business_id_from_code(
                            equipment_code, "ALT"
                        )
                        connection.execute(
                            """
                            INSERT INTO equipment
                                (id, code, equipment_name, category_id, stock, daily_rate)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                equipment_id,
                                equipment_code,
                                equipment_name.strip(),
                                category_id,
                                stock,
                                daily_rate,
                            ),
                        )
                        sync_equipment_units(
                            connection, equipment_id, int(stock)
                        )
                        record_audit(
                            connection,
                            "tambah alat",
                            "equipment",
                            equipment_id,
                            equipment_name.strip(),
                        )
                    st.success("Alat berhasil ditambahkan.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    st.error("Alat gagal ditambahkan karena data tidak valid.")

    if not equipment:
        return

    equipment_search = st.text_input(
        "Cari alat",
        placeholder="Kode alat, nama, atau kategori",
        key="inventory_equipment_search",
    )
    matching_equipment = filter_equipment_rows(equipment, equipment_search)
    if not matching_equipment:
        st.info("Tidak ada alat yang cocok dengan pencarian.")
    else:
        st.dataframe(
            [
                {
                    "Kode": row["code"],
                    "Nama alat": row["equipment_name"],
                    "Kategori": row["category_name"],
                    "Stok": row["stock"],
                    "Tarif / hari": rupiah(row["daily_rate"]),
                }
                for row in matching_equipment
            ],
            hide_index=True,
            width="stretch",
        )
    with st.expander("Lihat status setiap unit"):
        st.dataframe(
            load_equipment_unit_rows(date.today()),
            hide_index=True,
            width="stretch",
        )

    labels = {
        row["id"]: f"{row['code']} — {row['equipment_name']}"
        for row in matching_equipment
    }
    if not labels:
        return
    equipment_selection_key = "equipment_to_edit"
    if st.session_state.get(equipment_selection_key) not in labels:
        st.session_state[equipment_selection_key] = next(iter(labels))
    selected_id = st.selectbox(
        "Pilih alat untuk diubah atau dihapus",
        options=list(labels),
        format_func=lambda value: labels[value],
        key=equipment_selection_key,
    )
    selected = next(
        row for row in matching_equipment if row["id"] == selected_id
    )
    left, right = st.columns([3, 1])
    with left:
        with st.form("edit_equipment"):
            new_equipment_name = st.text_input(
                "Nama alat",
                value=selected["equipment_name"],
                key=f"edit_equipment_name_{selected_id}",
            )
            new_category = st.selectbox(
                "Kategori",
                category_ids,
                index=category_ids.index(selected["category_id"]),
                format_func=lambda value: category_names[value],
                key=f"edit_equipment_category_{selected_id}",
            )
            new_rate = st.number_input(
                "Tarif sewa per hari (Rp)",
                min_value=0,
                step=1000,
                value=selected["daily_rate"],
                key=f"edit_equipment_rate_{selected_id}",
            )
            save = st.form_submit_button("Simpan perubahan")
        if save:
            if not new_equipment_name.strip():
                st.error("Nama alat wajib diisi.")
            else:
                try:
                    with connect_db() as connection:
                        connection.execute(
                            """
                            UPDATE equipment
                            SET equipment_name = ?, category_id = ?, daily_rate = ?
                            WHERE id = ?
                            """,
                            (
                                new_equipment_name.strip(),
                                new_category,
                                new_rate,
                                selected_id,
                            ),
                        )
                        record_audit(
                            connection,
                            "ubah alat",
                            "equipment",
                            selected_id,
                            new_equipment_name.strip(),
                        )
                    st.success("Data alat berhasil diperbarui.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    st.error("Data alat gagal diperbarui karena data tidak valid.")
    with right:
        st.write("")
        st.write("")
        confirm_delete = st.checkbox(
            "Yakin ingin menghapus alat ini?",
            key=f"confirm_equipment_delete_{selected_id}",
        )
        if st.button("Hapus alat", disabled=not confirm_delete):
            try:
                with connect_db() as connection:
                    connection.execute(
                        "DELETE FROM equipment WHERE id = ?", (selected_id,)
                    )
                    record_audit(
                        connection,
                        "hapus alat",
                        "equipment",
                        selected_id,
                    )
                st.success("Alat berhasil dihapus.")
                st.rerun()
            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                st.error("Alat tidak bisa dihapus karena sudah tercatat di transaksi.")


def render_stock_receipts() -> None:
    if current_role() not in {"Petugas", "Kepala"}:
        st.error("Pencatatan barang masuk hanya dapat diakses oleh Petugas atau Kepala.")
        return
    st.subheader("Catat barang masuk")
    with connect_db() as connection:
        equipment = connection.execute(
            "SELECT id, code, equipment_name, stock FROM equipment "
            "ORDER BY equipment_name"
        ).fetchall()
    equipment_by_id = {row["id"]: row for row in equipment}
    if not equipment:
        st.info("Tambahkan data alat terlebih dahulu sebelum mencatat barang masuk.")
        return

    with st.form("stock_receipt_form"):
        received_at = st.date_input("Tanggal barang masuk", value=date.today())
        note = st.text_input("Nomor nota atau catatan")
        selected_ids = st.multiselect(
            "Alat yang diterima",
            options=list(equipment_by_id),
            format_func=lambda equipment_id: (
                f"{equipment_by_id[equipment_id]['equipment_name']} "
                f"({equipment_by_id[equipment_id]['code']})"
            ),
        )
        quantities = {
            equipment_id: st.number_input(
                f"Jumlah {equipment_by_id[equipment_id]['equipment_name']}",
                min_value=1,
                value=1,
                step=1,
                key=f"receipt_quantity_{equipment_id}",
            )
            for equipment_id in selected_ids
        }
        submitted = st.form_submit_button(
            "Simpan barang masuk", type="primary", width="stretch"
        )
    if submitted:
        try:
            code = save_stock_receipt(
                received_at, note, quantities, actor_role=current_role()
            )
            st.success(f"Barang masuk {code} berhasil dicatat dan stok diperbarui.")
            st.rerun()
        except ValueError as error:
            st.error(str(error))

    receipt_rows = load_stock_receipt_rows()
    if receipt_rows:
        st.subheader("Riwayat barang masuk")
        st.dataframe(
            [
                {
                    "Nomor transaksi": row["code"],
                    "Tanggal": row["received_at"],
                    "Kode alat": row["equipment_code"],
                    "Nama alat": row["equipment_name"],
                    "Jumlah": row["quantity"],
                    "Nota/catatan": row["note"],
                }
                for row in receipt_rows
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Belum ada transaksi barang masuk.")


def render_inventory() -> None:
    if current_role() == "Petugas":
        render_page_heading(
            "Inventaris",
            "Lihat data alat dan catat barang masuk tanpa mengubah data inventaris.",
        )
        with connect_db() as connection:
            equipment = connection.execute(
                """
                SELECT e.code, e.equipment_name, c.name AS category_name,
                       e.stock, e.daily_rate
                FROM equipment e
                JOIN categories c ON c.id = e.category_id
                ORDER BY c.name, e.equipment_name
                """
            ).fetchall()
        st.dataframe(
            [
                {
                    "Kode": row["code"],
                    "Nama alat": row["equipment_name"],
                    "Kategori": row["category_name"],
                    "Stok": row["stock"],
                    "Tarif per hari": rupiah(row["daily_rate"]),
                }
                for row in equipment
            ],
            hide_index=True,
            width="stretch",
        )
        with st.expander("Lihat status setiap unit"):
            st.dataframe(
                load_equipment_unit_rows(date.today()),
                hide_index=True,
                width="stretch",
            )
        render_stock_receipts()
        return
    if not require_kepala_access():
        return
    render_page_heading(
        "Inventaris",
        "Kelola perlengkapan dan catat penerimaan barang dalam satu menu.",
    )
    with st.container(key="page_panel_equipment"):
        equipment_tab, categories_tab, receipts_tab = st.tabs(
            ["Data alat", "Kategori", "Barang masuk"]
        )
        with equipment_tab:
            render_equipment()
        with categories_tab:
            render_categories()
        with receipts_tab:
            render_stock_receipts()


def render_user_management() -> None:
    if not require_kepala_access():
        return
    render_page_heading(
        "Pengguna & audit",
        "Kelola akun Petugas dan Owner serta riwayat tindakan pada sistem.",
    )
    with st.container(key="page_panel_user_create"):
        st.subheader("Buat akun Petugas atau Owner")
        with st.form("create_user_account"):
            username = st.text_input("Username baru")
            password = st.text_input("Password awal", type="password")
            role = st.selectbox("Peran", ("Petugas", "Owner"))
            submitted = st.form_submit_button("Buat akun", type="primary")
        if submitted:
            try:
                create_user_account(
                    username,
                    password,
                    role,
                    actor_role=current_role(),
                )
                st.success(f"Akun {username.strip().lower()} berhasil dibuat.")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                st.error("Username tersebut sudah digunakan.")

    users = load_user_rows()
    if users:
        st.subheader("Akun terdaftar")
        st.dataframe(
            [
                {
                    "Username": user["username"],
                    "Peran": user["role"],
                    "Status": "Aktif" if user["is_active"] else "Nonaktif",
                    "Dibuat": user["created_at"],
                }
                for user in users
            ],
            hide_index=True,
            width="stretch",
        )
        user_labels = {
            user["id"]: f"{user['username']} · "
            f"{'Aktif' if user['is_active'] else 'Nonaktif'}"
            for user in users
        }
        selected_user_id = st.selectbox(
            "Pilih akun untuk dikelola",
            options=list(user_labels),
            format_func=lambda user_id: user_labels[user_id],
            key="managed_user_id",
        )
        selected_user = next(
            user for user in users if user["id"] == selected_user_id
        )
        st.write(f"Peran akun: **{selected_user['role']}**")
        status_label = "Nonaktifkan akun" if selected_user["is_active"] else "Aktifkan akun"
        if st.button(status_label, key=f"toggle_user_{selected_user_id}"):
            try:
                set_user_active(
                    selected_user_id,
                    not selected_user["is_active"],
                    st.session_state["role"],
                )
                st.success("Status akun berhasil diperbarui.")
                st.rerun()
            except ValueError as error:
                st.error(str(error))

        with st.expander("Reset password akun"):
            with st.form(f"reset_password_{selected_user_id}"):
                reset_password = st.text_input("Password baru", type="password")
                submitted_reset = st.form_submit_button("Reset password")
            if submitted_reset:
                try:
                    reset_user_password(
                        selected_user_id,
                        reset_password,
                        st.session_state["role"],
                    )
                    st.success("Password akun berhasil direset.")
                except ValueError as error:
                    st.error(str(error))

    st.subheader("Audit trail terbaru")
    audit_rows = load_audit_rows()
    if audit_rows:
        st.dataframe(
            [
                {
                    "Waktu": row["created_at"],
                    "Pengguna": row["username"],
                    "Tindakan": row["action"],
                    "Entitas": row["entity_type"],
                    "ID": row["entity_id"],
                    "Detail": row["details"],
                }
                for row in audit_rows
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Belum ada tindakan yang tercatat.")


def render_customers() -> None:
    if not require_kepala_access():
        return
    render_page_heading(
        "Identitas penyewa",
        "Lihat, ubah, dan hapus identitas penyewa yang tercatat melalui transaksi.",
    )
    with connect_db() as connection:
        customers = connection.execute(
            "SELECT id, name, address, phone FROM customers ORDER BY name, phone"
        ).fetchall()

    if not customers:
        st.info(
            "Belum ada penyewa terdaftar. Identitas penyewa akan ditambahkan "
            "saat membuat transaksi."
        )
        return

    st.dataframe(
        [
            {
                "Nama penyewa": row["name"],
                "Nomor telepon": row["phone"],
                "Alamat": row["address"],
            }
            for row in customers
        ],
        hide_index=True,
        width="stretch",
    )

    with st.expander("Ubah atau hapus penyewa"):
        labels = {
            row["id"]: f'{row["name"]} — {row["phone"]}'
            for row in customers
        }
        selected_id = st.selectbox(
            "Pilih penyewa",
            options=list(labels),
            format_func=lambda value: labels[value],
            key="customer_to_edit",
        )
        selected = next(row for row in customers if row["id"] == selected_id)
        with st.form("edit_customer"):
            new_name = st.text_input(
                "Nama penyewa",
                value=selected["name"],
                key=f"edit_customer_name_{selected_id}",
            )
            new_phone = st.text_input(
                "Nomor telepon",
                value=selected["phone"],
                key=f"edit_customer_phone_{selected_id}",
            )
            new_address = st.text_area(
                "Alamat",
                value=selected["address"],
                key=f"edit_customer_address_{selected_id}",
            )
            save = st.form_submit_button("Simpan perubahan")
        if save:
            if not new_name.strip() or not new_phone.strip() or not new_address.strip():
                st.error("Nama, nomor telepon, dan alamat penyewa wajib diisi.")
            else:
                try:
                    with connect_db() as connection:
                        connection.execute(
                            """
                            UPDATE customers
                            SET name = ?, address = ?, phone = ?
                            WHERE id = ?
                            """,
                            (
                                new_name.strip(),
                                new_address.strip(),
                                new_phone.strip(),
                                selected_id,
                            ),
                        )
                        record_audit(
                            connection,
                            "ubah identitas penyewa",
                            "customer",
                            selected_id,
                        )
                    st.success("Identitas penyewa berhasil diperbarui.")
                    st.rerun()
                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    st.error("Nomor telepon tersebut sudah digunakan penyewa lain.")
        confirm_delete = st.checkbox(
            "Saya yakin ingin menghapus penyewa ini",
            key=f"confirm_customer_delete_{selected_id}",
        )
        if st.button("Hapus penyewa", disabled=not confirm_delete):
            try:
                with connect_db() as connection:
                    connection.execute(
                        "DELETE FROM customers WHERE id = ?", (selected_id,)
                    )
                    record_audit(
                        connection,
                        "hapus identitas penyewa",
                        "customer",
                        selected_id,
                    )
                st.success("Identitas penyewa berhasil dihapus.")
                st.rerun()
            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                st.error("Penyewa tidak bisa dihapus karena sudah memiliki transaksi.")


def save_rental(
    customer_name: str,
    customer_address: str,
    customer_phone: str,
    start: date,
    due: date,
    quantities: dict[int, int],
    initial_payment: int,
    payment_method: str,
    payment_type: str = "DP",
    actor_role: str | None = None,
) -> str:
    require_operational_role(actor_role)
    if due < start:
        raise ValueError("Tanggal kembali tidak boleh lebih awal dari tanggal sewa.")
    if not quantities:
        raise ValueError("Pilih setidaknya satu alat untuk disewakan.")
    if payment_method not in PAYMENT_METHODS:
        raise ValueError("Metode pembayaran tidak valid.")
    if payment_type not in {"Lunas", "DP"}:
        raise ValueError("Jenis pembayaran tidak valid.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        items = []
        total = 0
        for equipment_id, quantity in quantities.items():
            item = connection.execute(
                """
                SELECT id, equipment_name, stock, daily_rate
                FROM equipment WHERE id = ?
                """,
                (equipment_id,),
            ).fetchone()
            if item is None:
                raise ValueError("Salah satu alat yang dipilih sudah tidak tersedia.")
            available_unit_ids = get_available_equipment_unit_ids(
                connection, equipment_id, start, due
            )
            if quantity < 1 or quantity > len(available_unit_ids):
                raise ValueError(
                    f"Stok {item['equipment_name']} tidak cukup untuk periode tersebut. "
                    f"Yang tersedia: {len(available_unit_ids)} unit."
                )
            subtotal = quantity * rental_days(start, due) * item["daily_rate"]
            items.append(
                (
                    equipment_id,
                    quantity,
                    item["daily_rate"],
                    subtotal,
                    available_unit_ids[:quantity],
                )
            )
            total += subtotal

        if payment_type == "Lunas":
            if initial_payment != total:
                raise ValueError(
                    "Nominal pembayaran lunas harus sama dengan total biaya sewa."
                )
        else:
            required_dp = minimum_down_payment(total)
            if initial_payment < required_dp:
                raise ValueError(
                    f"DP minimal 50% dari biaya sewa, yaitu {rupiah(required_dp)}."
                )
            if initial_payment > total:
                raise ValueError("Nominal DP tidak boleh melebihi total biaya sewa.")

        customer = connection.execute(
            "SELECT id FROM customers WHERE phone = ?", (customer_phone,)
        ).fetchone()
        if customer:
            customer_id = customer["id"]
            connection.execute(
                "UPDATE customers SET name = ?, address = ? WHERE id = ?",
                (customer_name, customer_address, customer_id),
            )
        else:
            customer = connection.execute(
                """
                INSERT INTO customers (name, address, phone)
                VALUES (?, ?, ?)
                RETURNING id
                """,
                (customer_name, customer_address, customer_phone),
            ).fetchone()
            customer_id = customer["id"]

        code = next_business_code(connection, "rental_transactions", "TRX", 6)
        transaction_id = business_id_from_code(code, "TRX")
        connection.execute(
            """
            INSERT INTO rental_transactions (
                id, code, customer_id, customer_name, customer_address, customer_phone,
                rent_date, due_date, total, status, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Aktif', ?, ?)
            """,
            (
                transaction_id,
                code,
                customer_id,
                customer_name,
                customer_address,
                customer_phone,
                start.isoformat(),
                due.isoformat(),
                total,
                current_username() or actor_role or "Tidak diketahui",
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        connection.executemany(
            """
            INSERT INTO rental_details
                (transaction_id, equipment_id, quantity, daily_rate, subtotal)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (transaction_id, equipment_id, quantity, rate, subtotal)
                for equipment_id, quantity, rate, subtotal, _ in items
            ],
        )
        connection.executemany(
            """
            INSERT INTO rental_unit_details (transaction_id, equipment_unit_id)
            VALUES (?, ?)
            """,
            [
                (transaction_id, unit_id)
                for _, _, _, _, unit_ids in items
                for unit_id in unit_ids
            ],
        )
        if initial_payment:
            connection.execute(
                """
                INSERT INTO rental_payments
                    (transaction_id, kind, amount, paid_at, method, note)
                VALUES (?, 'Pembayaran', ?, ?, ?, ?)
                """,
                (
                    transaction_id,
                    initial_payment,
                    date.today().isoformat(),
                    payment_method,
                    "Pelunasan" if payment_type == "Lunas" else "DP awal",
                ),
            )
        record_audit(connection, "buat transaksi", "rental", transaction_id, code)
    return code


def render_new_rental() -> None:
    today = date.today()
    with st.container(key="page_panel_rental_dates"):
        st.markdown('<div class="section-heading">01 · Periode penyewaan</div>', unsafe_allow_html=True)
        st.markdown('<p class="section-description">Tentukan tanggal mulai dan rencana pengembalian alat.</p>', unsafe_allow_html=True)
        date_col1, date_col2 = st.columns(2)
        with date_col1:
            start = st.date_input("Tanggal sewa", value=today, key="rent_start_date")
        with date_col2:
            due = st.date_input(
                "Rencana tanggal kembali",
                value=today + timedelta(days=1),
                key="rent_due_date",
            )
    if due < start:
        st.error("Tanggal kembali tidak boleh lebih awal daripada tanggal sewa.")
        return

    with connect_db() as connection:
        equipment = connection.execute(
            """
            SELECT e.id, e.code, e.equipment_name, e.stock,
                   e.daily_rate, c.name AS category
            FROM equipment e JOIN categories c ON c.id = e.category_id
            ORDER BY c.name, e.equipment_name
            """
        ).fetchall()

    if not equipment:
        st.info("Tambahkan data alat sebelum membuat penyewaan.")
        return

    available_by_id = {
        row["id"]: get_available_stock(row["id"], start, due)
        for row in equipment
    }
    available_units = sum(available_by_id.values())
    st.caption(
        f"Lama sewa: {rental_days(start, due)} hari · "
        f"Unit tersedia pada periode ini: {available_units}"
    )
    labels = {
        row["id"]: (
            f"{row['code']} — {row['equipment_name']} · {row['category']} · tersedia "
            f"{available_by_id[row['id']]}/{row['stock']} · {rupiah(row['daily_rate'])}/hari"
        )
        for row in equipment
        if available_by_id[row["id"]] > 0
    }
    if not labels:
        st.warning("Tidak ada alat yang tersedia untuk periode ini.")
        return

    version = st.session_state.get("rental_form_version", 0)
    with st.container(key="page_panel_rental_items"):
        st.markdown('<div class="section-heading">02 · Pilih perlengkapan</div>', unsafe_allow_html=True)
        st.markdown('<p class="section-description">Stok ditampilkan sesuai periode yang Anda pilih.</p>', unsafe_allow_html=True)
        selected_ids = st.multiselect(
            "Pilih alat",
            options=list(labels),
            format_func=lambda value: labels[value],
            key=f"rental_items_{version}",
        )
    equipment_by_id = {row["id"]: row for row in equipment}
    quantities: dict[int, int] = {}
    total = 0
    days = rental_days(start, due)

    if selected_ids:
        with st.container(key="page_panel_rental_calculation"):
            st.markdown(f'<div class="section-heading">Rincian biaya · {days} hari</div>', unsafe_allow_html=True)
            for equipment_id in selected_ids:
                item = equipment_by_id[equipment_id]
                quantity = st.number_input(
                    f"Jumlah {item['equipment_name']} (maks. {available_by_id[equipment_id]})",
                    min_value=1,
                    max_value=available_by_id[equipment_id],
                    value=1,
                    step=1,
                    key=f"rental_quantity_{version}_{equipment_id}",
                )
                quantities[equipment_id] = quantity
                subtotal = quantity * days * item["daily_rate"]
                total += subtotal
                st.caption(
                    f"{quantity} × {rupiah(item['daily_rate'])} × {days} hari = {rupiah(subtotal)}"
                )
            st.metric("Total biaya sewa", rupiah(total))
    else:
        st.info("Pilih satu atau beberapa alat untuk melihat perhitungan biaya.")

    minimum_dp = minimum_down_payment(total)
    with st.container(key="page_panel_rental_customer"):
        st.markdown(
            '<div class="section-heading">03 · Identitas penyewa &amp; pembayaran</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<p class="section-description">Pilih pembayaran lunas atau DP. '
            'DP minimal 50% dari total biaya sewa.</p>',
            unsafe_allow_html=True,
        )
        if total:
            st.caption(
                f"Total biaya sewa: {rupiah(total)} · "
                f"DP minimal: {rupiah(minimum_dp)}"
            )
        else:
            st.caption("Pilih perlengkapan untuk menghitung total biaya sewa.")
        payment_type = st.radio(
            "Jenis pembayaran",
            ("Lunas", "DP"),
            index=1,
            horizontal=True,
            disabled=total == 0,
            key=f"rental_payment_type_{version}",
        )
        with st.form(f"rental_customer_{version}"):
            customer_col1, customer_col2 = st.columns(2)
            with customer_col1:
                customer_name = st.text_input("Nama penyewa")
                customer_phone = st.text_input("Nomor telepon")
            with customer_col2:
                customer_address = st.text_area("Alamat")
            payment_col1, payment_col2 = st.columns(2)
            with payment_col1:
                if payment_type == "Lunas":
                    initial_payment = total
                    st.metric("Nominal pembayaran", rupiah(total))
                else:
                    initial_payment = st.number_input(
                        "Nominal DP awal (Rp)",
                        min_value=1 if total else 0,
                        value=minimum_dp,
                        step=1000,
                        help=(
                            "DP minimal 50% dan tidak boleh melebihi total biaya sewa."
                        ),
                        disabled=total == 0,
                        key=f"rental_initial_payment_v3_{version}_{total}",
                    )
            with payment_col2:
                initial_payment_method = st.selectbox(
                    "Metode Pembayaran",
                    PAYMENT_METHODS,
                    disabled=total == 0,
                    key=f"rental_initial_payment_method_{version}",
                )
            submitted = st.form_submit_button("Simpan penyewaan", type="primary")

    if submitted:
        if not customer_name.strip() or not customer_phone.strip() or not customer_address.strip():
            st.error("Nama, nomor telepon, dan alamat penyewa wajib diisi.")
        elif not quantities:
            st.error("Pilih setidaknya satu alat untuk disewakan.")
        else:
            try:
                code = save_rental(
                    customer_name.strip(),
                    customer_address.strip(),
                    customer_phone.strip(),
                    start,
                    due,
                    quantities,
                    int(initial_payment),
                    initial_payment_method,
                    payment_type,
                    actor_role=current_role(),
                )
                st.session_state.last_saved_rental = code
                st.session_state.last_rental_payment_amount = int(initial_payment)
                st.session_state.last_rental_payment_type = payment_type
                st.session_state.rental_form_version = version + 1
                st.rerun()
            except ValueError as error:
                st.error(str(error))

    if "last_saved_rental" in st.session_state:
        code = st.session_state.pop("last_saved_rental")
        payment_amount = st.session_state.pop("last_rental_payment_amount")
        saved_payment_type = st.session_state.pop("last_rental_payment_type")
        st.success(
            f"Penyewaan {code} berhasil disimpan. "
            f"Pembayaran {saved_payment_type.lower()} "
            f"{rupiah(payment_amount)} berhasil dicatat."
        )


def load_transaction_unit_rows(transaction_id: int) -> list[DatabaseRow]:
    with connect_db() as connection:
        return connection.execute(
            """
            SELECT u.id, u.unit_code, e.equipment_name, d.daily_rate,
                   rr.returned_at, rr.fine
            FROM rental_unit_details ru
            JOIN equipment_units u ON u.id = ru.equipment_unit_id
            JOIN equipment e ON e.id = u.equipment_id
            JOIN rental_details d
              ON d.transaction_id = ru.transaction_id
             AND d.equipment_id = u.equipment_id
            LEFT JOIN rental_unit_returns rr
              ON rr.transaction_id = ru.transaction_id
             AND rr.equipment_unit_id = ru.equipment_unit_id
            WHERE ru.transaction_id = ?
            ORDER BY e.equipment_name, u.unit_number
            """,
            (transaction_id,),
        ).fetchall()


def return_transaction_units(
    transaction_id: int,
    unit_ids: Iterable[int],
    actual_return: date,
    actor_role: str | None = None,
) -> int:
    require_operational_role(actor_role)
    selected_ids = list(dict.fromkeys(unit_ids))
    if not selected_ids:
        raise ValueError("Pilih setidaknya satu unit yang dikembalikan.")
    if actual_return > date.today():
        raise ValueError("Tanggal pengembalian tidak boleh di masa depan.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        transaction = connection.execute(
            "SELECT rent_date, due_date, status FROM rental_transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if transaction is None:
            raise ValueError("Transaksi tidak ditemukan.")
        if transaction["status"] == "Dibatalkan":
            raise ValueError("Transaksi yang dibatalkan tidak dapat diproses kembali.")
        if transaction["status"] == "Selesai":
            raise ValueError("Semua unit pada transaksi ini sudah dikembalikan.")
        rent_date = date.fromisoformat(transaction["rent_date"])
        if actual_return < rent_date:
            raise ValueError("Tanggal pengembalian tidak boleh sebelum tanggal sewa.")

        placeholders = ", ".join("?" for _ in selected_ids)
        units = connection.execute(
            f"""
            SELECT ru.equipment_unit_id, d.daily_rate
            FROM rental_unit_details ru
            JOIN equipment_units u ON u.id = ru.equipment_unit_id
            JOIN rental_details d
              ON d.transaction_id = ru.transaction_id
             AND d.equipment_id = u.equipment_id
            WHERE ru.transaction_id = ?
              AND ru.equipment_unit_id IN ({placeholders})
              AND NOT EXISTS (
                  SELECT 1 FROM rental_unit_returns rr
                  WHERE rr.transaction_id = ru.transaction_id
                    AND rr.equipment_unit_id = ru.equipment_unit_id
              )
            """,
            (transaction_id, *selected_ids),
        ).fetchall()
        if len(units) != len(selected_ids):
            raise ValueError("Ada unit yang bukan bagian transaksi atau sudah dikembalikan.")

        due_date = date.fromisoformat(transaction["due_date"])
        late_days = max(0, (actual_return - due_date).days)
        returned_at = actual_return.isoformat()
        fine_by_unit = [
            (
                transaction_id,
                unit["equipment_unit_id"],
                returned_at,
                calculate_fine(late_days, 1, unit["daily_rate"]),
            )
            for unit in units
        ]
        connection.executemany(
            """
            INSERT INTO rental_unit_returns
                (transaction_id, equipment_unit_id, returned_at, fine)
            VALUES (?, ?, ?, ?)
            """,
            fine_by_unit,
        )
        total_fine = connection.execute(
            "SELECT COALESCE(SUM(fine), 0) FROM rental_unit_returns WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()[0]
        pending_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM rental_unit_details ru
            WHERE ru.transaction_id = ?
              AND NOT EXISTS (
                  SELECT 1 FROM rental_unit_returns rr
                  WHERE rr.transaction_id = ru.transaction_id
                    AND rr.equipment_unit_id = ru.equipment_unit_id
              )
            """,
            (transaction_id,),
        ).fetchone()[0]
        if pending_count == 0:
            connection.execute(
                """
                UPDATE rental_transactions
                SET status = 'Selesai', returned_at = ?, fine = ?
                WHERE id = ?
                """,
                (returned_at, total_fine, transaction_id),
            )
        else:
            connection.execute(
                "UPDATE rental_transactions SET fine = ? WHERE id = ?",
                (total_fine, transaction_id),
            )
        record_audit(
            connection,
            "catat pengembalian",
            "rental",
            transaction_id,
            f"{len(selected_ids)} unit; denda {sum(row[3] for row in fine_by_unit)}",
        )
    return sum(row[3] for row in fine_by_unit)


def return_transaction(
    transaction: DatabaseRow, actual_return: date, actor_role: str | None = None
) -> int:
    units = load_transaction_unit_rows(transaction["id"])
    pending_ids = [unit["id"] for unit in units if unit["returned_at"] is None]
    return return_transaction_units(
        transaction["id"], pending_ids, actual_return, actor_role=actor_role
    )


def render_transaction_details(transaction: DatabaseRow) -> None:
    transaction_id = transaction["id"]
    with st.container(key=f"page_panel_transaction_{transaction_id}"):
        st.markdown(
            f'<div class="section-heading">Rincian transaksi · {transaction["code"]}</div>',
            unsafe_allow_html=True,
        )
        customer_col, date_col, total_col = st.columns(3)
        customer_col.metric("Penyewa", transaction["customer_name"])
        date_col.metric(
            "Periode",
            f'{format_date(transaction["rent_date"])} → '
            f'{format_date(transaction["due_date"])}',
        )
        total_col.metric("Total sewa", rupiah(transaction["total"]))
        st.caption(
            f'{transaction["customer_phone"]} · {transaction["customer_address"]} · '
            f'Status: {transaction_status(transaction)} · '
            f'Pembuat: {transaction["created_by"] or "Tidak tercatat"}'
        )
        if transaction["status"] == "Dibatalkan":
            st.warning(
                f'Dibatalkan oleh {transaction["cancelled_by"] or "Tidak tercatat"} '
                f'pada {format_date(transaction["cancelled_at"])}. '
                f'Alasan: {transaction["cancellation_note"]}'
            )
        details = load_transaction_details(transaction_id)
        st.dataframe(
            [
                {
                    "Kode unit": row["unit_codes"] or "—",
                    "Kategori": row["category"],
                    "Nama alat": row["equipment_name"],
                    "Jumlah": row["quantity"],
                    "Tarif / hari": rupiah(row["daily_rate"]),
                    "Subtotal": rupiah(row["subtotal"]),
                }
                for row in details
            ],
            hide_index=True,
            width="stretch",
        )
        units = load_transaction_unit_rows(transaction_id)
        if any(unit["returned_at"] is not None for unit in units):
            st.markdown("**Status pengembalian per unit**")
            st.dataframe(
                [
                    {
                        "Kode unit": unit["unit_code"],
                        "Nama alat": unit["equipment_name"],
                        "Tanggal kembali": format_date(unit["returned_at"]),
                        "Denda": rupiah(unit["fine"] or 0),
                    }
                    for unit in units
                ],
                hide_index=True,
                width="stretch",
            )


def get_payment_summary(transaction_id: int) -> dict[str, int]:
    with connect_db() as connection:
        totals = connection.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN kind = 'Pembayaran'
                                  THEN amount ELSE 0 END), 0) AS payment_total,
                COALESCE(SUM(CASE WHEN kind = 'Uang jaminan'
                                  THEN amount ELSE 0 END), 0) AS deposit_received,
                COALESCE(SUM(CASE WHEN kind = 'Pengembalian jaminan'
                                  THEN amount ELSE 0 END), 0) AS deposit_refunded
            FROM rental_payments
            WHERE transaction_id = ?
            """,
            (transaction_id,),
        ).fetchone()
    return dict(totals)


def payment_status(payment_total: int, total: int, fine: int) -> str:
    return "Lunas" if payment_total >= total + fine else "Belum lunas"


def report_payment_status(payment_total: int, total: int, fine: int) -> str:
    if payment_total <= 0:
        return "Belum dicatat"
    if payment_total > total + fine:
        return "Kelebihan bayar"
    if payment_total >= total + fine:
        return "Lunas"
    return "DP"


def transaction_matches_search(transaction: DatabaseRow, search: str) -> bool:
    query = search.strip().casefold()
    return not query or query in (
        f"{transaction['code']} {transaction['customer_name']} "
        f"{transaction['customer_phone']}"
    ).casefold()


def filter_transactions_by_period(
    transactions: list[DatabaseRow], start: date, end: date
) -> list[DatabaseRow]:
    if start > end:
        raise ValueError("Tanggal awal periode tidak boleh melewati tanggal akhir.")
    return [
        transaction
        for transaction in transactions
        if start <= date.fromisoformat(transaction["rent_date"]) <= end
    ]


def filter_payment_transactions(
    transactions: list[DatabaseRow], search: str
) -> list[DatabaseRow]:
    return [
        transaction
        for transaction in transactions
        if transaction["status"] != "Dibatalkan"
        and not (
            transaction["status"] == "Selesai"
            and transaction["payment_total"]
            >= transaction["total"] + transaction["fine"]
            and transaction["deposit_received"] <= transaction["deposit_refunded"]
        )
        and transaction_matches_search(transaction, search)
    ]


def record_payment(
    transaction_id: int,
    kind: str,
    amount: int,
    paid_at: date,
    method: str,
    note: str,
    actor_role: str | None = None,
) -> int:
    require_operational_role(actor_role)
    allowed_kinds = {"Pembayaran", "Uang jaminan", "Pengembalian jaminan"}
    if kind not in allowed_kinds:
        raise ValueError("Jenis pencatatan pembayaran tidak valid.")
    if amount <= 0:
        raise ValueError("Nominal harus lebih dari nol.")
    if paid_at > date.today():
        raise ValueError("Tanggal pembayaran tidak boleh di masa depan.")
    if method not in PAYMENT_METHODS:
        raise ValueError("Metode pembayaran tidak valid.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        transaction = connection.execute(
            "SELECT total, fine, status FROM rental_transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if transaction is None:
            raise ValueError("Transaksi tidak ditemukan.")
        if transaction["status"] == "Dibatalkan":
            raise ValueError("Transaksi yang dibatalkan tidak dapat menerima pembayaran.")
        summary = connection.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN kind = 'Pembayaran'
                                  THEN amount ELSE 0 END), 0) AS payment_total,
                COALESCE(SUM(CASE WHEN kind = 'Uang jaminan'
                                  THEN amount ELSE 0 END), 0) AS deposit_received,
                COALESCE(SUM(CASE WHEN kind = 'Pengembalian jaminan'
                                  THEN amount ELSE 0 END), 0) AS deposit_refunded
            FROM rental_payments WHERE transaction_id = ?
            """,
            (transaction_id,),
        ).fetchone()
        if kind == "Pembayaran":
            remaining = transaction["total"] + transaction["fine"] - summary["payment_total"]
            if amount > remaining:
                raise ValueError(
                    f"Pembayaran melebihi sisa tagihan sebesar {rupiah(max(0, remaining))}."
                )
            if amount < remaining:
                raise ValueError(
                    f"Pelunasan harus membayar seluruh sisa tagihan, yaitu "
                    f"{rupiah(remaining)}."
                )
        elif kind == "Pengembalian jaminan":
            if transaction["status"] != "Selesai":
                raise ValueError(
                    "Uang jaminan dapat dikembalikan setelah semua unit selesai dikembalikan."
                )
            deposit_balance = summary["deposit_received"] - summary["deposit_refunded"]
            if amount > deposit_balance:
                raise ValueError(
                    f"Pengembalian melebihi sisa uang jaminan sebesar "
                    f"{rupiah(max(0, deposit_balance))}."
                )
            if amount < deposit_balance:
                raise ValueError(
                    "Pengembalian harus mencakup seluruh saldo uang jaminan, "
                    f"yaitu {rupiah(deposit_balance)}."
                )
        cursor = connection.execute(
            """
            INSERT INTO rental_payments
                (transaction_id, kind, amount, paid_at, method, note)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (
                transaction_id,
                kind,
                amount,
                paid_at.isoformat(),
                method,
                note.strip(),
            ),
        )
        payment_id = cursor.fetchone()["id"]
        record_audit(
            connection,
            "catat pembayaran",
            "payment",
            payment_id,
            f"transaksi {transaction_id}; {kind}; nominal {amount}",
        )
        return payment_id


def render_payment_tracking(transaction: DatabaseRow) -> None:
    transaction_id = transaction["id"]
    summary = get_payment_summary(transaction_id)
    remaining = transaction["total"] + transaction["fine"] - summary["payment_total"]
    deposit_balance = summary["deposit_received"] - summary["deposit_refunded"]

    st.markdown("#### Pembayaran dan uang jaminan")
    payment_cols = st.columns(3)
    payment_cols[0].metric(
        "Tagihan sewa + denda",
        rupiah(transaction["total"] + transaction["fine"]),
    )
    payment_cols[1].metric("Sudah dibayar", rupiah(summary["payment_total"]))
    payment_cols[2].metric("Sisa tagihan", rupiah(max(0, remaining)))
    deposit_cols = st.columns(2)
    deposit_cols[0].metric("Jaminan diterima", rupiah(summary["deposit_received"]))
    deposit_cols[1].metric("Saldo jaminan", rupiah(deposit_balance))

    payment_kind = st.selectbox(
        "Jenis pencatatan",
        [
            "Pelunasan tagihan",
            "Uang jaminan",
            "Pengembalian jaminan",
        ],
        key=f"payment_kind_v3_{transaction_id}",
    )
    payment_kinds = {"Pelunasan tagihan"}
    full_settlement = payment_kind in payment_kinds
    full_deposit_refund = payment_kind == "Pengembalian jaminan"
    if payment_kind in payment_kinds and remaining <= 0:
        st.info("Tagihan transaksi ini sudah lunas.")
        maximum_amount = None
    elif payment_kind == "Pengembalian jaminan" and transaction["status"] != "Selesai":
        st.info("Uang jaminan dapat dikembalikan setelah semua unit dikembalikan.")
        maximum_amount = None
    elif payment_kind == "Pengembalian jaminan" and deposit_balance <= 0:
        st.info("Belum ada saldo uang jaminan yang dapat dikembalikan.")
        maximum_amount = None
    elif payment_kind in payment_kinds:
        maximum_amount = remaining
    elif payment_kind == "Pengembalian jaminan":
        maximum_amount = deposit_balance
    else:
        maximum_amount = None

    if maximum_amount is not None or payment_kind == "Uang jaminan":
        with st.form(f"record_payment_{transaction_id}"):
            if full_settlement:
                st.metric("Nominal pelunasan", rupiah(remaining))
                amount = remaining
            elif full_deposit_refund:
                st.metric("Nominal pengembalian jaminan", rupiah(deposit_balance))
                amount = deposit_balance
            elif maximum_amount is not None:
                amount = st.number_input(
                    "Nominal (Rp)",
                    min_value=1,
                    value=min(1000, maximum_amount),
                    step=1000,
                    help=(
                        f"Nominal tidak boleh melebihi "
                        f"{rupiah(maximum_amount)}; kelebihan akan ditolak."
                    ),
                )
            else:
                amount = st.number_input(
                    "Nominal (Rp)", min_value=1, step=1000, value=1000
                )
            paid_at = st.date_input(
                "Tanggal pencatatan",
                value=date.today(),
                max_value=date.today(),
                key=f"payment_date_{transaction_id}",
            )
            method = st.selectbox(
                "Metode",
                PAYMENT_METHODS,
                key=f"payment_method_v2_{transaction_id}",
            )
            note = st.text_input("Catatan", key=f"payment_note_{transaction_id}")
            submitted = st.form_submit_button(
                "Catat pelunasan"
                if full_settlement
                else (
                    "Catat pengembalian jaminan"
                    if full_deposit_refund
                    else "Simpan pencatatan"
                )
            )
        if submitted:
            try:
                record_kind = "Pembayaran" if payment_kind in payment_kinds else payment_kind
                record_note = note
                if full_settlement and not record_note.strip():
                    record_note = "Pelunasan tagihan"
                payment_id = record_payment(
                    transaction_id,
                    record_kind,
                    int(amount),
                    paid_at,
                    method,
                    record_note,
                    actor_role=current_role(),
                )
                st.session_state["last_saved_payment_id"] = payment_id
                if full_settlement:
                    st.success(
                        "Pelunasan berhasil dicatat. "
                        "Nota pembayaran tersedia di riwayat."
                    )
                elif full_deposit_refund:
                    st.success(
                        "Pengembalian jaminan berhasil dicatat. "
                        "Nota pembayaran tersedia di riwayat."
                    )
                else:
                    st.success(
                        "Pencatatan berhasil disimpan. "
                        "Nota pembayaran tersedia di riwayat."
                    )
                st.rerun()
            except ValueError as error:
                st.error(str(error))

    with connect_db() as connection:
        payments = connection.execute(
            """
            SELECT id, kind, amount, paid_at, method, note
            FROM rental_payments
            WHERE transaction_id = ?
            ORDER BY paid_at DESC, id DESC
            """,
            (transaction_id,),
        ).fetchall()
    if payments:
        st.dataframe(
            [
                {
                    "Tanggal": format_date(payment["paid_at"]),
                    "Jenis": payment["kind"],
                    "Nominal": rupiah(payment["amount"]),
                    "Metode": payment["method"],
                    "Catatan": payment["note"] or "—",
                }
                for payment in payments
            ],
            hide_index=True,
            width="stretch",
        )
        payment_labels = {
            payment["id"]: (
                f"#{payment['id']} · {payment['kind']} · "
                f"{format_date(payment['paid_at'])} · {rupiah(payment['amount'])}"
            )
            for payment in payments
        }
        selected_payment_id = st.selectbox(
            "Pilih pencatatan untuk mengunduh notanya",
            options=list(payment_labels),
            format_func=lambda value: payment_labels[value],
            key=f"payment_receipt_{transaction_id}",
        )
        selected_payment = next(
            payment for payment in payments if payment["id"] == selected_payment_id
        )
        payment_pdf, payment_jpg = build_receipt_images(
            f"Nota {selected_payment['kind']}",
            f"{transaction['code']}-BAY-{selected_payment['id']:06d}",
            payment_receipt_details(transaction, selected_payment),
        )
        download_cols = st.columns(2)
        download_cols[0].download_button(
            "Unduh nota pembayaran (PDF)",
            data=payment_pdf,
            file_name=(
                f"nota_{transaction['code']}_{selected_payment['id']}.pdf"
            ),
            mime="application/pdf",
            key=f"download_payment_receipt_pdf_{transaction_id}",
            width="stretch",
        )
        download_cols[1].download_button(
            "Unduh nota pembayaran (JPG)",
            data=payment_jpg,
            file_name=(
                f"nota_{transaction['code']}_{selected_payment['id']}.jpg"
            ),
            mime="image/jpeg",
            key=f"download_payment_receipt_jpg_{transaction_id}",
            width="stretch",
        )
    else:
        st.caption("Belum ada pencatatan pembayaran atau uang jaminan.")


def _receipt_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_path in (
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\segoeui.ttf"),
    ):
        if font_path.exists():
            return ImageFont.truetype(str(font_path), size)
    return ImageFont.load_default(size=size)


def _wrap_receipt_text(
    text: str, font: ImageFont.ImageFont, max_width: int
) -> list[str]:
    measurement = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    words = text.split()
    if not words:
        return [""]
    wrapped = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if measurement.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            wrapped.append(current)
            current = word
    wrapped.append(current)
    return wrapped


def build_receipt_images(
    title: str, receipt_number: str, details: list[tuple[str, str]]
) -> tuple[bytes, bytes]:
    label_font = _receipt_font(21)
    body_font = _receipt_font(27)
    small_font = _receipt_font(20)
    heading_font = _receipt_font(38)
    title_font = _receipt_font(29)
    value_width = 720
    prepared_rows = []
    for label, value in details:
        if not label and not value:
            prepared_rows.append(("spacer", "", []))
        elif label and not value:
            prepared_rows.append(("section", label, []))
        else:
            prepared_rows.append(
                (
                    "field",
                    label,
                    _wrap_receipt_text(value, body_font, value_width),
                )
            )

    content_top = 300
    content_bottom = 1575
    pages: list[list[tuple[str, str, list[str]]]] = [[]]
    current_height = content_top
    for row in prepared_rows:
        kind, _, wrapped_value = row
        if kind == "spacer":
            row_height = 22
        elif kind == "section":
            row_height = 68
        else:
            row_height = max(68, 34 + len(wrapped_value) * 38)
        if pages[-1] and current_height + row_height > content_bottom:
            pages.append([])
            current_height = content_top
        pages[-1].append(row)
        current_height += row_height
    with Image.open(LOGO_PATH) as source_logo:
        receipt_logo = source_logo.convert("RGBA")
        logo_bounds = receipt_logo.getchannel("A").getbbox()
        if logo_bounds is not None:
            receipt_logo = receipt_logo.crop(logo_bounds)
        receipt_logo.thumbnail((150, 150), Image.Resampling.LANCZOS)

    def render_page(
        rows: list[tuple[str, str, list[str]]],
        page_number: int,
        total_pages: int,
        height: int,
    ) -> Image.Image:
        page = Image.new("RGB", (1240, height), "#f2f7f4")
        draw = ImageDraw.Draw(page)
        draw.rounded_rectangle(
            (48, 42, 1192, height - 42),
            radius=30,
            fill="#ffffff",
            outline="#d9e8e1",
            width=2,
        )
        draw.rounded_rectangle(
            (50, 44, 1190, 270),
            radius=28,
            fill="#1b765e",
        )
        draw.rectangle((50, 230, 1190, 270), fill="#1b765e")
        draw.rounded_rectangle(
            (82, 70, 258, 246),
            radius=22,
            fill="#ffffff",
        )
        logo_x = 170 - receipt_logo.width // 2
        logo_y = 158 - receipt_logo.height // 2
        page.paste(receipt_logo, (logo_x, logo_y), receipt_logo)
        draw.text((300, 91), "INHARA CAMP", fill="#ffffff", font=heading_font)
        draw.text((300, 150), title, fill="#e1f3eb", font=title_font)
        draw.text(
            (300, 202),
            f"NO. NOTA  {receipt_number}",
            fill="#ffffff",
            font=small_font,
        )
        y = content_top
        for kind, label, wrapped_value in rows:
            if kind == "spacer":
                y += 22
                continue
            if kind == "section":
                draw.rounded_rectangle(
                    (82, y, 1158, y + 48),
                    radius=10,
                    fill="#e7f3ed",
                )
                draw.text(
                    (102, y + 10),
                    label.upper(),
                    fill="#1b765e",
                    font=label_font,
                )
                y += 68
                continue

            draw.text(
                (104, y + 8),
                label,
                fill="#768a83",
                font=label_font,
            )
            for line_index, line in enumerate(wrapped_value):
                draw.text(
                    (390, y + 5 + line_index * 38),
                    line,
                    fill="#243a34",
                    font=body_font,
                )
            row_height = max(68, 34 + len(wrapped_value) * 38)
            draw.line(
                (100, y + row_height - 1, 1140, y + row_height - 1),
                fill="#edf2ef",
                width=2,
            )
            y += row_height
        draw.line(
            (100, height - 116, 1140, height - 116),
            fill="#d9e8e1",
            width=2,
        )
        draw.text(
            (100, height - 96),
            "TERIMA KASIH TELAH MEMERCAYAI INHARA CAMP",
            fill="#768a83",
            font=small_font,
        )
        page_label = f"HALAMAN {page_number} / {total_pages}"
        page_label_width = draw.textlength(page_label, font=small_font)
        draw.text(
            (1140 - page_label_width, height - 96),
            page_label,
            fill="#1b765e",
            font=small_font,
        )
        return page

    pdf_pages = [
        render_page(page_rows, index + 1, len(pages), 1754)
        for index, page_rows in enumerate(pages)
    ]
    jpg_height = max(
        1000,
        content_top
        + sum(
            22 if kind == "spacer"
            else 68 if kind == "section"
            else max(68, 34 + len(value_lines) * 38)
            for kind, _, value_lines in prepared_rows
        )
        + 150,
    )
    jpg_page = render_page(prepared_rows, 1, 1, jpg_height)

    pdf_buffer = io.BytesIO()
    pdf_pages[0].save(
        pdf_buffer,
        format="PDF",
        resolution=150.0,
        save_all=True,
        append_images=pdf_pages[1:],
    )
    jpg_buffer = io.BytesIO()
    jpg_page.save(jpg_buffer, format="JPEG", quality=92, optimize=True)
    return pdf_buffer.getvalue(), jpg_buffer.getvalue()


def rental_receipt_details(transaction: DatabaseRow) -> list[tuple[str, str]]:
    details = load_transaction_details(transaction["id"])
    summary = get_payment_summary(transaction["id"])
    fields = [
        ("Transaksi", transaction["code"]),
        ("Penyewa", transaction["customer_name"]),
        ("Telepon", transaction["customer_phone"]),
        ("Alamat", transaction["customer_address"]),
        ("Tanggal sewa", format_date(transaction["rent_date"])),
        ("Rencana kembali", format_date(transaction["due_date"])),
        ("Status", transaction_status(transaction)),
        ("Dibuat oleh", transaction["created_by"] or "Tidak tercatat"),
        ("", ""),
        ("Rincian perlengkapan", ""),
    ]
    if transaction["status"] == "Dibatalkan":
        fields.extend(
            [
                ("Tanggal dibatalkan", format_date(transaction["cancelled_at"])),
                ("Dibatalkan oleh", transaction["cancelled_by"] or "Tidak tercatat"),
                ("Alasan pembatalan", transaction["cancellation_note"]),
            ]
        )
    for row in details:
        fields.extend(
            [
                ("Alat", row["equipment_name"]),
                ("Kategori", row["category"]),
                ("Kode unit", row["unit_codes"] or "—"),
                ("Jumlah", str(row["quantity"])),
                ("Tarif per hari", rupiah(row["daily_rate"])),
                ("Subtotal", rupiah(row["subtotal"])),
                ("", ""),
            ]
        )
    fields.extend(
        [
            ("Total sewa", rupiah(transaction["total"])),
            ("Denda tercatat", rupiah(transaction["fine"])),
            ("Sudah dibayar", rupiah(summary["payment_total"])),
            (
                "Sisa tagihan",
                rupiah(
                    max(
                        0,
                        transaction["total"]
                        + transaction["fine"]
                        - summary["payment_total"],
                    )
                ),
            ),
            (
                "Saldo uang jaminan",
                rupiah(summary["deposit_received"] - summary["deposit_refunded"]),
            ),
        ]
    )
    return fields


def payment_receipt_details(
    transaction: DatabaseRow, payment: DatabaseRow
) -> list[tuple[str, str]]:
    return [
        ("Nomor transaksi", transaction["code"]),
        ("Nomor nota", f"{transaction['code']}-BAY-{payment['id']:06d}"),
        ("Penyewa", transaction["customer_name"]),
        ("Telepon", transaction["customer_phone"]),
        ("Jenis pencatatan", payment["kind"]),
        ("Tanggal", format_date(payment["paid_at"])),
        ("Metode", payment["method"]),
        ("Catatan", payment["note"] or "—"),
        ("Nominal", rupiah(payment["amount"])),
    ]


def render_transactions() -> None:
    if current_role() not in {"Petugas", "Kepala"}:
        st.error("Laporan hanya dapat diakses oleh Petugas atau Kepala.")
        return
    render_page_heading(
        "Laporan",
        "Telusuri riwayat penyewaan, status, dan rincian perlengkapan.",
    )
    transactions = load_transactions()
    if not transactions:
        with st.container(key="page_panel_transaction_empty"):
            st.info("Belum ada transaksi. Buat transaksi pertama melalui menu Transaksi.")
        return

    with st.container(key="page_panel_transaction_filters"):
        st.markdown(
            '<div class="section-heading">Cari & filter riwayat transaksi</div>',
            unsafe_allow_html=True,
        )
        search_col, status_col = st.columns((2, 1))
        with search_col:
            search = st.text_input(
                "Cari transaksi",
                placeholder="Kode transaksi, nama, atau nomor telepon",
            )
        with status_col:
            selected_status = st.selectbox(
                "Filter status",
                [
                    "Semua status",
                    "Akan datang",
                    "Sedang disewa",
                    "Terlambat",
                    "Dikembalikan",
                    "Dibatalkan",
                ],
            )
        period_start_col, period_end_col = st.columns(2)
        with period_start_col:
            period_start = st.date_input(
                "Dari tanggal sewa",
                value=date.today().replace(day=1),
                key="report_period_start",
            )
        with period_end_col:
            period_end = st.date_input(
                "Sampai tanggal sewa",
                value=date.today(),
                key="report_period_end",
            )
    if period_start > period_end:
        st.error("Tanggal awal periode tidak boleh melewati tanggal akhir.")
        return
    visible = [
        row
        for row in filter_transactions_by_period(
            transactions, period_start, period_end
        )
        if transaction_matches_search(row, search)
        and (
            selected_status == "Semua status"
            or transaction_status(row) == selected_status
        )
    ]

    if not visible:
        st.info("Tidak ada transaksi yang cocok dengan pencarian atau filter ini.")
        return

    table = [
        {
            "Kode": row["code"],
            "Penyewa": row["customer_name"],
            "Telepon": row["customer_phone"],
            "Tanggal sewa": format_date(row["rent_date"]),
            "Rencana kembali": format_date(row["due_date"]),
            "Total sewa": rupiah(row["total"]),
            "Denda": rupiah(row["fine"]),
            "Metode pembayaran": row["payment_methods"] or "—",
            "Nominal dibayar": rupiah(row["payment_total"]),
            "Sisa tagihan": rupiah(
                max(0, row["total"] + row["fine"] - row["payment_total"])
            ),
            "Pembuat": row["created_by"] or "Tidak tercatat",
            "Pembatal": row["cancelled_by"] or "—",
            "Waktu pembatalan": (
                format_date(row["cancelled_at"]) if row["cancelled_at"] else "—"
            ),
            "Alasan pembatalan": row["cancellation_note"] or "—",
            "Status": transaction_status(row),
            "Status pembayaran": report_payment_status(
                row["payment_total"], row["total"], row["fine"]
            ),
        }
        for row in visible
    ]
    transaction_labels = {
        row["id"]: f"{row['code']} — {row['customer_name']} ({transaction_status(row)})"
        for row in visible
    }
    list_tab, details_tab = st.tabs(["Daftar transaksi", "Rincian & nota"])
    with list_tab:
        with st.container(key="page_panel_transaction_list"):
            st.markdown(
                '<div class="section-heading">Riwayat transaksi</div>',
                unsafe_allow_html=True,
            )
            summary_table = [
                {
                    "Kode": row["code"],
                    "Penyewa": row["customer_name"],
                    "Periode": (
                        f"{format_date(row['rent_date'])} — "
                        f"{format_date(row['due_date'])}"
                    ),
                    "Tagihan": rupiah(row["total"] + row["fine"]),
                    "Metode pembayaran": row["payment_methods"] or "—",
                    "Nominal dibayar": rupiah(row["payment_total"]),
                    "Pembuat": row["created_by"] or "Tidak tercatat",
                    "Pembatal": row["cancelled_by"] or "—",
                    "Waktu pembatalan": (
                        format_date(row["cancelled_at"]) if row["cancelled_at"] else "—"
                    ),
                    "Alasan pembatalan": row["cancellation_note"] or "—",
                    "Sisa tagihan": rupiah(
                        max(0, row["total"] + row["fine"] - row["payment_total"])
                    ),
                    "Status": transaction_status(row),
                    "Status pembayaran": report_payment_status(
                        row["payment_total"], row["total"], row["fine"]
                    ),
                }
                for row in visible
            ]
            st.dataframe(
                style_status_columns(
                    summary_table, ["Status", "Status pembayaran"]
                ),
                hide_index=True,
                width="stretch",
            )
            st.caption(
                "Kontak dan rincian denda tersedia pada Rincian & nota. "
                "Transaksi tanpa catatan pembayaran ditandai Belum dicatat; "
                "metode dan nominal mengikuti riwayat pencatatan. "
                "File CSV memuat data transaksi lengkap."
            )
            csv_buffer = io.StringIO()
            writer = csv.DictWriter(csv_buffer, fieldnames=table[0].keys())
            writer.writeheader()
            writer.writerows(table)
            st.download_button(
                "Unduh riwayat CSV",
                data=csv_buffer.getvalue(),
                file_name="riwayat_inhara_camp.csv",
                mime="text/csv",
            )
    with details_tab:
        transaction_id = st.selectbox(
            "Pilih transaksi untuk rincian dan nota",
            options=list(transaction_labels),
            format_func=lambda value: transaction_labels[value],
            key="report_details_transaction",
        )
        transaction = next(row for row in visible if row["id"] == transaction_id)
        render_transaction_details(transaction)
        rental_pdf, rental_jpg = build_receipt_images(
            "Nota transaksi",
            transaction["code"],
            rental_receipt_details(transaction),
        )
        download_cols = st.columns(2)
        download_cols[0].download_button(
            "Unduh nota transaksi (PDF)",
            data=rental_pdf,
            file_name=f"nota_transaksi_{transaction['code']}.pdf",
            mime="application/pdf",
            key=f"download_rental_receipt_pdf_{transaction_id}",
            width="stretch",
        )
        download_cols[1].download_button(
            "Unduh nota transaksi (JPG)",
            data=rental_jpg,
            file_name=f"nota_transaksi_{transaction['code']}.jpg",
            mime="image/jpeg",
            key=f"download_rental_receipt_jpg_{transaction_id}",
            width="stretch",
        )
        if transaction["returned_at"]:
            st.success(
                f"Dikembalikan pada {format_date(transaction['returned_at'])} · "
                f"Denda: {rupiah(transaction['fine'])}"
            )
        if transaction["status"] == "Dibatalkan":
            st.warning(
                f"Transaksi dibatalkan pada {format_date(transaction['cancelled_at'])}. "
                f"Alasan: {transaction['cancellation_note']}"
            )
        elif transaction["status"] != "Selesai" and is_kepala():
            with st.expander("Batalkan transaksi", expanded=False):
                can_cancel = (
                    date.fromisoformat(transaction["rent_date"]) > date.today()
                )
                if not can_cancel:
                    st.info(
                        "Transaksi hanya dapat dibatalkan sebelum tanggal sewa dimulai."
                    )
                st.warning(
                    "Transaksi dan notanya tetap tersimpan dalam riwayat. "
                    "Catatan pembayaran yang sudah ada tidak dihapus."
                )
                cancellation_note = st.text_area(
                    "Alasan pembatalan",
                    key=f"cancellation_note_{transaction_id}",
                )
                confirm_cancel = st.checkbox(
                    "Saya yakin ingin membatalkan transaksi ini.",
                    key=f"confirm_cancel_transaction_{transaction_id}",
                )
                if st.button(
                    "Batalkan transaksi",
                    disabled=not (
                        can_cancel and confirm_cancel and cancellation_note.strip()
                    ),
                    key=f"cancel_transaction_{transaction_id}",
                ):
                    try:
                        cancel_transaction(
                            transaction_id,
                            cancellation_note,
                            st.session_state["role"],
                        )
                        st.success("Transaksi dibatalkan dan tetap tersimpan di riwayat.")
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))


def render_payments() -> None:
    transactions = load_transactions()
    st.markdown(
        '<div class="section-heading">Pembayaran dan uang jaminan</div>',
        unsafe_allow_html=True,
    )
    payment_search = st.text_input(
        "Cari transaksi untuk pembayaran",
        placeholder="Kode transaksi, nama, atau nomor telepon",
        key="transaction_payment_search",
    )
    payment_transactions = filter_payment_transactions(
        transactions, payment_search
    )
    if not payment_transactions:
        st.info(
            "Tidak ada transaksi yang memerlukan pencatatan pembayaran "
            "atau pengembalian jaminan."
        )
        return

    payment_transaction_labels = {
        row["id"]: (
            f"{row['code']} — {row['customer_name']} "
            f"({transaction_status(row)})"
        )
        for row in payment_transactions
    }
    payment_selection_key = "transaction_payment_selection"
    if st.session_state.get(payment_selection_key) not in payment_transaction_labels:
        st.session_state[payment_selection_key] = next(iter(payment_transaction_labels))
    payment_transaction_id = st.selectbox(
        "Pilih transaksi untuk pembayaran",
        options=list(payment_transaction_labels),
        format_func=lambda value: payment_transaction_labels[value],
        key=payment_selection_key,
    )
    payment_transaction = next(
        row
        for row in payment_transactions
        if row["id"] == payment_transaction_id
    )
    render_payment_tracking(payment_transaction)


def render_returns() -> None:
    transactions = load_transactions()
    pending = [
        row
        for row in transactions
        if row["status"] not in {"Selesai", "Dibatalkan"}
    ]
    if not pending:
        with st.container(key="page_panel_returns_empty"):
            st.success("Tidak ada transaksi yang menunggu pengembalian.")
        return

    labels = {
        row["id"]: (
            f"{row['code']} — {row['customer_name']} "
            f"({transaction_status(row)})"
        )
        for row in pending
    }
    with st.container(key="page_panel_return_selection"):
        st.markdown('<div class="section-heading">01 · Pilih transaksi</div>', unsafe_allow_html=True)
        transaction_id = st.selectbox(
            "Pilih transaksi untuk diproses",
            options=list(labels),
            format_func=lambda value: labels[value],
        )
    transaction = next(row for row in pending if row["id"] == transaction_id)
    render_transaction_details(transaction)

    units = load_transaction_unit_rows(transaction_id)
    pending_units = [unit for unit in units if unit["returned_at"] is None]
    if not pending_units:
        st.success("Semua unit sudah dikembalikan.")
        return

    rent_date = date.fromisoformat(transaction["rent_date"])
    if rent_date > date.today():
        st.info("Pengembalian dapat dicatat mulai tanggal sewa.")
        return

    unit_labels = {
        unit["id"]: f'{unit["unit_code"]} — {unit["equipment_name"]}'
        for unit in pending_units
    }
    with st.container(key="page_panel_return_form"):
        st.markdown('<div class="section-heading">02 · Catat pengembalian</div>', unsafe_allow_html=True)
        st.markdown(
            '<p class="section-description">Pilih unit yang kembali. Denda '
            'dihitung per unit jika terlambat.</p>',
            unsafe_allow_html=True,
        )
        with st.form(f"return_{transaction_id}"):
            selected_unit_ids = st.multiselect(
                "Unit yang dikembalikan",
                options=list(unit_labels),
                default=list(unit_labels),
                format_func=lambda value: unit_labels[value],
                key=f"return_units_{transaction_id}",
            )
            actual_return = st.date_input(
                "Tanggal pengembalian aktual",
                value=date.today(),
                min_value=rent_date,
                max_value=date.today(),
            )
            submitted = st.form_submit_button("Catat pengembalian", type="primary")
    if submitted:
        try:
            fine = return_transaction_units(
                transaction_id,
                selected_unit_ids,
                actual_return,
                actor_role=current_role(),
            )
            st.success(
                f"{len(selected_unit_ids)} unit berhasil dikembalikan. "
                f"Denda unit yang dipilih: {rupiah(fine)} "
                f"(20% tarif harian per unit untuk setiap hari keterlambatan)."
            )
            st.rerun()
        except ValueError as error:
            st.error(str(error))


def render_rental_workflow() -> None:
    if current_role() not in {"Petugas", "Kepala"}:
        st.error("Transaksi hanya dapat diakses oleh Petugas atau Kepala.")
        return
    render_page_heading(
        "Transaksi",
        "Catat penyewaan, pembayaran, dan pengembalian alat dalam satu menu.",
    )
    rental_tab, return_tab, payment_tab = st.tabs(
        ["Penyewaan", "Pengembalian", "Pembayaran"]
    )
    with rental_tab:
        render_new_rental()
    with return_tab:
        render_returns()
    with payment_tab:
        render_payments()


def set_main_menu(menu_page: str) -> None:
    st.session_state["main_menu"] = menu_page


def render_password_change() -> None:
    with st.expander("Ganti password"):
        st.caption("Password baru minimal 12 karakter.")
        with st.form("change_own_password"):
            current_password = st.text_input("Password saat ini", type="password")
            new_password = st.text_input("Password baru", type="password")
            confirmation = st.text_input(
                "Ulangi password baru", type="password"
            )
            submitted = st.form_submit_button("Simpan password")
        if submitted:
            try:
                change_user_password(
                    int(st.session_state["user_id"]),
                    current_password,
                    new_password,
                    confirmation,
                    int(st.session_state["user_id"]),
                )
                st.success("Password berhasil diperbarui.")
            except ValueError as error:
                st.error(str(error))


def main() -> None:
    st.set_page_config(
        page_title="INHARA CAMP | Administrasi",
        layout="wide",
    )
    add_page_style()
    database_url = get_database_url()
    try:
        init_db(seed_simulation=True)
    except (psycopg.Error, sqlite3.Error, RuntimeError) as error:
        st.error(f"Inisialisasi database gagal: {error}")
        st.stop()
    if not authenticate_user_session():
        return

    if not database_url:
        try:
            create_daily_backup()
        except (OSError, sqlite3.Error) as error:
            st.error(f"Backup database otomatis gagal dibuat: {error}")

    with st.sidebar:
        st.markdown(
            f"""
            <div class="brand-card">
                <div class="brand-logo-wrap">
                    <img class="brand-logo" src="{logo_data_uri()}" alt="Logo Inhara Camp">
                </div>
                <div class="brand-caption">ADMINISTRASI PENYEWAAN</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if is_owner():
            pages = ["Dasbor Owner"]
        elif current_role() == "Petugas":
            pages = ["Ringkasan", "Inventaris", "Transaksi", "Laporan"]
        else:
            pages = [
                "Ringkasan",
                "Inventaris",
                "Identitas penyewa",
                "Transaksi",
                "Laporan",
                "Pengguna & audit",
            ]
        default_page = "Dasbor Owner" if is_owner() else "Ringkasan"
        page = st.session_state.get("main_menu", default_page)
        if page in {"Data alat", "Kategori alat"}:
            page = "Inventaris"
            st.session_state["main_menu"] = page
        elif page == "Pengembalian":
            page = "Transaksi"
            st.session_state["main_menu"] = page
        if page not in pages:
            page = default_page
            st.session_state["main_menu"] = page
        for menu_page in pages:
            st.button(
                menu_page,
                key=f"nav_{menu_page}",
                type="primary" if page == menu_page else "secondary",
                width="stretch",
                on_click=set_main_menu,
                args=(menu_page,),
            )
        st.divider()
        st.caption(
            f"{st.session_state['username']} · {st.session_state['role']}"
        )
        render_password_change()
        if st.button("Keluar", width="stretch"):
            for key in ("user_id", "username", "role"):
                st.session_state.pop(key, None)
            st.rerun()
        st.caption(
            "Data tersimpan di PostgreSQL."
            if database_url
            else "Data tersimpan di SQLite lokal."
        )
        if not database_url:
            st.caption(
                "Backup harian disimpan di folder backups (maks. 30 file)."
            )

    with st.container(key="app_surface"):
        if page == "Dasbor Owner":
            render_owner_dashboard()
        elif page == "Ringkasan":
            render_dashboard()
        elif page == "Inventaris":
            render_inventory()
        elif page == "Identitas penyewa":
            render_customers()
        elif page == "Transaksi":
            render_rental_workflow()
        elif page == "Laporan":
            render_transactions()
        elif page == "Pengguna & audit":
            render_user_management()
        render_project_identity()


if __name__ == "__main__":
    main()
