import unittest
from unittest.mock import patch

from nexora_core.system_metrics import get_system_metrics


class SystemMetricsTests(unittest.TestCase):
    def test_non_windows_platform_reports_metrics_unavailable(self):
        with patch("nexora_core.system_metrics.sys.platform", "linux"):
            result = get_system_metrics()
        self.assertFalse(result["available"])
        self.assertIsNone(result["cpu_percent"])
        self.assertIsNone(result["ram_used_gb"])
        self.assertIsNone(result["gpu_percent"])
        self.assertIn("Windows", result["note"])


if __name__ == "__main__":
    unittest.main()
