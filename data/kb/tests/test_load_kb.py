import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
KB_DIR = HERE.parent
sys.path.insert(0, str(KB_DIR))
sys.path.insert(0, str(KB_DIR.parent / "store"))

import load_kb  # noqa: E402
from load_kb import LoadError  # noqa: E402

T0, T1 = "2026-12-05T16:00:00Z", "2026-12-05T18:00:00Z"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.kb = self.dir / "kb"
        shutil.copytree(KB_DIR, self.kb, ignore=shutil.ignore_patterns("*.py", "tests", "*.sh", "__pycache__"))
        self.path = self.dir / "bhl.db"

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, now=T0):
        return load_kb.load(self.path, self.kb, now=now)

    def db(self):
        return load_kb.connect(self.path)

    def edit(self, name, old, new):
        p = self.kb / name
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1))

    def snapshot(self):
        db = self.db()
        tables = ["kb_sections", "kb_section_versions", "urgency_levels", "items", "item_aliases", "kb_params",
                  "drone_types", "spool_types", "kb_migrations"]
        return {t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}


class TestRealFiles(Case):
    def test_loads_the_values_other_zones_read(self):
        s = self.load()
        self.assertEqual(s["migrations"], [1])
        db = self.db()
        p = {r["key"]: r for r in db.execute("SELECT * FROM kb_params")}
        self.assertEqual(p["casualty_points"]["value_num"], 10)
        self.assertEqual(p["waiting_cap"]["kb_ref"], "kb/triage.md#waiting")
        self.assertEqual(p["score_combine"]["value_text"], "sum")
        self.assertEqual(p["loss_limit"]["source"], "assumed")
        self.assertEqual(set(p), load_kb.REQUIRED_PARAMS)
        item = db.execute("SELECT * FROM items WHERE sku = 'tourniquet'").fetchone()
        self.assertEqual((item["urgency_level"], item["unit_weight_kg"], item["kb_ref"]),
                         ("life_saving", 0.08, "kb/catalog.md#medical"))
        level = db.execute("SELECT * FROM urgency_levels WHERE id = 'life_saving'").fetchone()
        self.assertEqual((level["points"], level["kb_ref"]), (100, "kb/triage.md#urgency-levels"))
        drone = db.execute("SELECT * FROM drone_types").fetchone()
        self.assertEqual((drone["type_id"], drone["round_trip"], drone["kb_ref"]),
                         ("fpv-fiber-10", 1, "kb/fleet.md#drone-types"))
        self.assertEqual({r[0] for r in db.execute("SELECT type_id FROM spool_types")}, {"spool-5km", "spool-10km"})

    def test_every_kb_ref_points_to_a_section(self):  # K2
        self.load()
        db = self.db()
        for table in ("urgency_levels", "items", "kb_params", "drone_types", "spool_types"):
            bad = db.execute(f"SELECT kb_ref FROM {table} WHERE kb_ref NOT IN (SELECT id FROM kb_sections)").fetchall()
            self.assertEqual(bad, [], table)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_aliases(self):
        self.load()
        alias = dict(self.db().execute("SELECT alias, sku FROM item_aliases"))
        self.assertEqual(alias["tq"], "tourniquet")
        self.assertEqual(alias["tourniquet"], "tourniquet")  # sku added
        self.assertEqual(alias["pressure bandage"], "bandage")  # name added, lower case
        self.assertEqual(alias["litres of water"], "water_l")

    def test_search(self):
        self.load()
        hits = load_kb.search(self.db(), "bleeding")
        self.assertIn("kb/triage.md#urgency-levels", [h["id"] for h in hits])
        self.assertTrue(load_kb.search(self.db(), 'AND "( * NEAR'))  # FTS syntax is quoted, never an error
        self.assertEqual(load_kb.search(self.db(), '"( *'), [])

    def test_section_text_has_no_toml(self):
        self.load()
        text = self.db().execute("SELECT text FROM kb_sections WHERE id = 'kb/triage.md#casualties'").fetchone()[0]
        self.assertTrue(text.startswith("Each wounded person"))
        self.assertNotIn("```", text)

    def test_store_builds_on_top(self):
        import store
        self.load()
        db = store.connect(self.path)
        store.init_db(db)
        import json
        store.seed(db, json.loads((KB_DIR.parent / "store" / "seed" / "demo.json").read_text()))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM fleet").fetchone()[0], 4)
        self.load(T1)  # reload with the store's rows in place
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])


