import csv
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from runtime_strings import c_string, load_source_translations, load_translations, write_header
from runtime_strings import hii_text


class RuntimeStringTests(unittest.TestCase):
    def test_hii_dictionary_removes_console_width_controls(self):
        self.assertEqual(hii_text("\ufff1菜单\ufff0"), "菜单")
        rows = [(1, "Source", "\ufff1菜单\ufff0")]
        native_pairs = [("Native", "\ufff1设备\ufff0")]
        scoped_pairs = [("12345678-1234-5678-9abc-123456789abc", "Scoped", "\ufff1启动\ufff0")]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output, [("Native", "\ufff1设备\ufff0")], native_pairs, scoped_pairs)
            header = output.read_text(encoding="ascii")
        self.assertNotIn("\\xfff0", header)
        self.assertNotIn("\\xfff1", header)
        self.assertIn(c_string("菜单"), header)
        self.assertIn(c_string("设备"), header)
        self.assertIn(c_string("启动"), header)

    def test_width_controls_only_translation_is_treated_as_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "strings.csv"
            with table.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["module", "string_id", "source_text", "translation"])
                writer.writerow(["A", 2, "Menu item", "\ufff1\ufff0"])
            rows, ambiguous = load_translations([table])
        self.assertEqual(rows, [])
        self.assertEqual(ambiguous, [])

    def test_global_fallback_uses_all_rows_and_preserves_exact_source(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "strings.csv"
            with table.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["module", "string_id", "source_text", "translation"])
                writer.writerows([
                    ["A", 2, "Confirm", "确认"],
                    ["B", 2, "Confirm", "确定"],
                    ["C", 8, "Confirm", "确认"],
                    ["A", 4, "AHCI", "AHCI"],
                    ["B", 5, "AHCI", "AHCI 模式"],
                    ["A", 1, "English", "英语"],
                    ["A", 9, "Standard English", "简体中文"],
                    ["A", 6, "Text ", "文本 "],
                    ["B", 60000, "Text ", "文本 "],
                    ["A", 7, "Text\r\nNext", "文本\r\n下一行"],
                    ["A", 10, "Unchanged", "Unchanged"],
                ])
            rows, _ = load_translations([table])
            source_rows, ambiguous = load_source_translations([table])
        self.assertIn((8, "Confirm", hii_text("确认")), rows)
        self.assertEqual(ambiguous, ["AHCI", "Confirm"])
        mapping = dict(source_rows)
        self.assertNotIn("Confirm", mapping)
        self.assertNotIn("AHCI", mapping)
        self.assertNotIn("English", mapping)
        self.assertNotIn("Standard English", mapping)
        self.assertNotIn("Unchanged", mapping)
        self.assertNotIn("Text", mapping)
        self.assertEqual(mapping["Text "], hii_text("文本 "))
        self.assertNotIn("Text\r\nNext", mapping)
        self.assertEqual(mapping["Text\nNext"], hii_text("文本\r\n下一行"))
        self.assertEqual(sum(source == "Text " for source, _ in source_rows), 1)

    def test_source_newlines_fold_without_hiding_translation_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "strings.csv"
            with table.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["module", "string_id", "source_text", "translation"])
                writer.writerows([
                    ["A", 2, "Line\nNext", "第一行\n下一行"],
                    ["B", 3, "Line\r\nNext", "第一行\n下一行"],
                    ["C", 4, "Line\rNext", "第一行\n下一行"],
                    ["A", 5, "Warning\nDetail", "警告\n说明"],
                    ["B", 6, "Warning\r\nDetail", "警告\n详细"],
                    ["A", 7, "Keep\r\nSame", "Keep\r\nSame"],
                    ["B", 8, "Line\nNext ", "另一项"],
                    ["B", 9, "line\nNext", "小写项"],
                ])
            rows, id_ambiguous = load_translations([table])
            source_rows, ambiguous = load_source_translations([table])
        self.assertFalse(id_ambiguous)
        self.assertIn((3, "Line\r\nNext", hii_text("第一行\n下一行")), rows)
        self.assertIn((4, "Line\rNext", hii_text("第一行\n下一行")), rows)
        self.assertEqual(ambiguous, ["Warning\nDetail"])
        mapping = dict(source_rows)
        self.assertEqual(mapping["Line\nNext"], hii_text("第一行\n下一行"))
        self.assertEqual(mapping["Line\nNext "], hii_text("另一项"))
        self.assertEqual(mapping["line\nNext"], hii_text("小写项"))
        self.assertNotIn("Warning\nDetail", mapping)
        self.assertNotIn("Keep\nSame", mapping)
        self.assertEqual(sum(source == "Line\nNext" for source, _ in source_rows), 1)

    def test_source_index_folds_newlines_for_order_and_buffer_size(self):
        rows = [(1, "A\v", hii_text("甲")),
                (2, "A\r\nZ", hii_text("乙")),
                (3, "B\nZ\nQ", hii_text("丙"))]
        source_rows = [("A\v", hii_text("甲")),
                       ("A\nZ", hii_text("乙")),
                       ("B\nZ\nQ", hii_text("丙"))]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output, source_rows)
            header = output.read_text(encoding="ascii")
        index_body = header.split("gRuntimeSourceIndex[] = {\n", 1)[1].split("};", 1)[0]
        self.assertEqual([int(value) for value in re.findall(r"\d+", index_body)], [1, 0, 2])
        self.assertIn("#define RUNTIME_SOURCE_BYTES 16", header)
        self.assertIn("// Source ordering and comparisons fold CRLF and CR to LF only.", header)
        self.assertIn(c_string("A\r\nZ"), header)

    def test_global_index_uses_utf16_order_and_exact_translations(self):
        source_rows = [("\ue000", hii_text("甲")),
                       ("\U00010000", hii_text("乙")),
                       ("Menu", hii_text("菜单"))]
        rows = [(1, "Menu", hii_text("菜单")),
                (2, "\ue000", hii_text("甲")),
                (3, "\U00010000", hii_text("乙"))]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output, source_rows)
            header = output.read_text(encoding="ascii")
        index_body = header.split("gRuntimeSourceIndex[] = {\n", 1)[1].split("};", 1)[0]
        self.assertEqual([int(value) for value in re.findall(r"\d+", index_body)], [0, 2, 1])
        self.assertIn("#define RUNTIME_SOURCE_COUNT 3", header)
        self.assertIn("#define RUNTIME_SOURCE_BYTES 10", header)
        self.assertIn("#define RUNTIME_TRANSLATION_BYTES 6", header)
        self.assertEqual(c_string("\U00010000"), r'L"\xd800\xdc00"')

    def test_legacy_writer_does_not_infer_fallback_from_filtered_rows(self):
        rows = [(2, "Confirm", hii_text("确认"))]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output)
            header = output.read_text(encoding="ascii")
        self.assertIn("static const UINT16 gRuntimeSourceIndex[] = {\n    0,\n};", header)
        self.assertIn("#define RUNTIME_SOURCE_COUNT 0", header)

    def test_header_rejects_bad_global_fallbacks(self):
        rows = [(2, "Text", hii_text("文本")),
                (3, "English", hii_text("英语"))]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            for source_rows in [
                    [("Unknown", hii_text("未知"))],
                    [("Text", hii_text("错误"))],
                    [("Text", hii_text("文本"))] * 2,
                    [("English", hii_text("英语"))]]:
                with self.subTest(source_rows=source_rows), self.assertRaises(ValueError):
                    write_header(rows, output, source_rows)

    def test_native_fallbacks_merge_conflicts_and_emit_id_zero_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "strings.csv"
            with table.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["module", "string_id", "source_text", "translation"])
                writer.writerows([
                    ["A", 2, "OEM Label", "OEM 标签"],
                    ["A", 3, "Conflict", "CSV 翻译"],
                ])
            rows, _ = load_translations([table])
            source_rows, ambiguous = load_source_translations([table], [
                ("Generic Label", "通用菜单"),
                ("Conflict", "UNI 翻译"),
                ("Conflict", "Conflict"),
                ("Unchanged Token", "Unchanged Token"),
            ])
            output = Path(directory) / "RuntimeStrings.h"
            write_header(rows, output, source_rows, [("Generic Label", "通用菜单")])
            header = output.read_text(encoding="ascii")
        mapping = dict(source_rows)
        self.assertEqual(mapping["Generic Label"], hii_text("通用菜单"))
        self.assertNotIn("Conflict", mapping)
        self.assertNotIn("Unchanged Token", mapping)
        self.assertIn("Conflict", ambiguous)
        ids = [int(value) for value in re.findall(r"^\s*\{(\d+),", header, re.M)]
        self.assertEqual(ids[0], 0)
        self.assertTrue(all(value != 0 for value in ids[1:]))
        self.assertIn("#define RUNTIME_MAX_STRING_ID 3", header)
        offsets = header.split("gRuntimeOffsets[] = {\n", 1)[1].split("};", 1)[0]
        values = [int(value) for value in re.findall(r"\d+", offsets)]
        self.assertEqual(values[1], 1)
        self.assertEqual(values[2], 1)

    def test_ambiguous_keys_and_exact_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "strings.csv"
            with table.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["module", "string_id", "source_text", "translation"])
                writer.writerows([
                    ["A", 2, "Confirm", "确认"],
                    ["B", 2, "Confirm", "确定"],
                    ["B", 3, "Confirm", "确认"],
                    ["B", 4, "Text ", "文本 "],
                    ["B", 5, "Text\r\nNext", "文本\r\n下一行"],
                ])
            rows, ambiguous = load_translations([table])
        self.assertEqual(ambiguous, [(2, "Confirm")])
        self.assertIn((3, "Confirm", hii_text("确认")), rows)
        self.assertIn((4, "Text ", hii_text("文本 ")), rows)
        self.assertIn((5, "Text\r\nNext", hii_text("文本\r\n下一行")), rows)

    def test_device_list_mappings_and_header(self):
        rows, ambiguous = load_translations(sorted((ROOT / "i18n/oem").glob("*.csv")))
        mapping = {(string_id, source): translation for string_id, source, translation in rows}
        self.assertIn((1, "English"), ambiguous)
        self.assertEqual(mapping[2, "RAM Disk Configuration"], hii_text("RAM 磁盘配置"))
        self.assertEqual(mapping[3, "Press <Enter> to add/remove RAM disks."],
                         hii_text("按 <Enter> 添加或移除 RAM 磁盘。"))
        self.assertNotIn((2, "RAM Disk Configuration "), mapping)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output)
            header = output.read_text(encoding="ascii")
        self.assertIn("#define RUNTIME_MAX_STRING_ID 1270", header)
        self.assertIn(c_string("RAM Disk Configuration"), header)
        self.assertIn("static const UINT16 gRuntimeOffsets[]", header)

    def test_real_device_sources_are_available_without_id(self):
        tables = sorted((ROOT / "i18n/oem").glob("*.csv"))
        rows, _ = load_translations(tables)
        source_rows, ambiguous = load_source_translations(tables)
        mapping = dict(source_rows)
        self.assertEqual(mapping["RAM Disk Configuration"], hii_text("RAM 磁盘配置"))
        self.assertEqual(mapping["Press <Enter> to add/remove RAM disks."],
                         hii_text("按 <Enter> 添加或移除 RAM 磁盘。"))
        self.assertEqual(mapping["AMD CBS Setup Page"], hii_text("AMD CBS 设置页"))
        self.assertNotIn("English", mapping)
        self.assertNotIn("Standard English", mapping)
        self.assertIn("English", ambiguous)
        self.assertIn("Enabled", ambiguous)
        self.assertIn("Disabled", ambiguous)
        self.assertNotIn("Enabled", mapping)
        self.assertNotIn("Disabled", mapping)
        row_keys = {(source.replace("\r\n", "\n").replace("\r", "\n"), translated)
                    for _, source, translated in rows}
        self.assertTrue(set(source_rows).issubset(row_keys))
        self.assertEqual(source_rows, sorted(source_rows, key=lambda row: row[0].encode("utf-16-be")))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "runtime_strings.h"
            write_header(rows, output, source_rows)
            header = output.read_text(encoding="ascii")
        index_body = header.split("gRuntimeSourceIndex[] = {\n", 1)[1].split("};", 1)[0]
        indexes = [int(value) for value in re.findall(r"\d+", index_body)]
        self.assertEqual([(rows[index][1].replace("\r\n", "\n").replace("\r", "\n"),
                           rows[index][2]) for index in indexes], source_rows)


if __name__ == "__main__":
    unittest.main()
