import pytest
from pydantic import SecretStr, ValidationError

from litewallet.core.config import Settings, get_settings

SETTINGS_VALUES = {
    'POSTGRES_DB': 'test_db',
    'POSTGRES_USER': 'test_user',
    'POSTGRES_PASSWORD': 'synthetic-password',
}


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in Settings.model_fields:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in SETTINGS_VALUES.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_loads_environment_without_dotenv():
    settings = Settings()
    assert settings.postgres_db == 'test_db'
    assert isinstance(settings.postgres_password, SecretStr)
    assert settings.debug is False


@pytest.mark.parametrize('name', SETTINGS_VALUES)
def test_missing_required_database_setting_is_rejected(monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ('name', 'value'),
    [
        ('POSTGRES_DB', ' '),
        ('POSTGRES_USER', ''),
        ('POSTGRES_HOST', ' '),
        ('POSTGRES_PASSWORD', ''),
        ('POSTGRES_PASSWORD', ' '),
        ('POSTGRES_PORT', 'abc'),
        ('POSTGRES_PORT', '0'),
        ('POSTGRES_PORT', '65536'),
        ('DEBUG', 'maybe'),
        ('LOG_LEVEL', 'VERBOSE'),
        ('APP_ENV', 'invalid'),
        ('APP_NAME', ' '),
    ],
)
def test_invalid_setting_is_rejected_without_exposing_input(
    monkeypatch, name, value
):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()) as error:
        Settings()
    assert 'input_value' not in str(error.value)
    assert 'synthetic-password' not in str(error.value)


def test_settings_precedence(monkeypatch, tmp_path):
    dotenv_port = 5444
    default_port = 5432
    (tmp_path / '.env').write_text(
        'APP_NAME=dotenv\nPOSTGRES_PORT=5444\nDEBUG=true\nUNRELATED=yes\n'
    )
    monkeypatch.setenv('APP_NAME', 'environment')

    settings = Settings(app_name='explicit')

    assert settings.app_name == 'explicit'
    assert settings.postgres_port == dotenv_port
    assert settings.debug is True
    assert Settings().app_name == 'environment'
    assert Settings(_env_file=None).postgres_port == default_port


def test_url_preserves_and_masks_special_character_password(monkeypatch):
    password = 'synthetic$%@#:/?&password'
    monkeypatch.setenv('POSTGRES_PASSWORD', password)
    settings = Settings()
    url = settings.database_url

    assert url.drivername == 'postgresql+psycopg'
    assert url.username == 'test_user'
    assert url.database == 'test_db'
    assert url.password == password
    for representation in (repr(settings), repr(url), str(url)):
        assert password not in representation


def test_cache_can_be_replaced(monkeypatch):
    original = get_settings()
    monkeypatch.setenv('APP_NAME', 'replacement')
    assert get_settings() is original

    get_settings.cache_clear()

    assert get_settings().app_name == 'replacement'
