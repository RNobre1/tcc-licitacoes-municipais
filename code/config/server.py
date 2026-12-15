import os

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
        "max_request_body_size": 1024 * 1024,
    }


def main() -> None:
    from django.conf import settings

    from config.wsgi import application

    options = build_waitress_options(debug=settings.DEBUG)
    waitress.serve(application, **options)


if __name__ == "__main__":
    main()
