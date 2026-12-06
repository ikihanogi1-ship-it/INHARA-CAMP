import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import app
from app import available_stock, calculate_fine, rental_days


class RentalCalculationTests(unittest.TestCase):
    def test_password_hash_verifies_password_without_storing_plaintext(self):
        password = "camping-password-2026"
        stored_hash = app.hash_password(password)

        self.assertNotEqual(stored_hash, password)
        self.assertTrue(app.verify_password_hash(password, stored_hash))
        self.assertFalse(app.verify_password_hash("wrong-password", stored_hash))
        self.assertFalse(app.verify_password_hash(password, "invalid-hash"))

    def test_same_day_rental_is_charged_for_one_day(self):
        self.assertEqual(rental_days(date(2026, 11, 10), date(2026, 11, 10)), 1)

    def test_duration_matches_planned_return_date_difference(self):
        self.assertEqual(rental_days(date(2026, 11, 10), date(2026, 11, 13)), 3)

    def test_late_fee_is_twenty_percent_per_unit_per_late_day(self):
        self.assertEqual(calculate_fine(2, 2, 100000), 80000)

    def test_transaction_period_filter_includes_both_boundary_dates(self):
        transactions = [
            {"rent_date": "2026-11-09"},
            {"rent_date": "2026-11-10"},
            {"rent_date": "2026-11-12"},
        ]

        result = app.filter_transactions_by_period(
            transactions, date(2026, 11, 10), date(2026, 11, 12)
        )

        self.assertEqual(
            result, [{"rent_date": "2026-11-10"}, {"rent_date": "2026-11-12"}]
        )

    def test_transaction_period_filter_rejects_reversed_dates(self):
        with self.assertRaises(ValueError):
            app.filter_transactions_by_period(
                [], date(2026, 11, 12), date(2026, 11, 10)
            )

    def test_availability_accounts_for_overlapping_rentals(self):
        bookings = [
            (date(2026, 11, 10), date(2026, 11, 13), None, 2),
            (date(2026, 11, 12), date(2026, 11, 15), None, 1),
        ]
        self.assertEqual(
            available_stock(
                4, date(2026, 11, 11), date(2026, 11, 14), bookings
            ),
            1,
        )

    def test_returned_equipment_is_available_after_actual_return(self):
        bookings = [
            (
                date(2026, 11, 10),
                date(2026, 11, 15),
                date(2026, 11, 12),
                2,
            )
        ]
        self.assertEqual(
            available_stock(
                2, date(2026, 11, 12), date(2026, 11, 14), bookings
            ),
            0,
        )
        self.assertEqual(
            available_stock(
                2, date(2026, 11, 13), date(2026, 11, 14), bookings
            ),
            2,
        )


class RentalDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.original_db_path = app.DB_PATH
        app.DB_PATH = Path(self.temp_dir.name) / "test.db"
        self.bootstrap_admin_patch = patch.object(
            app, "bootstrap_admin_credentials", return_value=None
        )
        self.bootstrap_admin_patch.start()
        app.init_db()
        with app.connect_db() as connection:
            self.equipment_id = connection.execute(
                "SELECT id FROM equipment WHERE equipment_name = 'Tenda 4 Orang'"
            ).fetchone()["id"]
            app.sync_equipment_units(connection, self.equipment_id, 4)
            connection.execute(
                "UPDATE equipment SET stock = 4 WHERE id = ?",
                (self.equipment_id,),
            )

    def tearDown(self):
        self.bootstrap_admin_patch.stop()
        app.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def make_rental(
        self,
        start,
        due,
        quantity=1,
        phone="08123456789",
        initial_payment=None,
        payment_type="DP",
    ):
        if initial_payment is None:
            with app.connect_db() as connection:
                daily_rate = connection.execute(
                    "SELECT daily_rate FROM equipment WHERE id = ?",
                    (self.equipment_id,),
                ).fetchone()["daily_rate"]
            total = daily_rate * app.rental_days(start, due) * quantity
            initial_payment = app.minimum_down_payment(total)
        return app.save_rental(
            "Penyewa Uji",
            "Alamat Uji",
            phone,
            start,
            due,
            {self.equipment_id: quantity},
            initial_payment,
            "Tunai",
            payment_type,
        )

    def test_stock_receipt_updates_inventory_units_and_history(self):
        with app.connect_db() as connection:
            initial_stock = connection.execute(
                "SELECT stock FROM equipment WHERE id = ?", (self.equipment_id,)
            ).fetchone()["stock"]

        receipt_code = app.save_stock_receipt(
            date.today(), "Nota pembelian 001", {self.equipment_id: 3}
        )

        with app.connect_db() as connection:
            equipment = connection.execute(
                "SELECT stock FROM equipment WHERE id = ?", (self.equipment_id,)
            ).fetchone()
            active_units = connection.execute(
                "SELECT COUNT(*) FROM equipment_units "
                "WHERE equipment_id = ? AND is_active = 1",
                (self.equipment_id,),
            ).fetchone()[0]
        receipt_rows = app.load_stock_receipt_rows()

        self.assertEqual(receipt_code, "MSK000001")
        self.assertEqual(equipment["stock"], initial_stock + 3)
        self.assertEqual(active_units, initial_stock + 3)
        self.assertEqual(receipt_rows[0]["code"], receipt_code)
        self.assertEqual(receipt_rows[0]["quantity"], 3)
        self.assertEqual(receipt_rows[0]["note"], "Nota pembelian 001")

    def test_stock_receipt_requires_a_note_and_does_not_change_stock(self):
        with self.assertRaises(ValueError):
            app.save_stock_receipt(date.today(), "  ", {self.equipment_id: 2})

        with app.connect_db() as connection:
            stock = connection.execute(
                "SELECT stock FROM equipment WHERE id = ?", (self.equipment_id,)
            ).fetchone()["stock"]
            receipts = connection.execute(
                "SELECT COUNT(*) FROM stock_receipts"
            ).fetchone()[0]

        self.assertEqual(stock, 4)
        self.assertEqual(receipts, 0)

    def test_first_admin_is_seeded_with_a_password_hash(self):
        bootstrap_password = "initial-admin-password-2026"
        with patch.object(
            app,
            "bootstrap_admin_credentials",
            return_value=("admin", bootstrap_password),
        ):
            app.init_db()

        with app.connect_db() as connection:
            admin = connection.execute(
                "SELECT username, password_hash, role FROM users WHERE username = ?",
                ("admin",),
            ).fetchone()

        self.assertIsNotNone(admin)
        self.assertEqual(admin["role"], "Admin")
        self.assertNotEqual(admin["password_hash"], bootstrap_password)
        self.assertTrue(
            app.verify_password_hash(bootstrap_password, admin["password_hash"])
        )

    def test_user_password_change_and_audit_log(self):
        app.create_user_account(
            "AdminUji", "admin-password-2026", actor_role="Admin"
        )
        admin = next(
            user for user in app.load_user_rows() if user["username"] == "adminuji"
        )
        with patch.object(app, "current_user_id", return_value=admin["id"]):
            app.create_user_account(
                "AdminDua",
                "second-admin-password-2026",
                actor_role="Admin",
            )
        second_admin = next(
            user for user in app.load_user_rows() if user["username"] == "admindua"
        )
        self.assertIsNotNone(
            app.authenticate_user("  ADMINDUA ", "second-admin-password-2026")
        )
        self.assertIsNone(app.authenticate_user("adminDua", "wrong-password"))

        with patch.object(app, "current_user_id", return_value=second_admin["id"]):
            app.change_user_password(
                second_admin["id"],
                "second-admin-password-2026",
                "new-admin-password-2026",
                "new-admin-password-2026",
                actor_user_id=second_admin["id"],
            )

        with app.connect_db() as connection:
            stored_hash = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?",
                (second_admin["id"],),
            ).fetchone()["password_hash"]
        audit_rows = app.load_audit_rows()
        self.assertTrue(
            app.verify_password_hash("new-admin-password-2026", stored_hash)
        )
        self.assertFalse(app.verify_password_hash("second-admin-password-2026", stored_hash))
        self.assertTrue(
            any(
                row["action"] == "buat akun Admin" and row["username"] == "adminuji"
                for row in audit_rows
            )
        )
        self.assertTrue(
            any(
                row["action"] == "ganti password" and row["username"] == "admindua"
                for row in audit_rows
            )
        )
        app.set_user_active(second_admin["id"], False, actor_role="Admin")
        self.assertIsNone(
            app.authenticate_user("admindua", "new-admin-password-2026")
        )

    def test_only_admin_can_manage_accounts_and_last_admin_is_protected(self):
        app.create_user_account(
            "adminuji", "admin-password-2026", actor_role="Admin"
        )
        app.create_user_account(
            "adminlain", "another-admin-password-2026", actor_role="Admin"
        )
        second_admin = next(
            user for user in app.load_user_rows() if user["username"] == "adminlain"
        )
        admin = next(
            user for user in app.load_user_rows() if user["username"] == "adminuji"
        )

        with self.assertRaisesRegex(ValueError, "Hanya Admin"):
            app.create_user_account(
                "bukanadmin",
                "not-an-admin-password-2026",
                actor_role="NonAdmin",
            )
        app.set_user_active(admin["id"], False, actor_role="Admin")
        with self.assertRaisesRegex(ValueError, "Admin aktif"):
            app.set_user_active(second_admin["id"], False, actor_role="Admin")

    def test_legacy_non_admin_accounts_are_deactivated_during_migration(self):
        with app.connect_db() as connection:
            connection.execute("PRAGMA ignore_check_constraints = ON")
            connection.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, created_at)
                VALUES ('oldstaff', 'legacy-hash', 'Petugas', 1, '2026-12-01')
                """
            )
            connection.execute("PRAGMA ignore_check_constraints = OFF")

        app.init_db()

        with app.connect_db() as connection:
            user = connection.execute(
                "SELECT role, is_active FROM users WHERE username = 'oldstaff'"
            ).fetchone()
        self.assertEqual(user["role"], "Admin")
        self.assertEqual(user["is_active"], 0)

    def test_legacy_role_constraint_is_migrated_without_breaking_audit_links(self):
        with TemporaryDirectory() as temp_dir:
            legacy_path = Path(temp_dir) / "legacy-users.db"
            connection = sqlite3.connect(legacy_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('Admin', 'Petugas')),
                    is_active INTEGER NOT NULL DEFAULT 1
                        CHECK (is_active IN (0, 1)),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    action TEXT NOT NULL
                );
                INSERT INTO users
                    (id, username, password_hash, role, is_active, created_at)
                VALUES
                    (1, 'admin', 'hash', 'Admin', 1, '2026-12-01'),
                    (2, 'oldstaff', 'hash', 'Petugas', 1, '2026-12-01');
                INSERT INTO audit_log (actor_user_id, action)
                VALUES (2, 'legacy action');
                """
            )

            app.migrate_single_admin_role(connection)

            migrated_user = connection.execute(
                "SELECT role, is_active FROM users WHERE id = 2"
            ).fetchone()
            schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
            ).fetchone()["sql"]
            audit_actor = connection.execute(
                "SELECT actor_user_id FROM audit_log WHERE id = 1"
            ).fetchone()["actor_user_id"]
            foreign_key_errors = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            connection.close()

        self.assertEqual(migrated_user["role"], "Admin")
        self.assertEqual(migrated_user["is_active"], 0)
        self.assertNotIn("Petugas", schema)
        self.assertEqual(audit_actor, 2)
        self.assertEqual(foreign_key_errors, [])

    def test_default_camping_catalog_is_seeded_once_without_resetting_existing_item(self):
        with app.connect_db() as connection:
            connection.execute(
                "UPDATE equipment SET stock = 8, daily_rate = 65000 WHERE id = ?",
                (self.equipment_id,),
            )
        app.init_db()
        app.init_db()

        with app.connect_db() as connection:
            categories = connection.execute(
                "SELECT COUNT(*) FROM categories"
            ).fetchone()[0]
            equipment_count = connection.execute(
                "SELECT COUNT(*) FROM equipment"
            ).fetchone()[0]
            current_tent = connection.execute(
                "SELECT stock, daily_rate FROM equipment WHERE id = ?",
                (self.equipment_id,),
            ).fetchone()
            catalog_marker = connection.execute(
                "SELECT value FROM app_settings WHERE key = 'default_catalog_version'"
            ).fetchone()["value"]
        self.assertEqual(categories, len(app.DEFAULT_CATEGORIES))
        self.assertEqual(equipment_count, len(app.DEFAULT_EQUIPMENT))
        self.assertEqual(tuple(current_tent), (8, 65000))
        self.assertEqual(catalog_marker, app.DEFAULT_CATALOG_VERSION)

    def test_removed_seed_item_is_not_recreated_after_catalog_migration(self):
        with app.connect_db() as connection:
            connection.execute(
                "DELETE FROM equipment WHERE equipment_name = 'Kompas'"
            )

        app.init_db()

        with app.connect_db() as connection:
            item = connection.execute(
                "SELECT id FROM equipment WHERE equipment_name = 'Kompas'"
            ).fetchone()
        self.assertIsNone(item)

    def test_equipment_views_use_category_without_a_separate_type(self):
        stock = app.load_stock_summary(date(2026, 11, 10))
        units = app.load_equipment_unit_rows(date(2026, 11, 10))
        tent_stock = next(
            item for item in stock if item["Nama alat"] == "Tenda 4 Orang"
        )
        tent_units = [
            item for item in units if item["Nama alat"] == "Tenda 4 Orang"
        ]

        self.assertEqual(tent_stock["Kategori"], "Tenda")
        self.assertNotIn("Jenis alat", tent_stock)
        self.assertTrue(tent_units)
        self.assertEqual(tent_units[0]["Kategori"], "Tenda")
        self.assertNotIn("Jenis alat", tent_units[0])

    def test_legacy_equipment_type_column_is_migrated_without_losing_units(self):
        original_db_path = app.DB_PATH
        with TemporaryDirectory() as temp_dir:
            app.DB_PATH = Path(temp_dir) / "legacy.db"
            try:
                with app.connect_db() as connection:
                    connection.executescript(
                        """
                        CREATE TABLE categories (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            code TEXT NOT NULL UNIQUE,
                            name TEXT NOT NULL UNIQUE,
                            description TEXT NOT NULL DEFAULT ''
                        );
                        INSERT INTO categories (code, name) VALUES ('KAT001', 'Tenda');
                        CREATE TABLE equipment (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            code TEXT NOT NULL UNIQUE,
                            name TEXT NOT NULL UNIQUE,
                            equipment_name TEXT NOT NULL DEFAULT '',
                            category_id INTEGER NOT NULL REFERENCES categories(id),
                            stock INTEGER NOT NULL CHECK (stock >= 0),
                            daily_rate INTEGER NOT NULL CHECK (daily_rate >= 0)
                        );
                        INSERT INTO equipment
                            (code, name, equipment_name, category_id, stock, daily_rate)
                        VALUES ('ALT001', 'Tenda dome', 'Tenda 4 Orang', 1, 1, 50000);
                        CREATE TABLE equipment_units (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            equipment_id INTEGER NOT NULL
                                REFERENCES equipment(id) ON DELETE CASCADE,
                            unit_number INTEGER NOT NULL CHECK (unit_number >= 1),
                            unit_code TEXT NOT NULL UNIQUE,
                            is_active INTEGER NOT NULL DEFAULT 1
                                CHECK (is_active IN (0, 1)),
                            UNIQUE (equipment_id, unit_number)
                        );
                        INSERT INTO equipment_units
                            (equipment_id, unit_number, unit_code)
                        VALUES (1, 1, 'ALT001-001');
                        """
                    )

                app.init_db()
                with app.connect_db() as connection:
                    columns = {
                        row["name"]
                        for row in connection.execute(
                            "PRAGMA table_info(equipment)"
                        )
                    }
                    equipment = connection.execute(
                        "SELECT code, equipment_name, stock FROM equipment"
                    ).fetchone()
                    unit = connection.execute(
                        "SELECT equipment_id, unit_code FROM equipment_units"
                    ).fetchone()
                    foreign_key_errors = connection.execute(
                        "PRAGMA foreign_key_check"
                    ).fetchall()
                self.assertNotIn("name", columns)
                self.assertEqual(
                    tuple(equipment), ("ALT001", "Tenda 4 Orang", 1)
                )
                self.assertEqual(tuple(unit), (1, "ALT001-001"))
                self.assertEqual(foreign_key_errors, [])
            finally:
                app.DB_PATH = original_db_path

    def test_saving_rental_snapshots_current_rate_and_rejects_overbooking(self):
        first_code = self.make_rental(
            date(2026, 11, 10), date(2026, 11, 13), quantity=3
        )
        self.assertEqual(first_code, "TRX000001")
        with app.connect_db() as connection:
            first = connection.execute(
                """
                SELECT t.total, d.daily_rate
                FROM rental_transactions t
                JOIN rental_details d ON d.transaction_id = t.id
                WHERE t.code = ?
                """,
                (first_code,),
            ).fetchone()
            connection.execute(
                "UPDATE equipment SET daily_rate = 60000 WHERE id = ?",
                (self.equipment_id,),
            )
        self.assertEqual(first["total"], 450000)
        self.assertEqual(first["daily_rate"], 50000)

        with self.assertRaisesRegex(ValueError, "Stok"):
            self.make_rental(
                date(2026, 11, 12),
                date(2026, 11, 14),
                quantity=2,
                phone="08111111111",
            )

    def test_cancelling_future_transaction_preserves_history_and_releases_units(self):
        today = date.today()
        code = self.make_rental(
            today + timedelta(days=2), today + timedelta(days=4)
        )
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        app.cancel_transaction(
            transaction["id"], "Penyewa membatalkan pesanan", actor_role="Admin"
        )

        with app.connect_db() as connection:
            saved = connection.execute(
                """
                SELECT status, cancellation_note, cancelled_at
                FROM rental_transactions WHERE id = ?
                """,
                (transaction["id"],),
            ).fetchone()
            payment_count = connection.execute(
                "SELECT COUNT(*) FROM rental_payments WHERE transaction_id = ?",
                (transaction["id"],),
            ).fetchone()[0]
            detail_count = connection.execute(
                "SELECT COUNT(*) FROM rental_details WHERE transaction_id = ?",
                (transaction["id"],),
            ).fetchone()[0]
        self.assertEqual(saved["status"], "Dibatalkan")
        self.assertEqual(saved["cancellation_note"], "Penyewa membatalkan pesanan")
        self.assertTrue(saved["cancelled_at"])
        self.assertEqual(payment_count, 1)
        self.assertEqual(detail_count, 1)
        self.assertEqual(
            app.transaction_status(
                next(row for row in app.load_transactions() if row["code"] == code)
            ),
            "Dibatalkan",
        )
        self.assertEqual(
            app.get_available_stock(
                self.equipment_id,
                today + timedelta(days=2),
                today + timedelta(days=4),
            ),
            4,
        )
        self.assertEqual(
            app.filter_payment_transactions(app.load_transactions(), ""), []
        )

    def test_cancelling_transaction_requires_reason_and_precedes_rental_date(self):
        today = date.today()
        code = self.make_rental(today, today)
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        with self.assertRaisesRegex(ValueError, "sebelum tanggal sewa"):
            app.cancel_transaction(
                transaction["id"], "Batal", actor_role="Admin"
            )
        with self.assertRaisesRegex(ValueError, "Alasan pembatalan"):
            app.cancel_transaction(
                transaction["id"] + 999, "  ", actor_role="Admin"
            )

    def test_staff_cannot_cancel_transaction(self):
        today = date.today()
        code = self.make_rental(today + timedelta(days=2), today + timedelta(days=4))
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )

        with self.assertRaisesRegex(ValueError, "Hanya Admin"):
            app.cancel_transaction(
                transaction["id"], "Tidak bisa", actor_role="NonAdmin"
            )

    def test_saving_rental_requires_and_records_minimum_fifty_percent_down_payment(self):
        today = date.today()
        with self.assertRaisesRegex(ValueError, "DP minimal 50%"):
            self.make_rental(today, today, initial_payment=24999)
        with self.assertRaisesRegex(ValueError, "tidak boleh melebihi total"):
            self.make_rental(today, today, initial_payment=50001)

        with app.connect_db() as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM rental_transactions"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM customers"
                ).fetchone()[0],
                0,
            )

        code = self.make_rental(today, today, initial_payment=25000)
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        self.assertEqual(transaction["payment_total"], 25000)
        self.assertEqual(transaction["payment_methods"], "Tunai")
        self.assertEqual(
            app.report_payment_status(
                transaction["payment_total"],
                transaction["total"],
                transaction["fine"],
            ),
            "DP",
        )
        self.assertEqual(
            app.payment_status(
                transaction["payment_total"],
                transaction["total"],
                transaction["fine"],
            ),
            "Belum lunas",
        )
        self.assertEqual(app.payment_status(50000, 50000, 0), "Lunas")
        with app.connect_db() as connection:
            initial_payment = connection.execute(
                """
                SELECT kind, amount, paid_at, method, note
                FROM rental_payments WHERE transaction_id = ?
                """,
                (transaction["id"],),
            ).fetchone()
        self.assertEqual(
            tuple(initial_payment),
            ("Pembayaran", 25000, today.isoformat(), "Tunai", "DP awal"),
        )

    def test_saving_rental_as_paid_requires_and_records_full_total(self):
        today = date.today()
        with self.assertRaisesRegex(ValueError, "harus sama dengan total"):
            self.make_rental(
                today, today, initial_payment=25000, payment_type="Lunas"
            )

        with app.connect_db() as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM rental_transactions"
                ).fetchone()[0],
                0,
            )

        code = self.make_rental(
            today, today, initial_payment=50000, payment_type="Lunas"
        )
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        self.assertEqual(transaction["payment_total"], transaction["total"])
        self.assertEqual(
            app.payment_status(
                transaction["payment_total"],
                transaction["total"],
                transaction["fine"],
            ),
            "Lunas",
        )
        with app.connect_db() as connection:
            payment = connection.execute(
                """
                SELECT amount, method, note
                FROM rental_payments WHERE transaction_id = ?
                """,
                (transaction["id"],),
            ).fetchone()
        self.assertEqual(tuple(payment), (50000, "Tunai", "Pelunasan"))

    def test_return_records_late_fee(self):
        today = date.today()
        code = self.make_rental(
            today - timedelta(days=5), today - timedelta(days=2)
        )
        with app.connect_db() as connection:
            transaction = connection.execute(
                "SELECT * FROM rental_transactions WHERE code = ?", (code,)
            ).fetchone()

        fine = app.return_transaction(transaction, today)
        self.assertEqual(fine, 20000)
        with app.connect_db() as connection:
            saved = connection.execute(
                "SELECT status, returned_at, fine FROM rental_transactions WHERE code = ?",
                (code,),
            ).fetchone()
        self.assertEqual(saved["status"], "Selesai")
        self.assertEqual(saved["returned_at"], today.isoformat())
        self.assertEqual(saved["fine"], 20000)

    def test_partial_returns_release_units_and_accumulate_fines(self):
        today = date.today()
        code = self.make_rental(
            today - timedelta(days=5),
            today - timedelta(days=2),
            quantity=3,
        )
        with app.connect_db() as connection:
            transaction = connection.execute(
                "SELECT id, status FROM rental_transactions WHERE code = ?", (code,)
            ).fetchone()
        unit_ids = [
            unit["id"] for unit in app.load_transaction_unit_rows(transaction["id"])
        ]

        self.assertEqual(
            app.return_transaction_units(transaction["id"], unit_ids[:1], today),
            20000,
        )
        with app.connect_db() as connection:
            partial = connection.execute(
                "SELECT status, returned_at, fine FROM rental_transactions WHERE id = ?",
                (transaction["id"],),
            ).fetchone()
        self.assertEqual(tuple(partial), ("Aktif", None, 20000))
        self.assertEqual(
            app.get_available_stock(
                self.equipment_id, today + timedelta(days=1), today + timedelta(days=2)
            ),
            2,
        )

        self.assertEqual(
            app.return_transaction_units(transaction["id"], unit_ids[1:], today),
            40000,
        )
        with app.connect_db() as connection:
            completed = connection.execute(
                "SELECT status, returned_at, fine FROM rental_transactions WHERE id = ?",
                (transaction["id"],),
            ).fetchone()
        self.assertEqual(
            tuple(completed), ("Selesai", today.isoformat(), 60000)
        )

    def test_completed_legacy_rentals_backfill_unit_return_dates(self):
        today = date.today()
        code = self.make_rental(today, today)
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        app.return_transaction(transaction, today)
        with app.connect_db() as connection:
            connection.execute("DROP TABLE rental_unit_returns")

        app.init_db()
        units = app.load_transaction_unit_rows(transaction["id"])
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["returned_at"], today.isoformat())
        self.assertEqual(units[0]["fine"], 0)

    def test_payment_ledger_validates_balance_and_deposit_refunds(self):
        today = date.today()
        code = self.make_rental(today, today)
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        with self.assertRaisesRegex(ValueError, "seluruh sisa tagihan"):
            app.record_payment(
                transaction["id"], "Pembayaran", 1000, today, "QRIS", ""
            )
        payment_id = app.record_payment(
            transaction["id"], "Pembayaran", 25000, today, "Tunai", "Pelunasan"
        )
        self.assertIsInstance(payment_id, int)
        with self.assertRaisesRegex(ValueError, "melebihi sisa tagihan"):
            app.record_payment(
                transaction["id"], "Pembayaran", 30001, today, "QRIS", ""
            )
        with self.assertRaisesRegex(ValueError, "Metode pembayaran tidak valid"):
            app.record_payment(
                transaction["id"], "Pembayaran", 1000, today, "Transfer", ""
            )
        app.record_payment(
            transaction["id"], "Uang jaminan", 10000, today, "Tunai", ""
        )
        with self.assertRaisesRegex(ValueError, "setelah semua unit"):
            app.record_payment(
                transaction["id"],
                "Pengembalian jaminan",
                5000,
                today,
                "Tunai",
                "",
            )

        app.return_transaction(transaction, today)
        with self.assertRaisesRegex(ValueError, "seluruh saldo uang jaminan"):
            app.record_payment(
                transaction["id"],
                "Pengembalian jaminan",
                5000,
                today,
                "Tunai",
                "",
            )
        app.record_payment(
            transaction["id"],
            "Pengembalian jaminan",
            10000,
            today,
            "Tunai",
            "Pengembalian seluruh jaminan",
        )
        summary = app.get_payment_summary(transaction["id"])
        self.assertEqual(summary["payment_total"], 50000)
        self.assertEqual(summary["deposit_received"], 10000)
        self.assertEqual(summary["deposit_refunded"], 10000)
        with app.connect_db() as connection:
            payment = connection.execute(
                "SELECT * FROM rental_payments WHERE id = ?", (payment_id,)
            ).fetchone()
        pdf, jpg = app.build_receipt_images(
            f"Nota {payment['kind']}",
            f"{code}-BAY-{payment_id:06d}",
            app.payment_receipt_details(transaction, payment),
        )
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(jpg.startswith(b"\xff\xd8"))
        jpg_image = app.Image.open(app.io.BytesIO(jpg))
        self.assertEqual(jpg_image.format, "JPEG")

    def test_full_settlement_clears_remaining_balance(self):
        today = date.today()
        code = self.make_rental(today, today)
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        remaining = (
            transaction["total"]
            + transaction["fine"]
            - transaction["payment_total"]
        )

        app.record_payment(
            transaction["id"],
            "Pembayaran",
            remaining,
            today,
            "QRIS",
            "Pelunasan tagihan",
        )

        summary = app.get_payment_summary(transaction["id"])
        self.assertEqual(
            summary["payment_total"], transaction["total"] + transaction["fine"]
        )
        self.assertEqual(
            app.payment_status(
                summary["payment_total"],
                transaction["total"],
                transaction["fine"],
            ),
            "Lunas",
        )
        report_row = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        self.assertEqual(report_row["payment_methods"], "Tunai, QRIS")
        self.assertEqual(
            app.report_payment_status(
                report_row["payment_total"],
                report_row["total"],
                report_row["fine"],
            ),
            "Lunas",
        )

    def test_daily_database_backup_is_valid_and_reused_for_same_day(self):
        backup_dir = Path(self.temp_dir.name) / "backups"
        backup_date = date(2026, 11, 11)
        backup_path = app.create_daily_backup(
            app.DB_PATH, backup_dir, backup_date
        )
        self.assertIsNotNone(backup_path)
        connection = app.sqlite3.connect(backup_path)
        try:
            self.assertEqual(
                connection.execute("PRAGMA integrity_check").fetchone()[0],
                "ok",
            )
        finally:
            connection.close()
        self.assertEqual(
            app.create_daily_backup(app.DB_PATH, backup_dir, backup_date),
            backup_path,
        )

    def test_dates_are_formatted_for_localized_display(self):
        self.assertEqual(app.format_date("2026-11-11"), "11-11-2026")

    def test_report_payment_status_identifies_unrecorded_dp_and_full_payments(self):
        self.assertEqual(
            app.report_payment_status(0, 100000, 0), "Belum dicatat"
        )
        self.assertEqual(
            app.report_payment_status(50000, 100000, 0), "DP"
        )
        self.assertEqual(
            app.report_payment_status(100000, 100000, 0), "Lunas"
        )
        self.assertEqual(
            app.report_payment_status(100001, 100000, 0), "Kelebihan bayar"
        )

    def test_payment_picker_excludes_completed_transactions_and_searches(self):
        today = date.today()
        completed_code = self.make_rental(
            today,
            today,
            phone="08111111111",
            initial_payment=50000,
            payment_type="Lunas",
        )
        completed = next(
            row
            for row in app.load_transactions()
            if row["code"] == completed_code
        )
        app.return_transaction(completed, today)

        pending_code = self.make_rental(
            today,
            today,
            phone="08222222222",
            initial_payment=25000,
        )
        transactions = app.load_transactions()
        payment_transactions = app.filter_payment_transactions(transactions, "")

        self.assertNotIn(
            completed["id"], [row["id"] for row in payment_transactions]
        )
        self.assertIn(
            pending_code, [row["code"] for row in payment_transactions]
        )
        searched = app.filter_payment_transactions(
            transactions, pending_code.lower()
        )
        self.assertEqual([row["code"] for row in searched], [pending_code])
        self.assertEqual(app.filter_payment_transactions(transactions, "no match"), [])

    def test_stock_summary_search_matches_equipment_name_and_category(self):
        stock_summary = app.load_stock_summary(date.today())
        first_item = stock_summary[0]

        by_name = app.filter_stock_summary(
            stock_summary, first_item["Nama alat"].casefold()
        )
        by_category = app.filter_stock_summary(
            stock_summary, first_item["Kategori"].casefold()
        )

        self.assertIn(first_item, by_name)
        self.assertIn(first_item, by_category)
        self.assertEqual(app.filter_stock_summary(stock_summary, "no match"), [])

    def test_inventory_equipment_search_matches_code_name_and_category(self):
        with app.connect_db() as connection:
            equipment = connection.execute(
                """
                SELECT e.*, c.name AS category_name
                FROM equipment e
                JOIN categories c ON c.id = e.category_id
                ORDER BY c.name, e.equipment_name
                """
            ).fetchall()
        first_item = equipment[0]

        for search in (
            first_item["code"].lower(),
            first_item["equipment_name"].lower(),
            first_item["category_name"].lower(),
        ):
            matches = app.filter_equipment_rows(equipment, search)
            self.assertIn(first_item["id"], [row["id"] for row in matches])
        self.assertEqual(app.filter_equipment_rows(equipment, "no match"), [])

    def test_receipt_image_includes_customer_content(self):
        code = app.save_rental(
            "<script>alert(1)</script>",
            "<img src=x onerror=alert(1)>",
            "08123456789",
            date.today(),
            date.today(),
            {self.equipment_id: 1},
            25000,
            "Tunai",
        )
        transaction = next(
            row for row in app.load_transactions() if row["code"] == code
        )
        details = app.rental_receipt_details(transaction)
        self.assertTrue(
            any(value == "<script>alert(1)</script>" for _, value in details)
        )
        pdf, jpg = app.build_receipt_images("Nota transaksi", code, details)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(jpg.startswith(b"\xff\xd8"))

    def test_long_receipt_exports_multiple_pdf_pages(self):
        fields = [
            (f"Rincian alat {index}", "Tenda dan perlengkapan camping")
            for index in range(100)
        ]
        pdf, jpg = app.build_receipt_images("Nota transaksi", "TRX000001", fields)
        page_count = len(app.re.findall(rb"/Type\s*/Page\b", pdf))
        self.assertGreater(page_count, 1)
        self.assertIn(f"/Count {page_count}".encode(), pdf)
        self.assertTrue(jpg.startswith(b"\xff\xd8"))
        jpg_image = app.Image.open(app.io.BytesIO(jpg)).convert("RGB")
        self.assertGreater(jpg_image.height, 1754)
        logo_card = jpg_image.crop((82, 70, 258, 246))
        logo_card_pixels = sum(
            min(logo_card.getpixel((x, y))) < 225
            for x in range(logo_card.width)
            for y in range(logo_card.height)
        )
        self.assertGreater(logo_card_pixels, 100)


if __name__ == "__main__":
    unittest.main()
