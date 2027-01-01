"""Start the local KaasLens web application."""

import os
import socket
import webbrowser
from argparse import ArgumentParser
from threading import Thread

import uvicorn

HOST = "127.0.0.1"


def open_browser(url: str) -> None:
    try:
        if webbrowser.open(url):
            return
    except OSError, webbrowser.Error:
        pass
    print(f"Could not open your default browser. Open {url} manually.", flush=True)


class BrowserServer(uvicorn.Server):
    """Open the actual bound address only after application startup succeeds."""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if not self.started or self.should_exit:
            return
        port = self.servers[0].sockets[0].getsockname()[1]
        url = f"http://{HOST}:{port}/"
        print(f"KaasLens is running at {url}", flush=True)
        print("Keep this window open. Press Ctrl+C here to stop KaasLens.", flush=True)
        # Some browser commands block until their window closes.
        Thread(target=open_browser, args=(url,), daemon=True).start()


def main() -> None:
    parser = ArgumentParser(description="Start KaasLens on localhost.")
    parser.add_argument(
        "--port", type=int, help="Local port (default 8000, automatic with --open)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--open",
        action="store_true",
        help="Use your per-user profile and open the default browser",
    )
    mode.add_argument(
        "--reload",
        action="store_true",
        help="Restart on Python file changes during development",
    )
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if not args.open:
        uvicorn.run(
            "app.fast_api:app",
            host=HOST,
            port=args.port or 8000,
            reload=args.reload,
            access_log=False,
        )
        return

    # Set the profile before Uvicorn imports the app and starts retention cleanup.
    os.environ["KAASLENS_USER_PROFILE"] = "1"
    config = uvicorn.Config(
        "app.fast_api:app", host=HOST, port=args.port or 0, access_log=False
    )
    server = BrowserServer(config)
    try:
        server.run()
    except KeyboardInterrupt:
        return
    if not server.started:
        raise SystemExit("KaasLens could not start. Check the messages above.")


if __name__ == "__main__":
    main()
