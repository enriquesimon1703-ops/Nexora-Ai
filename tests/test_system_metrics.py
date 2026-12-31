import json
import unittest
from unittest.mock import patch

from nexora_core.system_metrics import (
    _cpu_percent_from_samples,
    _parse_gpu_engine_samples,
    _parse_gpu_memory_samples,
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

    def test_cpu_percentage_uses_consecutive_samples(self):
        self.assertIsNone(_cpu_percent_from_samples(None, (100, 200, 300)))
        self.assertEqual(_cpu_percent_from_samples((100, 200, 300), (150, 250, 400)), 66.7)

    def test_cpu_percentage_handles_idle_and_invalid_deltas(self):
        self.assertEqual(_cpu_percent_from_samples((100, 200, 300), (200, 250, 400)), 33.3)
        self.assertIsNone(_cpu_percent_from_samples((100, 200, 300), (100, 200, 300)))

    def test_gpu_engine_samples_aggregate_processes_per_engine(self):
        payload = (
            '[{"InstanceName":"pid_10_luid_0x00000000_0x00000001_phys_0_eng_2_engtype_3D",'
            '"CookedValue":25.0},'
            '{"InstanceName":"pid_20_luid_0x00000000_0x00000001_phys_0_eng_2_engtype_3D",'
            '"CookedValue":30.0},'
            '{"InstanceName":"pid_10_luid_0x00000000_0x00000001_phys_0_eng_3_engtype_Copy",'
            '"CookedValue":10.0}]'
        )
        self.assertEqual(_parse_gpu_engine_samples(payload), 55.0)

    def test_gpu_engine_samples_cap_busy_engine_at_100_percent(self):
        payload = (
            '[{"InstanceName":"pid_10_luid_0x00000000_0x00000001_phys_0_eng_2_engtype_3D",'
            '"CookedValue":75.0},'
            '{"InstanceName":"pid_20_luid_0x00000000_0x00000001_phys_0_eng_2_engtype_3D",'
            '"CookedValue":45.0}]'
        )
        self.assertEqual(_parse_gpu_engine_samples(payload), 100.0)

    def test_gpu_memory_parser_returns_used_budget_and_free_memory(self):
        gib = 1024 ** 3
        payload = json.dumps([
            {"InstanceName": "luid_0x00000000_0x00000001_phys_0", "Path": r"\GPU Adapter Memory(luid_0x00000000_0x00000001_phys_0)\Dedicated Usage", "CookedValue": 4 * gib},
            {"InstanceName": "luid_0x00000000_0x00000001_phys_0", "Path": r"\GPU Adapter Memory(luid_0x00000000_0x00000001_phys_0)\Dedicated Limit", "CookedValue": 12 * gib},
        ])
        result = _parse_gpu_memory_samples(payload)
        self.assertEqual(result["used_gb"], 4.0)
        self.assertEqual(result["budget_gb"], 12.0)
        self.assertEqual(result["available_gb"], 8.0)
        self.assertEqual(result["available_bytes"], 8 * gib)

    def test_gpu_memory_parser_rejects_incomplete_counters(self):
        payload = json.dumps([{"InstanceName": "luid_0x00000000_0x00000001_phys_0", "Path": r"\GPU Adapter Memory\Dedicated Usage", "CookedValue": 4}])
        self.assertIsNone(_parse_gpu_memory_samples(payload))

    def test_gpu_engine_samples_reject_unusable_data(self):
        self.assertIsNone(_parse_gpu_engine_samples("not-json"))
        self.assertIsNone(_parse_gpu_engine_samples('[{"InstanceName":"unknown","CookedValue":80}]'))


if __name__ == "__main__":
    unittest.main()
