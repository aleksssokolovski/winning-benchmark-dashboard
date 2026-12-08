import unittest
from unittest.mock import patch

from fetch_kpis import fetch_hf_model


class HuggingFaceDownloadsTest(unittest.TestCase):
    def test_expiring_30_day_downloads_do_not_reduce_all_time_total(self):
        snapshots = [
            {"likes": 243, "downloads": 620976, "downloadsAllTime": 775713},
            {"likes": 243, "downloads": 600000, "downloadsAllTime": 780000},
        ]
        with patch("fetch_kpis._get_json", side_effect=snapshots) as get:
            before = fetch_hf_model("nvidia/Kumo-Tabular")
            after = fetch_hf_model("nvidia/Kumo-Tabular")
        self.assertEqual(after["downloads"] - before["downloads"], 4287)
        self.assertEqual(after["downloads_30d"] - before["downloads_30d"], -20976)
        self.assertIn("expand[]=downloadsAllTime", get.call_args.args[0])

    def test_unavailable_all_time_count_never_falls_back_to_rolling(self):
        for value in (None, -1, "775713", True):
            with self.subTest(value=value), patch(
                "fetch_kpis._get_json",
                return_value={"likes": 243, "downloads": 620976, "downloadsAllTime": value},
            ):
                with self.assertRaises(ValueError):
                    fetch_hf_model("nvidia/Kumo-Tabular")

    def test_inconsistent_totals_are_rejected(self):
        with patch("fetch_kpis._get_json", return_value={
            "likes": 243, "downloads": 620976, "downloadsAllTime": 100,
        }):
            with self.assertRaises(ValueError):
                fetch_hf_model("nvidia/Kumo-Tabular")


if __name__ == "__main__":
    unittest.main()
