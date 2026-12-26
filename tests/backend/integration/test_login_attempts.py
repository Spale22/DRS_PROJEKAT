from concurrent.futures import ThreadPoolExecutor
import os
from secrets import token_bytes, token_hex
from threading import Barrier
import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.keys import redis_key
from backend.infra.redis.login import RedisLoginAttempts
from backend.services.errors import Unavailable
from backend.services.login import (
    InvalidCredentials,
    LoginAccount,
    LoginService,
    LoginThrottled,
)


@pytest.fixture
def protection():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to a disposable Redis instance.")
    owned = []
    with build_redis(RedisSettings(url)) as client:

        def make(*, email=None, ip=None, secret=None):
            email = email or f"login-{uuid4().hex}@example.test"
            ip = ip or f"2001:db8::{token_hex(2)}:{token_hex(2)}"
            attempts = RedisLoginAttempts(client, secret or token_bytes(32))
            failed, block = attempts._account_keys(email)
            ip_key = redis_key(f"auth:ip:{ip}")
            owned.extend((failed, block, ip_key))
            return SimpleNamespace(
                client=client,
                attempts=attempts,
                email=email,
                ip=ip,
                failed=failed,
                block=block,
                ip_key=ip_key,
            )

        try:
            yield make
        finally:
            if owned:
                client.delete(*owned)


def fail(p):
    p.attempts.check(p.email, p.ip)
    p.attempts.finish(p.email, succeeded=False)


def test_third_failure_blocks_for_fifteen_minutes_and_does_not_extend_the_block(
    protection,
):
    p = protection()
    fail(p)
    fail(p)
    with pytest.raises(LoginThrottled) as raised:
        fail(p)
    assert raised.value.retry_after_seconds == 900
    assert 899_000 < p.client.pttl(p.block) <= 900_000
    assert not p.client.exists(p.failed)
    p.client.pexpire(p.block, 5_000)
    before = p.client.pttl(p.block)
    for succeeded in (False, True):
        with pytest.raises(LoginThrottled) as blocked:
            p.attempts.finish(p.email, succeeded=succeeded)
        assert 1 <= blocked.value.retry_after_seconds <= 5
    with pytest.raises(LoginThrottled):
        p.attempts.check(p.email, p.ip)
    assert 0 < p.client.pttl(p.block) <= before


def test_success_after_two_failures_resets_only_the_account_counter(protection):
    p = protection()
    fail(p)
    fail(p)
    p.attempts.check(p.email, p.ip)
    p.attempts.finish(p.email, succeeded=True)
    assert not p.client.exists(p.failed, p.block)
    assert p.client.get(p.ip_key) == b"3"
    fail(p)
    assert p.client.zcard(p.failed) == 1
    assert 899_000 < p.client.pttl(p.failed) <= 900_000


def test_failure_window_uses_server_time_and_discards_only_old_failures(protection):
    p = protection()
    seconds, micros = p.client.time()
    now = seconds * 1000 + micros // 1000
    p.client.zadd(p.failed, {"old": now - 901_000, "recent": now - 5_000})
    p.client.pexpire(p.failed, 900_000)
    fail(p)
    assert p.client.zcard(p.failed) == 2
    assert p.client.zscore(p.failed, "old") is None
    assert p.client.zscore(p.failed, "recent") is not None
    with pytest.raises(LoginThrottled):
        fail(p)


def test_success_cannot_clear_a_concurrent_third_failure(protection):
    p = protection()
    fail(p)
    fail(p)
    # The good request passes its first check, then hashes while a bad one ends.
    p.attempts.check(p.email, p.ip)
    with pytest.raises(LoginThrottled):
        fail(p)
    with pytest.raises(LoginThrottled):
        p.attempts.finish(p.email, succeeded=True)
    assert p.client.exists(p.block)


def test_parallel_failures_are_atomic(protection):
    p = protection()
    barrier = Barrier(12)

    def attempt(_):
        p.attempts.check(p.email, p.ip)
        barrier.wait(timeout=10)
        try:
            p.attempts.finish(p.email, succeeded=False)
            return "failed"
        except LoginThrottled:
            return "blocked"

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count("failed") == 2
    assert results.count("blocked") == 10
    assert 899_000 < p.client.pttl(p.block) <= 900_000
    assert not p.client.exists(p.failed)


def test_block_expiry_allows_a_fresh_attempt(protection):
    p = protection()
    p.client.set(p.block, b"1", px=100)
    with pytest.raises(LoginThrottled):
        p.attempts.check(p.email, p.ip)
    deadline = time.monotonic() + 3
    while p.client.exists(p.block) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not p.client.exists(p.block)
    fail(p)
    assert p.client.zcard(p.failed) == 1


def test_ip_limit_is_shared_across_emails_and_does_not_extend_its_ttl(protection):
    p = protection()
    other = protection(ip=p.ip)
    for _ in range(30):
        p.attempts.check(p.email, p.ip)
        p.attempts.finish(p.email, succeeded=True)
    ttl = p.client.pttl(p.ip_key)
    with pytest.raises(LoginThrottled) as raised:
        other.attempts.check(other.email, other.ip)
    assert 1 <= raised.value.retry_after_seconds <= 60
    assert 0 < p.client.pttl(p.ip_key) <= ttl
    assert p.client.get(p.ip_key) == b"30"
    assert not p.client.exists(p.block, other.block)
    fresh_ip = protection(email=p.email)
    fresh_ip.attempts.check(fresh_ip.email, fresh_ip.ip)


def test_hmac_keys_normalize_email_and_do_not_expose_it(protection):
    p = protection()
    assert p.attempts._account_keys(" " + p.email.upper() + " ") == (p.failed, p.block)
    different_secret = protection(email=p.email)
    assert different_secret.failed != p.failed
    assert p.failed.startswith("fishing:v1:auth:failed:")
    assert len(p.failed.rsplit(":", 1)[1]) == 64
    assert p.email not in p.failed + p.block


@pytest.mark.parametrize("known", [False, True])
def test_unknown_and_known_accounts_use_the_same_actual_redis_block(protection, known):
    p = protection()
    accounts = Mock()
    accounts.by_email.return_value = (
        LoginAccount("42", "fisher", 1, "hash") if known else None
    )
    service = LoginService(accounts, p.attempts, Mock(return_value=False))
    for _ in range(2):
        with pytest.raises(InvalidCredentials):
            service.authenticate(p.email, "wrong", client_ip=p.ip)
    with pytest.raises(LoginThrottled):
        service.authenticate(p.email, "wrong", client_ip=p.ip)
    calls = accounts.by_email.call_count
    with pytest.raises(LoginThrottled):
        service.authenticate(p.email, "correct", client_ip=p.ip)
    assert accounts.by_email.call_count == calls


def test_a_persistent_block_marker_fails_closed(protection):
    p = protection()
    p.client.set(p.block, b"1")
    with pytest.raises(Unavailable):
        p.attempts.check(p.email, p.ip)
    with pytest.raises(Unavailable):
        p.attempts.finish(p.email, succeeded=True)
