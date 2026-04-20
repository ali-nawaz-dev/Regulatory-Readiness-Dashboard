from functools import lru_cache


class Settings:
    env: str = "dev"
    cache_prefix: str = "/.cache"
    DEFAULT_PATHS: dict[str, str] = {
        "agent_dbs": f"{cache_prefix}/agent_dbs",
    }


@lru_cache
def get_settings():
    return Settings()
