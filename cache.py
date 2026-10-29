"""The hosted service caches every endpoint's answer in Postgres for the
TTLs in lowes/cache_config.py. This copy keeps the same call shape and runs
every request live — add your own cache here if you want one."""


def cached_call(namespace, data, fn, ttl, cache=True, refresh=False):
    return fn(**data)
