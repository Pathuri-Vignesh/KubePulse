#!/usr/bin/env python3
"""
ContainerOps Traffic & Fault Generator (Python stdlib only - zero extra pip installs needed)

Modes:
  normal      -> Steady catalog + order traffic (0% forced errors)
  error-burst -> Mixes normal traffic with deterministic /api/simulate/error calls (>5% 5xx)
                 to reliably trigger the High5xxErrorRate (>1% for 2m) alert.
  spike       -> High concurrency load to test HPA autoscaling and latency percentiles.

Examples:
  python3 scripts/05-traffic-generator.py --url http://containerops.local --mode normal --duration 120
  python3 scripts/05-traffic-generator.py --url http://containerops.local --mode error-burst --duration 180
"""

import argparse
import concurrent.futures
import json
import random
import time
import urllib.error
import urllib.request
from collections import Counter

SKUS = ["SKU-K8S-01", "SKU-OBS-02", "SKU-DOC-03", "SKU-SLO-04"]


def send_request(base_url: str, mode: str) -> int:
    roll = random.random()

    if mode == "error-burst" and roll < 0.15:
        req = urllib.request.Request(f"{base_url}/api/simulate/error", method="GET")
    elif roll < 0.55:
        req = urllib.request.Request(f"{base_url}/api/catalog", method="GET")
    else:
        payload = json.dumps(
            {
                "item_id": random.choice(SKUS),
                "quantity": random.randint(1, 3),
                "customer_id": f"cust-{random.randint(100, 999)}",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/api/orders",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def main():
    parser = argparse.ArgumentParser(description="ContainerOps Load & Alert Traffic Generator")
    parser.add_argument("--url", default="http://containerops.local", help="API Gateway base URL")
    parser.add_argument("--mode", choices=["normal", "error-burst", "spike"], default="normal")
    parser.add_argument("--duration", type=int, default=180, help="Run duration in seconds")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent worker threads")
    parser.add_argument("--delay", type=float, default=0.25, help="Delay between requests per worker (s)")
    args = parser.parse_args()

    workers = 12 if args.mode == "spike" else args.workers
    delay = 0.05 if args.mode == "spike" else args.delay
    base_url = args.url.rstrip("/")

    print(f"[*] Starting traffic generator: url={base_url} mode={args.mode} duration={args.duration}s workers={workers}")
    end_time = time.time() + args.duration
    stats = Counter()

    def worker():
        local_counts = Counter()
        while time.time() < end_time:
            code = send_request(base_url, args.mode)
            local_counts[code] += 1
            time.sleep(delay)
        return local_counts

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker) for _ in range(workers)]
        for fut in concurrent.futures.as_completed(futures):
            stats.update(fut.result())

    total = sum(stats.values())
    err_5xx = sum(v for k, v in stats.items() if 500 <= k < 600)
    pct_5xx = (err_5xx / total * 100.0) if total else 0.0

    print("\n=== Traffic Summary ===")
    print(f"Total requests: {total}")
    for code, count in sorted(stats.items()):
        print(f"  HTTP {code}: {count}")
    print(f"5xx Error Rate: {pct_5xx:.2f}%")


if __name__ == "__main__":
    main()
