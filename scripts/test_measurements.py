from unittest import TestCase
from unittest.mock import patch

from measurements import soak


class MeasurementTests(TestCase):
    def test_soak_requires_continuous_process_identity_and_full_duration(self):
        samples = [dict(elapsed=t, used_swap_mib=t, rss_kib={"1": 1024, "2": 512, "3": 512})
                   for t in range(0, 1801, 5)]
        with patch("measurements.rows", return_value=samples):
            result = soak("example")
            self.assertEqual(result["max_sum_mib"], 2)
            self.assertEqual(result["max_gap_s"], 5)
            self.assertEqual(len(result["swap_mib"]["five_minute_medians"]), 6)
            samples[4]["rss_kib"] = {"4": 1024, "2": 512, "3": 512}
            with self.assertRaisesRegex(ValueError, "PID"):
                soak("example")
            samples.pop()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                soak("example")
