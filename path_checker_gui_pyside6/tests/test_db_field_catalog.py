import sqlite3
import unittest
from pathlib import Path

from sta_report_parser.main.parser_model.contracts.db_field_catalog import (
    DB_FIELD_CATALOG,
    catalog_keys,
)


class DBFieldCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2]
        schema_path = root / "sta_report_parser" / "main" / "db" / "schema_sqlite.sql"
        cls.connection = sqlite3.connect(":memory:")
        cls.connection.executescript(schema_path.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def schema_keys(self):
        tables = [
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {
            (table, row[1])
            for table in tables
            for row in self.connection.execute(f'PRAGMA table_info("{table}")')
        }

    def test_catalog_exactly_covers_schema(self):
        self.assertEqual(self.schema_keys(), catalog_keys())

    def test_catalog_has_no_duplicate_columns(self):
        keys = [(spec.table, spec.column) for spec in DB_FIELD_CATALOG]
        self.assertEqual(len(keys), len(set(keys)))

    def test_every_column_has_actionable_ownership(self):
        for spec in DB_FIELD_CATALOG:
            with self.subTest(table=spec.table, column=spec.column):
                self.assertIn(spec.source_type, {"report_source", "composed"})
                self.assertTrue(spec.producer.strip())
                self.assertTrue(spec.required_when.strip())
                self.assertTrue(spec.validation.strip())
                self.assertTrue(spec.primetime_status.strip())
                self.assertTrue(spec.tempus_status.strip())


if __name__ == "__main__":
    unittest.main()
