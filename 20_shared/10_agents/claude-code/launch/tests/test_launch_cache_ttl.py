"""Card L####: --billing api writes promptCacheTtl from setting claude-code.handoff.api_cache_ttl; subscription never does."""
import importlib.util

from test_launch import LAUNCH


def load_launch():
    spec = importlib.util.spec_from_file_location('launch_ttl', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_api_writes_valid_ttl():
    m = load_launch()
    s = m.apply_billing({}, 'api', '1h')
    assert s['promptCacheTtl'] == '1h' and 'apiKeyHelper' in s


def test_api_skips_missing_or_bad_ttl():
    m = load_launch()
    assert 'promptCacheTtl' not in m.apply_billing({}, 'api', None)
    assert 'promptCacheTtl' not in m.apply_billing({}, 'api', '2h')


def test_subscription_never_writes_ttl():
    m = load_launch()
    s = m.apply_billing({'apiKeyHelper': 'x'}, 'subscription', '1h')
    assert 'promptCacheTtl' not in s and 'apiKeyHelper' not in s


def test_relaunch_drops_stale_ttl():
    m = load_launch()
    assert 'promptCacheTtl' not in m.apply_billing({'promptCacheTtl': '1h'}, 'subscription', None)
    assert 'promptCacheTtl' not in m.apply_billing({'promptCacheTtl': '1h'}, 'api', None)
