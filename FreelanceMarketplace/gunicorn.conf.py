"""
gunicorn reads this file from the working directory by itself.

Each worker process counts its own requests; they write the numbers into files here,
so that /metrics can add them up (FreelanceMarketplace/metrics.py).
"""
import os
import shutil

metrics_dir = os.environ.setdefault("PROMETHEUS_MULTIPROC_DIR", "/dev/shm/metrics")
shutil.rmtree(metrics_dir, ignore_errors=True)  # counters start again with the server
os.makedirs(metrics_dir, exist_ok=True)


def child_exit(server, worker):
    from prometheus_client import multiprocess

    multiprocess.mark_process_dead(worker.pid)
