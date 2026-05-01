"""Tests for SQLite-backed PricingCache."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from terrafinops.utils.cache import DEFAULT_TTL_SECONDS, PricingCache


@pytest.fixture
def cache(tmp_path):
    return PricingCache(tmp_path / "cache.db", ttl_seconds=3600)


# ──────────────────────────────────────────────────────────────────────────── #
# Basic get/set/delete                                                          #
# ──────────────────────────────────────────────────────────────────────────── #

class TestPricingCacheBasics:
    def test_get_miss_returns_none(self, cache):
        result = cache.get("pricing", {"region": "us-east-1", "instance": "t3.micro"})
        assert result is None

    def test_set_then_get_returns_value(self, cache):
        params = {"region": "us-east-1", "instance": "t3.micro"}
        cache.set("pricing", params, {"hourly": 0.0104})
        result = cache.get("pricing", params)
        assert result == {"hourly": 0.0104}

    def test_set_then_get_complex_value(self, cache):
        params = {"key": "complex"}
        value = {"list": [1, 2, 3], "nested": {"a": True}}
        cache.set("ns", params, value)
        assert cache.get("ns", params) == value

    def test_delete_removes_entry(self, cache):
        params = {"k": "v"}
        cache.set("ns", params, 42)
        cache.delete("ns", params)
        assert cache.get("ns", params) is None

    def test_delete_nonexistent_does_not_raise(self, cache):
        cache.delete("ns", {"k": "nonexistent"})  # should not raise

    def test_set_overwrite_updates_value(self, cache):
        params = {"k": "v"}
        cache.set("ns", params, "first")
        cache.set("ns", params, "second")
        assert cache.get("ns", params) == "second"

    def test_different_namespaces_are_independent(self, cache):
        params = {"k": "v"}
        cache.set("ns1", params, "value1")
        cache.set("ns2", params, "value2")
        assert cache.get("ns1", params) == "value1"
        assert cache.get("ns2", params) == "value2"

    def test_different_params_return_different_values(self, cache):
        cache.set("ns", {"k": "a"}, "alpha")
        cache.set("ns", {"k": "b"}, "beta")
        assert cache.get("ns", {"k": "a"}) == "alpha"
        assert cache.get("ns", {"k": "b"}) == "beta"


# ──────────────────────────────────────────────────────────────────────────── #
# TTL expiry                                                                    #
# ──────────────────────────────────────────────────────────────────────────── #

class TestPricingCacheTTL:
    def test_get_returns_none_after_ttl_expires(self, tmp_path):
        cache = PricingCache(tmp_path / "ttl.db", ttl_seconds=3600)
        params = {"k": "v"}

        with patch("time.time", return_value=1000.0):
            cache.set("ns", params, "data")

        # Simulate 2 hours later — age (7200) > ttl (3600)
        with patch("time.time", return_value=8200.0):
            result = cache.get("ns", params)

        assert result is None

    def test_get_returns_value_before_ttl_expires(self, tmp_path):
        cache = PricingCache(tmp_path / "ttl2.db", ttl_seconds=3600)
        params = {"k": "v"}

        with patch("time.time", return_value=1000.0):
            cache.set("ns", params, "data")

        # Simulate 30 minutes later — age (1800) < ttl (3600)
        with patch("time.time", return_value=2800.0):
            result = cache.get("ns", params)

        assert result == "data"

    def test_custom_ttl_overrides_default(self, tmp_path):
        cache = PricingCache(tmp_path / "custom.db", ttl_seconds=86400)
        params = {"k": "v"}

        with patch("time.time", return_value=1000.0):
            # Custom TTL: 60 seconds
            cache.set("ns", params, "short_lived", ttl_seconds=60)

        # Simulate 2 minutes later — age (120) > ttl (60)
        with patch("time.time", return_value=1120.0):
            result = cache.get("ns", params)

        assert result is None

    def test_clear_expired_removes_stale_entries(self, tmp_path):
        cache = PricingCache(tmp_path / "expire.db", ttl_seconds=100)

        with patch("time.time", return_value=0.0):
            cache.set("ns", {"k": "old"}, "stale")
            cache.set("ns", {"k": "fresh"}, "current")

        # Expire the "old" entry by giving it a shorter custom TTL
        with patch("time.time", return_value=0.0):
            cache.set("ns", {"k": "old"}, "stale", ttl_seconds=1)

        # 50 seconds later — "old" (ttl=1) expired, "fresh" (ttl=100) not
        with patch("time.time", return_value=50.0):
            deleted = cache.clear_expired()

        assert deleted >= 1

    def test_clear_expired_returns_zero_when_nothing_expired(self, cache):
        cache.set("ns", {"k": "v"}, "value")  # ttl=3600
        deleted = cache.clear_expired()
        assert deleted == 0


# ──────────────────────────────────────────────────────────────────────────── #
# Stats                                                                         #
# ──────────────────────────────────────────────────────────────────────────── #

class TestPricingCacheStats:
    def test_stats_returns_dict_with_keys(self, cache):
        stats = cache.stats()
        assert "total_entries" in stats
        assert "expired_entries" in stats
        assert "db_path" in stats

    def test_stats_total_entries_counts_correctly(self, cache):
        assert cache.stats()["total_entries"] == 0
        cache.set("ns", {"k": "a"}, 1)
        cache.set("ns", {"k": "b"}, 2)
        assert cache.stats()["total_entries"] == 2

    def test_stats_db_path_as_string(self, cache):
        stats = cache.stats()
        assert isinstance(stats["db_path"], str)


# ──────────────────────────────────────────────────────────────────────────── #
# Initialisation                                                                #
# ──────────────────────────────────────────────────────────────────────────── #

class TestPricingCacheInit:
    def test_creates_parent_directories(self, tmp_path):
        nested = tmp_path / "a" / "b" / "c" / "cache.db"
        cache = PricingCache(nested, ttl_seconds=3600)
        assert nested.exists()

    def test_default_ttl_constant_is_24h(self):
        assert DEFAULT_TTL_SECONDS == 86400