class TestReruns(Case):
    def test_second_run_changes_nothing(self):
        self.load(T0)
        before = self.snapshot()
        s = self.load(T1)
        self.assertEqual((s["new_versions"], s["removed"], s["migrations"]), (0, 0, []))
        self.assertEqual(self.snapshot(), before)

    def test_changed_number_makes_a_new_version(self):
        self.load(T0)
        self.edit("triage.md", "casualty_points = { value = 10", "casualty_points = { value = 15")
        s = self.load(T1)
        self.assertEqual(s["new_versions"], 1)
        db = self.db()
        self.assertEqual(db.execute("SELECT value_num FROM kb_params WHERE key = 'casualty_points'").fetchone()[0], 15)
        sec = db.execute("SELECT version, loaded_at FROM kb_sections WHERE id = 'kb/triage.md#casualties'").fetchone()
        self.assertEqual(tuple(sec), (2, T1))
        old = db.execute("SELECT raw FROM kb_section_versions WHERE section_id = 'kb/triage.md#casualties' "
                         "AND version = 1").fetchone()[0]
        self.assertIn("value = 10", old)
        other = db.execute("SELECT version, loaded_at FROM kb_sections WHERE id = 'kb/triage.md#waiting'").fetchone()
        self.assertEqual(tuple(other), (1, T0))

    def test_removed_section_keeps_history(self):
        self.load(T0)
        p = self.kb / "triage.md"
        text = p.read_text()
        start, end = text.index("## Items waiting for a quantity"), text.index("## Casualties")
        p.write_text(text[:start] + text[end:])
        self.assertEqual(self.load(T1)["removed"], 1)
        db = self.db()
        self.assertIsNone(db.execute("SELECT 1 FROM kb_sections WHERE id = 'kb/triage.md#unclear-items'").fetchone())
        self.assertIsNotNone(db.execute("SELECT 1 FROM kb_section_versions "
                                        "WHERE section_id = 'kb/triage.md#unclear-items'").fetchone())
        self.assertEqual(load_kb.search(db, "quantity sender"), [])

    def test_param_others_read_cannot_vanish(self):
        self.load(T0)
        p = self.kb / "operations.md"
        p.write_text(p.read_text().split("## Overdue flights")[0])
        with self.assertRaisesRegex(LoadError, "overdue_factor"):
            self.load(T1)

    def test_removing_an_item_the_store_uses_is_refused(self):
        self.load(T0)
        db = self.db()
        db.execute("CREATE TABLE stock (sku TEXT PRIMARY KEY REFERENCES items(sku), on_hand INTEGER)")
        db.execute("INSERT INTO stock VALUES ('bandage', 5)")
        db.close()
        self.edit("catalog.md", 'sku = "bandage"', 'sku = "bandage_x"')
        with self.assertRaisesRegex(LoadError, "'bandage'.*store still uses it"):
            self.load(T1)
        self.assertIsNotNone(self.db().execute("SELECT 1 FROM items WHERE sku = 'bandage'").fetchone())

    def test_removing_an_unused_item_works(self):
        self.load(T0)
        self.edit("catalog.md", 'sku = "bandage"', 'sku = "bandage_x"')
        self.assertEqual(self.load(T1)["removed"], 1)


class TestBadFiles(Case):
    def setUp(self):
        super().setUp()
        self.load(T0)  # a good load first; each test then breaks a file

    def assertRefused(self, pattern):
        before = self.snapshot()
        with self.assertRaisesRegex(LoadError, pattern):
            self.load(T1)
        self.assertEqual(self.snapshot(), before)  # nothing written

    def test_heading_without_slug(self):
        self.edit("triage.md", "## Casualties {#casualties}", "## Casualties")
        self.assertRefused("stable id")

    def test_unknown_table(self):
        self.edit("fleet.md", "[[spool_types]]\ntype_id = \"spool-5km\"", "[[spools]]\ntype_id = \"spool-5km\"")
        self.assertRefused("unknown toml table 'spools'")

    def test_unknown_field(self):
        self.edit("catalog.md", 'unit = "box"', 'unit = "box"\ncolour = "green"')
        self.assertRefused("unknown field")

    def test_missing_field(self):
        self.edit("catalog.md", 'unit_weight_kg = 0.5\n', "")
        self.assertRefused("misses")

    def test_wrong_type(self):
        self.edit("fleet.md", "round_trip = true", "round_trip = 1")
        self.assertRefused("wrong type")

    def test_unknown_level(self):
        self.edit("catalog.md", 'urgency_level = "ammunition"', 'urgency_level = "ammo"')
        self.assertRefused("unknown urgency level 'ammo'")

    def test_alias_on_two_items(self):
        self.edit("catalog.md", '"dressings"]', '"dressings", "tq"]')
        self.assertRefused("alias 'tq'")

    def test_bad_param(self):
        self.edit("operations.md", "loss_limit = { value = 2,", "loss_limit = { amount = 2,")
        self.assertRefused("param loss_limit")

    def test_bad_toml(self):
        self.edit("operations.md", "loss_limit = { value = 2,", "loss_limit = { value = ,")
        self.assertRefused("does not parse")

    def test_duplicate_key(self):
        self.edit("fleet.md", 'type_id = "spool-10km"', 'type_id = "spool-5km"')
        self.assertRefused("duplicate spool_types")


class TestMigrations(Case):
    def test_db_made_by_a_stub_is_refused_with_a_reason(self):
        db = sqlite3.connect(self.path)
        db.executescript((KB_DIR.parent / "store" / "tests" / "kb_stub.sql").read_text())
        db.close()
        with self.assertRaisesRegex(LoadError, "no kb_migrations record"):
            self.load()

    def test_later_step_runs_once_on_an_existing_file(self):
        self.load(T0)
        extra = ["ALTER TABLE items ADD COLUMN note TEXT"]
        load_kb.MIGRATIONS.append(extra)
        try:
            self.assertEqual(self.load(T1)["migrations"], [2])
            self.assertEqual(self.load(T1)["migrations"], [])
            cols = {r[1] for r in self.db().execute("PRAGMA table_info(items)")}
            self.assertIn("note", cols)
        finally:
            load_kb.MIGRATIONS.remove(extra)


if __name__ == "__main__":
    unittest.main()
