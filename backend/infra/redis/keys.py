KEY_PREFIX = "fishing:v1:"


def redis_key(key: str) -> str:
    """Qualify an application-relative key for raw Redis commands."""
    return f"{KEY_PREFIX}{key}"
