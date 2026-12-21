"""Start the local LedgerLens web application."""

import uvicorn


def main() -> None:
    uvicorn.run("app.fast_api:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
