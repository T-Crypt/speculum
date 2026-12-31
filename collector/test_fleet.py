import unittest

import fleet


class TestLocalFleetParsing(unittest.TestCase):
    def test_local_lines_keep_every_gpu(self):
        fields = ["index"] + fleet.LOCAL_FIELDS
        first = "0,GPU A,driver-a,60,70,200,300,1024,2048,1000,2000,1200,4,16"
        second = "1,GPU B,driver-b,65,80,220,320,2048,4096,1100,2100,1300,4,16"
        rows = fleet.local_lines(fields, [first, second], 123.0)
        self.assertEqual([index for index, _ in rows], [0, 1])
        self.assertEqual([row["name"] for _, row in rows], ["GPU A", "GPU B"])
        self.assertEqual(rows[0][1]["memory.used_gb"], 1.0)
        self.assertEqual(rows[1][1]["memory.total_gb"], 4.0)
        self.assertEqual(rows[0][1]["t"], 123.0)

    def test_missing_metric_keeps_device_with_null(self):
        fields = ["index"] + fleet.LOCAL_FIELDS
        row = "0,GPU A,driver,,70,200,300,1024,2048,1000,2000,1200,4,16"
        rows = fleet.local_lines(fields, [row], 1)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0][1]["temperature.gpu"])
        self.assertEqual(rows[0][1]["memory.used_gb"], 1.0)

    def test_invalid_row_is_skipped(self):
        fields = ["index"] + fleet.LOCAL_FIELDS
        row = "0,GPU A,driver,60,70,200,300,1024,2048,1000,2000,1200,4,16"
        self.assertEqual(fleet.local_lines(fields, [row + ",extra"], 1), [])


class TestReporterParsing(unittest.TestCase):
    def test_reporter_rows_normalize_units_and_missing_values(self):
        payload = {"gpus": [
            {"index": 0, "name": "Remote A", "temp_c": 61, "util_pct": 92,
             "mem_used_mib": 1024, "mem_total_mib": 4096, "power_w": 250},
            {"index": 1, "name": "Remote B"},
        ]}
        rows = fleet.reporter_rows(payload, "http://gpu.example:9110/gpu?token=secret", 50)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][1]["memory.used_gb"], 1.0)
        self.assertEqual(rows[0][1]["memory.total_gb"], 4.0)
        self.assertEqual(rows[0][1]["temperature.gpu"], 61.0)
        self.assertIsNone(rows[1][1]["temperature.gpu"])
        self.assertEqual(fleet.reporter_source("http://gpu.example:9110/gpu?token=secret"),
                         "http://gpu.example:9110/gpu")

    def test_reporter_rejects_non_list_payload(self):
        self.assertEqual(fleet.reporter_rows({"gpu": {}}, "http://gpu.example/gpu", 1), [])


class TestFleetRecords(unittest.TestCase):
    def test_update_serializes_histories_and_primary(self):
        records = {}
        row_a = {"name": "A", "memory.used_gb": 2, "memory.total_gb": 24, "t": 1}
        row_b = {"name": "B", "memory.used_gb": 3, "memory.total_gb": 48, "t": 1}
        fleet.update_record(records, "local:0", "local", 0, "local", "local", row_a)
        fleet.update_record(records, "local:1", "local", 1, "local", "local", row_b)
        self.assertEqual(len(records), 2)
        self.assertEqual(fleet.primary_record(records)["key"], "local:0")
        public = fleet.serialize_records(records)
        self.assertEqual(len(public), 2)
        self.assertEqual(public[0]["hist"]["vram_gb"], [2])
        self.assertNotIn("source", public[0])
        fleet.mark_down(records, origin="local")
        self.assertTrue(all(record["up"] is False for record in records.values()))

    def test_fleet_vram_sums_only_complete_values(self):
        rows = [
            {"memory.used_gb": 2, "memory.total_gb": 24},
            {"memory.used_gb": 3, "memory.total_gb": 48},
        ]
        self.assertEqual(fleet.fleet_vram(rows), (5.0, 72.0, 2))
        rows[1]["memory.used_gb"] = None
        self.assertEqual(fleet.fleet_vram(rows), (None, 72.0, 2))
        self.assertEqual(fleet.fleet_vram([]), (None, None, 0))


if __name__ == "__main__":
    unittest.main()
