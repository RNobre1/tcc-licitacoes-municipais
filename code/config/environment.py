import os
from urllib.parse import urlsplit


def _parse_csv(raw_value: str) -> list[str]:
    return [item for item in map(str.strip, raw_value.split(",")) if item]


def load_environment(env=None):
    if env is None:
        env = os.environ

    debug = env.get("DEBUG", "False").lower() in ("1", "true", "yes")
    secret_key = env.get("SECRET_KEY", "").strip()

    if not secret_key:
        raise RuntimeError("SECRET_KEY environment variable is required")

    if debug:
        # Local development mode must never answer on public hostnames.
        allowed_hosts = ["127.0.0.1", "localhost", "[::1]"]
    else:
        allowed_hosts = _parse_csv(env.get("ALLOWED_HOSTS", ""))
        for host in allowed_hosts:
            if host == "*" or host.startswith("."):
                raise RuntimeError(
                    "ALLOWED_HOSTS cannot contain '*' or leading-dot wildcards when DEBUG is False"
                )

    test_name = env.get("DATABASE_TEST_NAME", "").strip() or None
    if test_name is not None and not test_name.startswith("test_"):
        # Django drops the test database after the run, so any other name could erase a real one.
        raise RuntimeError("DATABASE_TEST_NAME must start with test_")

    db_config = {
        "HOST": env.get("DATABASE_HOST", "127.0.0.1"),
        "PORT": env.get("DATABASE_PORT", "5433"),
        "NAME": env.get("DATABASE_NAME", "preparatory_phase"),
        "USER": env.get("DATABASE_USER", "preparatory_phase"),
        "PASSWORD": env.get("DATABASE_PASSWORD", ""),
        "TEST_NAME": test_name,
    }

    return debug, secret_key, allowed_hosts, db_config


def load_security_environment(env=None, debug=None):
    if env is None:
        env = os.environ

    if debug is None:
        debug = env.get("DEBUG", "False").lower() in ("1", "true", "yes")

    csrf_trusted_origins = _parse_csv(env.get("CSRF_TRUSTED_ORIGINS", ""))
    for origin in csrf_trusted_origins:
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or "*" in origin
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError(
                "CSRF_TRUSTED_ORIGINS entries must be bare HTTPS origins "
                "without '*', paths, or trailing slashes"
            )

    return {
        "SESSION_COOKIE_SECURE": not debug,
        "CSRF_COOKIE_SECURE": not debug,
        "SECURE_PROXY_SSL_HEADER": None if debug else ("HTTP_X_FORWARDED_PROTO", "https"),
        "CSRF_TRUSTED_ORIGINS": csrf_trusted_origins,
        "SECURE_HSTS_SECONDS": 0 if debug else 86400,
        "SECURE_HSTS_INCLUDE_SUBDOMAINS": False,
        "SECURE_HSTS_PRELOAD": False,
        "SECURE_SSL_REDIRECT": False,
        "USE_X_FORWARDED_HOST": False,
    }


DEBUG, SECRET_KEY, ALLOWED_HOSTS, DATABASE_CONFIG = load_environment()
