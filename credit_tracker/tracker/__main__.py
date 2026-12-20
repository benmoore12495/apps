"""python -m tracker [extract|build|report|all] [--only src1,src2] [--cmbs-mode auto|discover|track]"""
import argparse
import importlib
import logging
import sys
import time
import traceback

SOURCES = ["rates", "bls", "cfpb_nmdb", "realtor", "hmda", "sba", "fdic", "evictions", "cmbs", "paid_listings", "listings"]


def extract(only, cmbs_mode):
    failures = []
    for name in only or SOURCES:
        t = time.time()
        logging.info("=== extract %s", name)
        try:
            mod = importlib.import_module(f"tracker.sources.{name}")
            mod.run(mode=cmbs_mode) if name == "cmbs" else mod.run()
            logging.info("=== %s ok (%.0fs)", name, time.time() - t)
        except Exception:  # noqa: BLE001 -- one source failing shouldn't sink the run
            failures.append(name)
            logging.error("=== %s FAILED\n%s", name, traceback.format_exc())
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["extract", "build", "report", "all"])
    ap.add_argument("--only", default="")
    ap.add_argument("--cmbs-mode", default="auto")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    failures = []
    if a.step in ("extract", "all"):
        failures = extract([s for s in a.only.split(",") if s], a.cmbs_mode)
    if a.step in ("build", "all"):
        from tracker import build
        build.run()
    if a.step in ("report", "all"):
        from tracker import report
        report.run()
    if failures:
        logging.warning("sources failed: %s", failures)
        sys.exit(2 if a.step == "extract" else 0)


if __name__ == "__main__":
    main()
