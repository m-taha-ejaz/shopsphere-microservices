#!/usr/bin/env python3
"""Availability probe for ShopSphere (CSC418 lab project, FA23-BCT-028).

Sends one request at a time to the frontend, rotating through pages that use
every backend service, and records whether each request succeeded. Use it while
pods are being killed or a rolling update is running, to show whether users
would have noticed.

    python3 load/availability_probe.py --label rollout --out availability-rollout.csv

Press Ctrl+C to stop: it prints a summary and writes every request to a CSV file.
Standard library only.
"""
import argparse
import csv
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, OrderedDict
from datetime import datetime

VERSION_RE = re.compile(r"version <code>([^<]+)</code>")
POD_RE = re.compile(r'id="pod-name">([^<]+)<')


def probe(url, timeout):
    """Return (status, ms, version, pod, error)."""
    started = time.perf_counter()
    req = urllib.request.Request(url, headers={"Connection": "close",
                                               "User-Agent": "shopsphere-availability-probe"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            status, error = resp.status, ""
    except urllib.error.HTTPError as exc:          # 4xx/5xx: still a response
        body = exc.read().decode("utf-8", "replace")
        status, error = exc.code, f"HTTP {exc.code}"
    except Exception as exc:                        # refused, reset, timeout ...
        body, status, error = "", 0, type(exc).__name__ + ": " + str(getattr(exc, "reason", exc))
    ms = (time.perf_counter() - started) * 1000
    version = (VERSION_RE.search(body) or [None, "-"])[1]
    pod = (POD_RE.search(body) or [None, "-"])[1]
    return status, ms, version, pod, error


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://192.168.49.2:30080")
    ap.add_argument("--paths", default="/,/users,/orders,/insights?work=2000",
                    help="comma-separated pages, used in rotation")
    ap.add_argument("--interval", type=float, default=0.2, help="pause between requests, seconds")
    ap.add_argument("--timeout", type=float, default=5)
    ap.add_argument("--report-every", type=float, default=10, help="seconds between summary lines")
    ap.add_argument("--label", default="probe", help="name of the experiment, shown in the summary")
    ap.add_argument("--out", default="availability.csv")
    args = ap.parse_args()

    paths = [p.strip() for p in args.paths.split(",") if p.strip()]
    rows, versions, pods = [], OrderedDict(), set()
    sent = failed = streak = worst_streak = 0
    window_sent = window_failed = 0
    started = time.time()
    next_report = started + args.report_every

    print(f"Probe '{args.label}': {args.url} pages {paths}, every {args.interval}s. Ctrl+C to stop.\n")
    print(f"{'time':<9} {'sent':>6} {'ok':>6} {'failed':>6} {'avail %':>8} {'last 10s':>9}  versions served")
    print("-" * 78)
    try:
        while True:
            path = paths[sent % len(paths)]
            status, ms, version, pod, error = probe(args.url + path, args.timeout)
            now = datetime.now().strftime("%H:%M:%S")
            ok = 200 <= status < 400
            sent += 1
            window_sent += 1
            if ok:
                streak = 0
            else:
                failed += 1
                window_failed += 1
                streak += 1
                worst_streak = max(worst_streak, streak)
                print(f"{now}  !! FAILED {path:<22} {error}")
            if version != "-":
                if version not in versions:
                    versions[version] = [now, now, 0]
                    if len(versions) > 1:
                        print(f"{now}  >> new version now serving: {version}")
                versions[version][1] = now
                versions[version][2] += 1
            if pod != "-" and pod not in pods:
                if pods:                       # don't announce the very first pod
                    print(f"{now}  >> new frontend pod answering: {pod}")
                pods.add(pod)
            rows.append([now, path, status, round(ms, 1), version, pod, error])

            if time.time() >= next_report:
                avail = 100 * (sent - failed) / sent
                recent = 100 * (window_sent - window_failed) / window_sent
                served = ", ".join(f"{v} x{c[2]}" for v, c in versions.items())
                print(f"{now:<9} {sent:>6} {sent - failed:>6} {failed:>6} {avail:>8.2f} {recent:>8.1f}%  {served}")
                window_sent = window_failed = 0
                next_report = time.time() + args.report_every
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass

    if not sent:
        return 0
    duration = time.time() - started
    lat = sorted(r[3] for r in rows if 200 <= r[2] < 400) or [0]
    print("\n" + "=" * 78)
    print(f"SUMMARY '{args.label}'  ({duration:.0f} s, {sent / duration:.1f} req/s)")
    print(f"  requests sent       : {sent}")
    print(f"  successful          : {sent - failed}")
    print(f"  failed              : {failed}   (longest failure streak: {worst_streak})")
    print(f"  availability        : {100 * (sent - failed) / sent:.3f} %")
    p95 = lat[max(0, -(-95 * len(lat) // 100) - 1)]          # nearest-rank percentile
    print(f"  latency avg / p95   : {sum(lat) / len(lat):.0f} ms / {p95:.0f} ms (successful requests)")
    print(f"  frontend pods seen  : {len(pods)}")
    for v, (first, last, count) in versions.items():
        print(f"  version {v:<16}: {count:>5} responses, first {first}, last {last}")
    errors = Counter(r[6] for r in rows if r[6])
    for err, count in errors.most_common(5):
        print(f"  error x{count:<4}: {err}")
    print("=" * 78)

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["time", "path", "status", "latency_ms", "version", "frontend_pod", "error"])
        w.writerows(rows)
    print(f"Every request saved to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
