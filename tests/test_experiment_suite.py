import unittest

from scripts.run_experiment_suite import aggregate_rows, p95_nearest_rank


def metric(value, *, experiment="exp", variant="base", name="metric", unit="s"):
    return {
        "experiment": experiment,
        "variant": variant,
        "metric": name,
        "value": value,
        "unit": unit,
        "note": "",
    }


class ExperimentStatisticsTests(unittest.TestCase):
    def test_p95_uses_nearest_rank(self):
        self.assertEqual(p95_nearest_rank([5, 1, 4, 2, 3]), 5)

    def test_numeric_aggregate_reports_median_and_p95(self):
        rows = [metric(value) for value in (1.0, 2.0, 3.0, 4.0, 5.0)]

        result = aggregate_rows(rows)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["runs"], 5)
        self.assertEqual(result[0]["median"], 3.0)
        self.assertEqual(result[0]["p95"], 5.0)
        self.assertEqual(result[0]["min"], 1.0)
        self.assertEqual(result[0]["max"], 5.0)

    def test_text_aggregate_keeps_raw_values_without_fake_numeric_stats(self):
        rows = [metric("completed", unit="text") for _ in range(5)]

        result = aggregate_rows(rows)

        self.assertEqual(result[0]["runs"], 5)
        self.assertEqual(result[0]["median"], "")
        self.assertEqual(result[0]["p95"], "")
        self.assertEqual(
            result[0]["values_json"],
            '["completed", "completed", "completed", "completed", "completed"]',
        )


if __name__ == "__main__":
    unittest.main()
