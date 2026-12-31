import unittest
from unittest.mock import patch

from nexora_core.system_metrics import (
    _parse_gpu_engine_samples,
    get_system_metrics,
)


class SystemMetricsTests(unittest.TestCase):
    def test_non_windows_platform_reports_metrics_unavailable(self):
        with patch("nexora_core.system_metrics.sys.platform", "linux"):
            result = get_system_metrics()
        self.assertFalse(result["available"])
        self.assertIsNone(result["cpu_percent"])
        self.assertIsNone(result["ram_used_gb"])
        self.assertIsNone(result["gpu_percent"])
        self.assertIn("Windows", result["note"])

    def test_gpu_engine_samples_aggregate_processes_per_engine(self):
        payload = (
            '[{"InstanceName":"pid_10_luid_0x1_phys_0_eng_2_engtype_3D",'
            '"CookedValue":25.0},'
            '{"InstanceName":"pid_20_luid_0x1_phys_0_eng_2_engtype_3D",'
            '"CookedValue":30.0},'
            '{"InstanceName":"pid_10_luid_0x1_phys_0_eng_3_engtype_Copy",'
            '"CookedValue":10.0}]'
        )
        self.assertEqual(_parse_gpu_engine_samples(payload), 55.0)

    def test_gpu_engine_samples_cap_busy_engine_at_100_percent(self):
        payload = (
            '[{"InstanceName":"pid_10_luid_0x1_phys_0_eng_2_engtype_3D",'
            '"CookedValue":75.0},'
            '{"InstanceName":"pid_20_luid_0x1_phys_0_eng_2_engtype_3D",'
            '"CookedValue":45.0}]'
        )
        self.assertEqual(_parse_gpu_engine_samples(payload), 100.0)

    def test_gpu_engine_samples_reject_unusable_data(self):
        self.assertIsNone(_parse_gpu_engine_samples("not-json"))
        self.assertIsNone(_parse_gpu_engine_samples('[{"InstanceName":"unknown","CookedValue":80}]'))


if __name__ == "__main__":
    unittest.main()
