#!/usr/bin/env python3
"""Gradually increasing HTTP load generator for the HPA demonstration.

ShopSphere - CSC418 Lab Project - Muhammad Taha Ejaz (FA23-BCT-028)

The load is applied in steps: each step runs N concurrent "virtual users" for
a fixed time, then the next step adds more users. For every step it reports
requests/second, average and 95th-percentile response time and errors, and it
writes the same numbers to a CSV file for the report.

Only the Python standard library is used, so it runs anywhere python3 exists.

Example:
    python3 load/gradual_load.py --url "http://192.168.49.2:30080/insights" \
        --steps 2,4,8,12,16 --step-seconds 60 --out hpa-load-results.csv
"""
import argparse
import csv
import statistics
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime


def worker(url, stop_at, results, lock, timeout):
    """One virtual user: send requests back-to-back until the step ends."""
    while time.time() < stop_at:
        started = time.perf_counter()
        ok = True
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                resp.read()
                ok = resp.status == 200
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            ok = False
        elapsed_ms = (time.perf_counter() - started) * 1000
        with lock:
            results.append((elapsed_ms, ok))


def run_step(url, users, seconds, timeout):
    results, lock = [], threading.Lock()
    stop_at = time.time() + seconds
    threads = [threading.Thread(target=worker, args=(url, stop_at, results, lock, timeout),
                                daemon=True) for _ in range(users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def summarise(results, seconds):
    latencies = sorted(ms for ms, ok in results if ok)
    errors = sum(1 for _, ok in results if not ok)
    if latencies:
        p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
        avg = statistics.mean(latencies)
    else:
        p95 = avg = 0.0
    return {
        "requests": len(results),
        "rps": round(len(results) / seconds, 2),
        "avg_ms": round(avg, 1),
        "p95_ms": round(p95, 1),
        "errors": errors,
        "error_pct": round(100 * errors / len(results), 2) if results else 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="URL to load (e.g. .../insights)")
    parser.add_argument("--steps", default="2,4,8,12,16",
                        help="comma-separated concurrent users per step")
    parser.add_argument("--step-seconds", type=int, default=60, help="duration of each step")
    parser.add_argument("--timeout", type=float, default=30, help="per-request timeout (s)")
    parser.add_argument("--out", default="hpa-load-results.csv", help="CSV output file")
    args = parser.parse_args()

    steps = [int(s) for s in args.steps.split(",") if s.strip()]
    total = len(steps) * args.step_seconds
    print(f"Target : {args.url}")
    print(f"Steps  : {steps} users, {args.step_seconds}s each (~{total // 60} min total)\n")
    header = f"{'time':8}  {'users':>5}  {'requests':>8}  {'req/s':>7}  {'avg ms':>8}  {'p95 ms':>8}  {'errors':>6}"
    print(header)
    print("-" * len(header))

    with open(args.out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["time", "users", "requests", "rps", "avg_ms",
                                                "p95_ms", "errors", "error_pct"])
        writer.writeheader()
        for users in steps:
            stats = summarise(run_step(args.url, users, args.step_seconds, args.timeout),
                              args.step_seconds)
            now = datetime.now().strftime("%H:%M:%S")
            row = {"time": now, "users": users, **stats}
            writer.writerow(row)
            fh.flush()
            print(f"{now:8}  {users:>5}  {stats['requests']:>8}  {stats['rps']:>7}  "
                  f"{stats['avg_ms']:>8}  {stats['p95_ms']:>8}  {stats['errors']:>6}", flush=True)

    print(f"\nLoad finished. Results saved to {args.out}")


if __name__ == "__main__":
    main()
