import os
import sys

import waitress


def build_waitress_options(env=None, debug=None) -> dict:
    """Build Waitress options bound to loopback behind Tailscale Serve/Funnel."""
    if env is None:
        env = os.environ

    if debug is None:
        debug = env.get("DEBUG", "False").lower() in ("1", "true", "yes")

    if debug:
        raise RuntimeError("Refusing to start Waitress when DEBUG is True")

    host = (env.get("APP_HOST", "127.0.0.1") or "127.0.0.1").strip()
    if host != "127.0.0.1":
        raise RuntimeError("Waitress must listen on 127.0.0.1 only")

    raw_port = (env.get("APP_PORT", "8000") or "8000").strip()
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError("APP_PORT must be an integer between 0 and 65535") from exc
    if not (0 <= port <= 65535):
        raise RuntimeError("APP_PORT must be an integer between 0 and 65535")

    return {
        "host": "127.0.0.1",
        "port": port,
        "trusted_proxy": "127.0.0.1",
        "trusted_proxy_count": 1,
        "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto"},
        "clear_untrusted_proxy_headers": True,
        # Room for a spreadsheet with a logo, and for the check of a thousand items.
        "max_request_body_size": 4 * 1024 * 1024,
    }


def run_first_search() -> None:
    """Search once before answering: the first search loads the model and takes some 15 seconds.

    The server starts even when it fails, because the other pages do not need the search.
    """
    from pricing import views

    try:
        views.search_function(
            query="papel sulfite A4", date_window=views.get_screening_date_window(), limit=1
        )
    except Exception as error:
        print(f"The first search failed: {type(error).__name__}", file=sys.stderr)


def main() -> None:
    from django.conf import settings

    from config.wsgi import application

    options = build_waitress_options(debug=settings.DEBUG)
    run_first_search()
    waitress.serve(application, **options)


if __name__ == "__main__":
    main()
