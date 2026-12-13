import argparse
import sys

from .server import main


def cli():
    """Entry point for `python -m outlier_radar` and the `outlier-radar` command installed by pip."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="outlier-radar", description="Find YouTube outlier videos locally.")
    ap.add_argument("--port", type=int, default=5193, help="port to use (the next free one is taken if busy)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser on start")
    a = ap.parse_args()
    main(a.port, not a.no_browser)


if __name__ == "__main__":
    cli()
