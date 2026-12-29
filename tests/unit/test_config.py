from pathlib import Path

import pytest
from pydantic import ValidationError

from litewallet.core.config import (
    AppEnvironment,
    ConfigurationError,
    MigrationSettings,
    Settings,
    get_migration_settings,
    get_settings,
)
from litewallet.db.engine import create_engine, postgresql_connection_settings
from tests.support import PRIVATE_MARKER

DEFAULT_POSTGRES_PORT = 5432


@pytest.fixture
def config_dir(
    tmp_path: Path, isolated_environment: None, monkeypatch: pytest.MonkeyPatch
) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def set_environment(patch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    for key, value in values.items():
        patch.setenv(key, value)


@pytest.mark.parametrize('environment', list(AppEnvironment))
def test_process_selects_each_environment(
    environment: AppEnvironment,
    api_values: dict[str, str],
    config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (config_dir / '.env').write_text('APP_NAME=FromFile\n', encoding='utf-8')
    ca = config_dir / 'ca.pem'
    ca.touch()
    api_values['APP_ENV'] = environment.value
    if environment is AppEnvironment.DEVELOPMENT:
        del api_values['POSTGRES_HOST'], api_values['POSTGRES_PORT']
    if environment is AppEnvironment.PRODUCTION:
        api_values['DATABASE_SSLROOTCERT'] = str(ca)
    set_environment(monkeypatch, api_values)

    settings = get_settings()

    assert settings.app_env is environment
    development = environment is AppEnvironment.DEVELOPMENT
    assert settings.app_name == ('FromFile' if development else 'LiteWallet')
    assert settings.postgres_host == (
        'localhost' if development else '127.0.0.1'
    )
    assert settings.postgres_port == DEFAULT_POSTGRES_PORT
    production = environment is AppEnvironment.PRODUCTION
    assert settings.database_sslmode == (
        'verify-full' if production else 'disable'
    )
    assert settings.log_level == 'INFO'
    assert settings.debug is False
    assert settings.database_echo is False


@pytest.mark.parametrize(
    ('selection', 'message'),
    [
        (None, 'APP_ENV: is required in the process'),
        ('', 'APP_ENV: must be development, test, or production'),
        ('staging', 'APP_ENV: must be development, test, or production'),
    ],
    ids=['missing', 'empty', 'unknown'],
)
def test_dotenv_cannot_select_environment(
    selection: str | None,
    message: str,
    config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (config_dir / '.env').write_text('APP_ENV=development\n', encoding='utf-8')
    if selection is not None:
        monkeypatch.setenv('APP_ENV', selection)
    for load in (get_settings, get_migration_settings):
        with pytest.raises(ConfigurationError, match=message):
            load()


def test_configuration_precedence_and_literal_dotenv(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = config_dir / '.env'
    dotenv.write_text(
        'APP_ENV=production\nAPP_NAME=FromFile\n'
        'POSTGRES_DB=from_file\nPOSTGRES_USER=litewallet_api\n'
        "POSTGRES_PASSWORD='  Fake${APP_NAME}$tail  '\n",
        encoding='utf-8',
    )
    monkeypatch.setenv('APP_ENV', 'development')
    monkeypatch.setenv('APP_NAME', 'FromProcess')
    monkeypatch.setenv('POSTGRES_DB', 'from_process')

    settings = Settings(
        APP_ENV='development', APP_NAME='Explicit', _env_file=dotenv
    )
    assert settings.app_name == 'Explicit'
    assert settings.postgres_db == 'from_process'
    assert settings.postgres_user == 'litewallet_api'
    assert (
        settings.postgres_password.get_secret_value()
        == '  Fake${APP_NAME}$tail  '
    )
    assert settings.postgres_host == 'localhost'
    assert get_settings().app_name == 'FromProcess'

    monkeypatch.setenv('POSTGRES_DB', '')
    with pytest.raises(ValidationError, match='POSTGRES_DB'):
        Settings(APP_ENV='development', _env_file=dotenv)


@pytest.mark.parametrize(
    ('key', 'value'),
    [
        ('POSTGRES_HOST', 'localhost:5432'),
        ('POSTGRES_PORT', '65536'),
        ('POSTGRES_PORT', '1.2'),
        ('POSTGRES_DB', ''),
        ('POSTGRES_USER', ' leading_space'),
        ('POSTGRES_PASSWORD', 'your_password_here'),
        ('POSTGRES_PASSWORD', PRIVATE_MARKER + '\n'),
        ('DATABASE_SSLMODE', 'prefer'),
        ('LOG_LEVEL', 'TRACE'),
    ],
    ids=[
        'host-with-port',
        'port-range',
        'fractional-port',
        'empty-db',
        'invalid-user',
        'example-password',
        'multiline-password',
        'tls-fallback',
        'invalid-log-level',
    ],
)
def test_invalid_values_are_reported_without_input(
    api_values: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
) -> None:
    set_environment(monkeypatch, api_values | {key: value})
    with pytest.raises(ConfigurationError, match=key) as error:
        get_settings()
    assert PRIVATE_MARKER not in str(error.value)
    assert error.value.__context__ is None


@pytest.mark.parametrize(
    'override',
    [
        {'DATABASE_SSLMODE': 'disable'},
        {'DATABASE_SSLROOTCERT': 'relative-ca.pem'},
        {'DEBUG': 'true'},
        {'LOG_LEVEL': 'DEBUG'},
        {'DATABASE_ECHO': 'true'},
        {'POSTGRES_USER': 'litewallet_bootstrap'},
    ],
    ids=[
        'no-tls',
        'relative-ca',
        'debug',
        'debug-log',
        'sql-echo',
        'bootstrap',
    ],
)
def test_production_rejects_unsafe_options(
    api_values: dict[str, str], tmp_path: Path, override: dict[str, str]
) -> None:
    ca = tmp_path / 'ca.pem'
    ca.touch()
    values = api_values | {
        'APP_ENV': 'production',
        'DATABASE_SSLROOTCERT': str(ca),
    }
    with pytest.raises(ValidationError, match=next(iter(override))) as error:
        Settings(**(values | override))
    assert PRIVATE_MARKER not in str(error.value)


@pytest.mark.parametrize(
    'ca_kind', ['missing', 'directory', 'absolute-unreadable']
)
def test_verify_full_requires_a_readable_file(
    api_values: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ca_kind: str,
) -> None:
    values = api_values | {'DATABASE_SSLMODE': 'verify-full'}
    if ca_kind == 'directory':
        values['DATABASE_SSLROOTCERT'] = str(tmp_path)
    if ca_kind == 'absolute-unreadable':
        ca = tmp_path / 'ca.pem'
        ca.touch()
        values['DATABASE_SSLROOTCERT'] = str(ca)
        original_open = Path.open

        def open_path(path: Path, *args, **kwargs):
            if path == ca:
                raise PermissionError
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', open_path)
    with pytest.raises(ValidationError, match='(?i)database_sslrootcert'):
        Settings(**values)


@pytest.mark.asyncio
async def test_driver_hides_url_and_keeps_reserved_echo_disabled(
    api_values: dict[str, str], tmp_path: Path
) -> None:
    ca = tmp_path / 'ca.pem'
    ca.touch()
    settings = Settings(
        **api_values,
        DATABASE_ECHO=True,
        DATABASE_SSLMODE='verify-full',
        DATABASE_SSLROOTCERT=ca,
    )
    url, options = postgresql_connection_settings(
        settings, application_name='test'
    )
    engine = create_engine(settings)
    try:
        assert url.drivername == 'postgresql+psycopg'
        assert url.username == 'litewallet_api'
        assert PRIVATE_MARKER not in str(url)
        assert PRIVATE_MARKER not in repr(settings)
        assert PRIVATE_MARKER not in settings.model_dump_json()
        assert options == {
            'application_name': 'test',
            'connect_timeout': 2,
            'sslmode': 'verify-full',
            'sslrootcert': str(ca),
            'gssencmode': 'disable',
        }
        assert engine.dialect.is_async
        assert not engine.echo
        assert not engine.pool.echo
        assert engine.sync_engine.hide_parameters
    finally:
        await engine.dispose()


def test_migrator_credentials_come_only_from_its_own_process_variables(
    api_values: dict[str, str],
    config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (config_dir / '.env').write_text(
        'POSTGRES_MIGRATOR_USER=litewallet_migrator\n'
        f'POSTGRES_MIGRATOR_PASSWORD={PRIVATE_MARKER}\n',
        encoding='utf-8',
    )
    set_environment(monkeypatch, api_values | {'APP_ENV': 'development'})
    with pytest.raises(ConfigurationError, match='POSTGRES_MIGRATOR_PASSWORD'):
        get_migration_settings()

    monkeypatch.setenv('POSTGRES_MIGRATOR_USER', 'litewallet_api')
    monkeypatch.setenv('POSTGRES_MIGRATOR_PASSWORD', 'FakeMigratorPassword')
    with pytest.raises(
        ConfigurationError, match='must be litewallet_migrator'
    ):
        get_migration_settings()

    monkeypatch.setenv('POSTGRES_MIGRATOR_USER', 'litewallet_migrator')
    migrator = get_migration_settings()
    api = get_settings()
    assert isinstance(migrator, MigrationSettings)
    assert migrator.postgres_user == 'litewallet_migrator'
    assert api.postgres_user == 'litewallet_api'
    assert migrator.postgres_db == api.postgres_db
    assert migrator.postgres_password != api.postgres_password
    assert 'FakeMigratorPassword' not in repr(migrator)


def test_api_settings_cache_does_not_cache_migrator(
    api_values: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    set_environment(
        monkeypatch,
        api_values
        | {
            'POSTGRES_MIGRATOR_USER': 'litewallet_migrator',
            'POSTGRES_MIGRATOR_PASSWORD': 'FakeMigratorPassword',
        },
    )
    api = get_settings()
    assert get_migration_settings().app_name == 'LiteWallet'
    monkeypatch.setenv('APP_NAME', 'SecondName')
    assert get_settings() is api
    assert get_migration_settings().app_name == 'SecondName'
