#!/usr/bin/env python3
"""Measure concurrent cold-load behavior of the runtime AI anagram cache."""
import argparse
import json
import platform
import resource
import sys
import threading
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ai_player import load_sig_words  # noqa: E402


def peak_rss_kib():
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value / 1024) if platform.system() == "Darwin" else int(value)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()

    clear = getattr(load_sig_words, "cache_clear", None)
    if clear:
        clear()
    barrier = threading.Barrier(args.threads)
    results = []
    errors = []

    def worker():
        try:
            barrier.wait()
            started = time.perf_counter()
            value = load_sig_words("strict")
            results.append({
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                "object_id": id(value),
                "signature_count": len(value),
                "word_count": sum(len(words) for words in value.values()),
            })
        except Exception as err:  # pragma: no cover - audit diagnostics
            errors.append(repr(err))

    tracemalloc.start()
    initial_rss = peak_rss_kib()
    started = time.perf_counter()
    threads = [threading.Thread(target=worker) for _ in range(args.threads)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed_ms = (time.perf_counter() - started) * 1000
    current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    final_rss = peak_rss_kib()
    tracemalloc.stop()

    output = {
        "threads": args.threads,
        "elapsed_ms": round(elapsed_ms, 3),
        "initial_peak_rss_kib": initial_rss,
        "final_peak_rss_kib": final_rss,
        "peak_rss_growth_kib": final_rss - initial_rss,
        "tracemalloc_current_bytes": current_bytes,
        "tracemalloc_peak_bytes": peak_bytes,
        "distinct_result_objects": len(set(item["object_id"] for item in results)),
        "results": results,
        "errors": errors,
    }
    path = ROOT / args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
