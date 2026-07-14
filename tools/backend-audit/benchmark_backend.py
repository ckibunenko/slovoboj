#!/usr/bin/env python3
"""Reproducible local HTTP/RSS benchmark for the RečMeč stdlib backend."""
import argparse
import concurrent.futures
import gzip
import http.client
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]


def percentile(values, pct):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * pct)))
    return ordered[index]


def summarize(samples):
    totals = [sample["total_ms"] for sample in samples]
    ttfb = [sample["ttfb_ms"] for sample in samples]
    return {
        "count": len(samples),
        "errors": sum(sample["status"] >= 500 for sample in samples),
        "p50_ms": round(percentile(totals, 0.50), 3),
        "p90_ms": round(percentile(totals, 0.90), 3),
        "p95_ms": round(percentile(totals, 0.95), 3),
        "p99_ms": round(percentile(totals, 0.99), 3),
        "ttfb_p50_ms": round(percentile(ttfb, 0.50), 3),
        "ttfb_p95_ms": round(percentile(ttfb, 0.95), 3),
        "mean_ms": round(statistics.fmean(totals), 3),
        "payload_bytes": samples[-1]["payload_bytes"],
        "gzip_bytes": samples[-1]["gzip_bytes"],
        "statuses": sorted(set(sample["status"] for sample in samples)),
    }


def request(port, method, path, payload=None, headers=None, raw_body=None, timeout=20):
    encoded = raw_body
    request_headers = dict(headers or {})
    if payload is not None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    started = time.perf_counter()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(method, path, body=encoded, headers=request_headers)
        response = conn.getresponse()
        first_byte = time.perf_counter()
        body = response.read()
        finished = time.perf_counter()
        return {
            "status": response.status,
            "ttfb_ms": (first_byte - started) * 1000,
            "total_ms": (finished - started) * 1000,
            "payload_bytes": len(body),
            "gzip_bytes": len(gzip.compress(body)),
            "headers": dict(response.getheaders()),
            "body": body,
        }
    finally:
        conn.close()


def json_request(port, method, path, payload=None, headers=None, timeout=20):
    result = request(port, method, path, payload, headers, timeout=timeout)
    result["json"] = json.loads(result["body"].decode("utf-8"))
    return result


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def rss_kib(pid):
    result = subprocess.run(
        ["ps", "-o", "rss=", "-p", str(pid)], check=False,
        capture_output=True, text=True)
    text = result.stdout.strip()
    return int(text) if text else None


def cpu_percent(pid):
    result = subprocess.run(
        ["ps", "-o", "%cpu=", "-p", str(pid)], check=False,
        capture_output=True, text=True)
    text = result.stdout.strip()
    return float(text) if text else None


def wait_for_health(port, timeout=30):
    started = time.perf_counter()
    last_error = None
    while time.perf_counter() - started < timeout:
        try:
            result = json_request(port, "GET", "/api/health", timeout=1)
            if result["status"] == 200:
                return (time.perf_counter() - started) * 1000
        except (OSError, ValueError, http.client.HTTPException) as err:
            last_error = str(err)
        time.sleep(0.025)
    raise RuntimeError(f"server did not become healthy: {last_error}")


def wait_for_warmup(pid, minimum_seconds=3, timeout=45):
    started = time.perf_counter()
    samples = []
    stable = 0
    previous = None
    while time.perf_counter() - started < timeout:
        current = rss_kib(pid)
        samples.append({"elapsed_s": round(time.perf_counter() - started, 3),
                        "rss_kib": current, "cpu_percent": cpu_percent(pid)})
        if previous is not None and current is not None and abs(current - previous) <= 1024:
            stable += 1
        else:
            stable = 0
        previous = current
        if time.perf_counter() - started >= minimum_seconds and stable >= 3:
            break
        time.sleep(0.5)
    return samples


def strip_body(sample):
    return {key: value for key, value in sample.items() if key not in ("body", "json")}


def run_flow(port, name, method, path, count, payload=None, headers=None):
    samples = []
    for _ in range(count):
        samples.append(strip_body(request(port, method, path, payload, headers)))
    return {"name": name, "summary": summarize(samples), "samples": samples}


def find_legal_move(port, rack):
    letters = [letter for letter in rack if letter != "?"]
    for first_index, first in enumerate(letters):
        for second_index, second in enumerate(letters):
            if first_index == second_index:
                continue
            placements = [
                {"row": 7, "col": 7, "letter": first},
                {"row": 7, "col": 8, "letter": second},
            ]
            preview = json_request(port, "POST", "/api/preview",
                                   {"placements": placements})
            if preview["status"] == 200:
                return placements
    return None


