"""Start the local KaasLens web application."""

from argparse import ArgumentParser

import uvicorn


def main() -> None:
    parser = ArgumentParser(description="Start KaasLens on localhost.")
    parser.add_argument("--port", type=int, default=8000, help="Local port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Restart on Python file changes during development")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    uvicorn.run("app.fast_api:app", host="127.0.0.1", port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
