"""Start the local LedgerLens web application."""

from argparse import ArgumentParser

import uvicorn


def main() -> None:
    parser = ArgumentParser(description="Start LedgerLens on localhost.")
    parser.add_argument("--port", type=int, default=8000, help="Local port (default: 8000)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    uvicorn.run("app.fast_api:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
