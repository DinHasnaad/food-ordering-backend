# test_process_metrics.py (#105 step 46)
# The psutil collector publishes CPU and memory under the standard Prometheus names,
# and it is only switched on for Windows (Linux already has them).

import psutil
from prometheus_client import CollectorRegistry

from app.process_metrics import PsutilProcessCollector, turn_on_process_metrics


def test_collector_gives_cpu_and_memory():
    registry = CollectorRegistry()
    registry.register(PsutilProcessCollector(psutil.Process()))
    assert registry.get_sample_value("process_cpu_seconds_total") > 0
    assert registry.get_sample_value("process_resident_memory_bytes") > 1_000_000   # > 1 MB


def test_not_switched_on_outside_windows():
    assert turn_on_process_metrics(platform="linux") is False
