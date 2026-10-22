import pytest

from app.config import ConfigError, load_settings, parse_pinned_pairs


def test_defaults_when_env_empty():
    s = load_settings({})
    assert s.auth_adapter == "heylark"
    assert s.admin_tg_ids == []
    assert s.pinned_pairs == []


def test_admin_ids_parsed():
    s = load_settings({"ADMIN_TG_IDS": "1001, 1002"})
    assert s.admin_tg_ids == [1001, 1002]


def test_admin_ids_invalid():
    with pytest.raises(ConfigError):
        load_settings({"ADMIN_TG_IDS": "abc"})


def test_pinned_pairs_parsed():
    assert parse_pinned_pairs("111:222, 333:444") == [(111, 222), (333, 444)]


@pytest.mark.parametrize("raw", ["111", "a:b", "111:"])
def test_pinned_pairs_invalid_does_not_echo_values(raw):
    with pytest.raises(ConfigError) as exc:
        parse_pinned_pairs(raw)
    assert raw not in str(exc.value)


def test_pinned_pairs_hidden_from_repr():
    s = load_settings({"SANTA_PINNED_PAIRS": "111:222"})
    assert "111" not in repr(s)


def test_dev_participants_parsed():
    assert load_settings({"DEV_PARTICIPANTS": "1001,1002"}).dev_participants == [1001, 1002]
    with pytest.raises(ConfigError):
        load_settings({"DEV_PARTICIPANTS": "x"})


def test_allow_dev_auth_flag():
    assert load_settings({}).allow_dev_auth is False
    assert load_settings({"ALLOW_DEV_AUTH": "true"}).allow_dev_auth is True