def benchmark_ai_moves(port, count=5):
    samples = []
    for seed in range(1, count + 20):
        state = json_request(port, "POST", "/api/new-game", {
            "preset": "klasik", "playerNames": ["Audit", "AI"],
            "seed": seed, "vsAi": True, "aiDifficulty": "easy",
        })["json"]["state"]
        placements = find_legal_move(port, state["rack"])
        if not placements:
            continue
        result = request(port, "POST", "/api/move", {"placements": placements},
                         timeout=30)
        samples.append(strip_body(result))
        if len(samples) >= count:
            break
    if len(samples) < count:
        raise RuntimeError(f"only {len(samples)} legal AI benchmark moves found")
    return {"name": "ai_move_easy", "summary": summarize(samples), "samples": samples}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    port = free_port()
    with tempfile.TemporaryDirectory(prefix="recmec-backend-audit-") as local_dir:
        env = os.environ.copy()
        env.update({
            "HOST": "127.0.0.1", "PORT": str(port),
            "RECMEC_LOCAL_DIR": local_dir,
            "RECMEC_ONLINE_CREATE_KEY": "audit-secret",
            "RECMEC_PUBLIC_BASE_URL": f"http://127.0.0.1:{port}",
            "PYTHONUNBUFFERED": "1",
        })
        started = time.perf_counter()
        process = subprocess.Popen(
            [sys.executable, "src/web_server.py"], cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            cold_start_ms = wait_for_health(port)
            spawn_to_health_ms = (time.perf_counter() - started) * 1000
            startup_rss = rss_kib(process.pid)
            warmup_samples = wait_for_warmup(process.pid)
            warm_rss = rss_kib(process.pid)

            authorized = {"createKey": "audit-secret", "preset": "klasik",
                          "playerNames": ["Audit 1", "Audit 2"], "seed": 42}
            created = json_request(port, "POST", "/api/online/new-game", authorized)
            link = created["json"]["links"][0]
            query = parse_qs(urlparse(link).query)
            online_path = "/api/online/state?game={}&token={}".format(
                query["game"][0], query["token"][0])

            json_request(port, "POST", "/api/new-game", {
                "preset": "klasik", "playerNames": ["Audit 1", "Audit 2"],
                "seed": 42,
            })
            iterations = 25 if args.quick else 100
            flows = [
                run_flow(port, "health", "GET", "/api/health", iterations),
                run_flow(port, "config", "GET", "/api/config", iterations),
                run_flow(port, "hotseat_state", "GET", "/api/state", iterations),
                run_flow(port, "new_hotseat_game", "POST", "/api/new-game",
                         max(10, iterations // 2), {
                             "preset": "klasik", "playerNames": ["Audit 1", "Audit 2"],
                             "seed": 42,
                         }),
                run_flow(port, "new_online_game_sqlite", "POST", "/api/online/new-game",
                         max(10, iterations // 2), authorized),
                run_flow(port, "online_state_sqlite", "GET", online_path, iterations),
            ]

            concurrency_count = 100 if args.quick else 500
            throughput_started = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
                concurrent_samples = list(executor.map(
                    lambda _: strip_body(request(port, "GET", "/api/health")),
                    range(concurrency_count)))
            throughput_seconds = time.perf_counter() - throughput_started

            ai = benchmark_ai_moves(port, 2 if args.quick else 5)

            malformed = strip_body(request(
                port, "POST", "/api/new-game", raw_body=b"{",
                headers={"Content-Type": "application/json"}))
            auth_failure = strip_body(request(
                port, "POST", "/api/online/new-game", {"preset": "klasik"}))

            soak_samples = []
            soak_count = 300 if args.quick else 2000
            soak_started = time.perf_counter()
            for index in range(soak_count):
                request(port, "GET", "/api/state")
                if index % 100 == 0 or index == soak_count - 1:
                    soak_samples.append({"request": index + 1, "rss_kib": rss_kib(process.pid)})
            soak_seconds = time.perf_counter() - soak_started
            final_rss = rss_kib(process.pid)
            time.sleep(1)
            idle_rss = rss_kib(process.pid)

            home = request(port, "GET", "/")
            host_probe = json_request(
                port, "POST", "/api/online/new-game", authorized,
                headers={"Host": "attacker.example", "X-Forwarded-Proto": "https"})
            oversized = request(
                port, "POST", "/api/unknown", {"padding": "x" * (64 * 1024)})

            output = {
                "meta": {
                    "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "python": sys.version,
                    "platform": platform.platform(),
                    "pid": process.pid,
                    "quick": args.quick,
                },
                "startup": {
                    "cold_start_ms": round(cold_start_ms, 3),
                    "process_spawn_to_health_ms": round(spawn_to_health_ms, 3),
                    "startup_rss_kib": startup_rss,
                    "warm_rss_kib": warm_rss,
                    "warmup_samples": warmup_samples,
                },
                "flows": flows + [ai],
                "throughput": {
                    "flow": "health", "concurrency": 16,
                    "request_count": concurrency_count,
                    "duration_s": round(throughput_seconds, 3),
                    "requests_per_second": round(concurrency_count / throughput_seconds, 2),
                    "summary": summarize(concurrent_samples),
                },
                "failure_flows": {"malformed_json": malformed,
                                  "auth_failure": auth_failure},
                "soak": {
                    "flow": "hotseat_state", "request_count": soak_count,
                    "duration_s": round(soak_seconds, 3),
                    "rss_samples": soak_samples,
                    "initial_rss_kib": warm_rss,
                    "peak_rss_kib": max(sample["rss_kib"] for sample in soak_samples),
                    "final_rss_kib": final_rss,
                    "idle_rss_kib": idle_rss,
                },
                "security_probes": {
                    "home_headers": home["headers"],
                    "host_header_invite": host_probe["json"].get("links", [""])[0],
                    "oversized_request_status": oversized["status"],
                    "oversized_request_total_ms": round(oversized["total_ms"], 3),
                },
            }
            output_path = ROOT / args.output
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
            print(json.dumps({
                "output": str(output_path),
                "cold_start_ms": output["startup"]["cold_start_ms"],
                "warm_rss_mib": round(warm_rss / 1024, 2),
                "health_rps": output["throughput"]["requests_per_second"],
                "ai_p95_ms": ai["summary"]["p95_ms"],
                "soak_growth_kib": idle_rss - warm_rss,
            }, indent=2))
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
