import csv
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from runtime_strings import hii_text, load_source_translations


class OemTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = sorted((ROOT / "i18n/oem").glob("*.csv"))
        cls.rows = []
        for table in cls.tables:
            with table.open(encoding="utf-8-sig", newline="") as handle:
                cls.rows.extend(csv.DictReader(handle))

    def test_exit_without_saving_and_global_fallback_are_unambiguous(self):
        rows = [row for row in self.rows if row["source_text"] == "Exit Without Saving"]
        self.assertTrue(rows)
        self.assertEqual({row["translation"] for row in rows}, {"不保存并退出"})
        fallbacks, _ = load_source_translations(self.tables)
        self.assertEqual(dict(fallbacks)["Exit Without Saving"], hii_text("不保存并退出"))

    def test_usb_controller_and_port_numbers_are_preserved(self):
        checked = 0
        for row in self.rows:
            source = row["source_text"]
            if re.fullmatch(r"USB[0-9]+(?: [0-9.]+)? [Pp]ort(?: enable| ?[0-9]+)?", source):
                checked += 1
                self.assertEqual(re.findall(r"[0-9]+", source),
                                 re.findall(r"[0-9]+", row["translation"]),
                                 (row["string_id"], source, row["translation"]))
        self.assertGreater(checked, 30)

    def test_ibs_help_preserves_erratum_and_hardware_workaround_condition(self):
        text = next(row["translation"] for row in self.rows
                    if row["source_text"].startswith("Set if using IBS execution sampling"))
        for required in ("IBS 执行采样", "未采用", "1285", "软件规避", "硬件规避", "可能影响性能"):
            self.assertIn(required, text)

    def test_custom_pstate_help_preserves_build_condition(self):
        rows = [row for row in self.rows if "PcdOcDisable=FALSE" in row["source_text"]]
        self.assertTrue(rows)
        for row in rows:
            self.assertIn("仅在 PcdOcDisable=FALSE 时适用", row["translation"])

    def test_pbs_retimer_labels_use_hardware_terminology(self):
        labels = {row["source_text"]: row["translation"] for row in self.rows
                  if row.get("module") == "AmdPbsSetupDxe"}
        self.assertEqual(labels["Re-timer"], "重定时器")
        self.assertEqual(labels["Re-timer1"], "重定时器1")
