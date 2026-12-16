"""Configure logging once per process: to the console and to logs/pipeline_<date>.log.

Only entry points (a module's main() or run_pipeline.py) call setup_logging.
Library functions just use logging.getLogger(__name__) and log.
"""
import logging

from src.config import ROOT


def setup_logging(as_of) -> None:
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_dir / f"pipeline_{as_of}.log", encoding="utf-8"),
        ],
    )