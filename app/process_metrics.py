# process_metrics.py (#105 observability)
# CPU and memory of each SnackTrack program (the API and every Kafka consumer).
#
# prometheus_client measures CPU and memory by itself on LINUX (it reads /proc), so in
# Docker and on EKS these numbers come for free. On WINDOWS (the laptop) it can't, so here
# we measure them with psutil and publish them under the SAME standard names:
#   process_cpu_seconds_total       CPU time used so far (Grafana turns it into CPU %)
#   process_resident_memory_bytes   memory (RAM) used right now
# Same names everywhere = the same Grafana dashboard works on the laptop and on AWS.
#
# If psutil is missing (or the laptop blocks it), nothing breaks: the CPU and memory
# panels just show "No data".

import sys

from prometheus_client import REGISTRY, PROCESS_COLLECTOR
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily


# A COLLECTOR: Prometheus asks it for fresh numbers every time /metrics is read
class PsutilProcessCollector:
    def __init__(self, process):
        self.process = process                     # psutil.Process() = this program

    def collect(self):
        cpu = self.process.cpu_times()
        yield CounterMetricFamily("process_cpu_seconds",
                                  "Total user and system CPU time spent in seconds.",
                                  value=cpu.user + cpu.system)
        yield GaugeMetricFamily("process_resident_memory_bytes",
                                "Resident memory size in bytes.",
                                value=self.process.memory_info().rss)


# Called once when app/metrics.py is imported (by the API and by every consumer)
def turn_on_process_metrics(platform: str = sys.platform) -> bool:
    if platform != "win32":
        return False                               # Linux: prometheus_client already does it
    try:
        import psutil
    except ImportError:
        return False                               # psutil not installed / blocked
    # Swap the built-in collector (which finds nothing on Windows) for the psutil one
    REGISTRY.unregister(PROCESS_COLLECTOR)
    REGISTRY.register(PsutilProcessCollector(psutil.Process()))
    return True
