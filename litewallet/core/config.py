"""Configuration sources and validation for LiteWallet processes."""

import re
from contextvars import ContextVar
from enum import StrEnum
from functools import cache
from ipaddress import ip_address
from os import environ
from pathlib import Path
from typing import Any, ClassVar, Literal
from unicodedata import category

from dotenv import dotenv_values
from pydantic import (
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from pydantic_settings import (
    BaseSettings,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
)


class AppEnvironment(StrEnum):
    DEVELOPMENT = 'development'
    TEST = 'test'
    PRODUCTION = 'production'


type LogLevel = Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']

_dotenv_path: ContextVar[Path | None] = ContextVar(
    '_dotenv_path', default=None
)
_HOST_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?')
_SERVICE_NAME = re.compile(r'[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?')
_MAX_HOST_LENGTH = 253
_PORT_NUMBER = re.compile(r'[+-]?[0-9]+')
_DEVELOPMENT_EXAMPLES = {
    'postgres_db': {'database_name', 'litewallet_dev'},
    'postgres_user': {'database_user', 'litewallet_bootstrap'},
}
_FIELD_REASONS = {
    'missing': 'is required',
    'string_type': 'must be text',
    'string_too_short': 'must not be empty',
    'string_too_long': 'must have at most 64 characters',
    'bool_parsing': 'must be a boolean',
    'bool_type': 'must be a boolean',
    'literal_error': 'must be DEBUG, INFO, WARNING, ERROR, or CRITICAL',
    'int_type': 'must be an integer',
    'int_parsing': 'must be an integer',
    'int_from_float': 'must be an integer',
    'greater_than_equal': 'must be between 1 and 65535',
    'less_than_equal': 'must be between 1 and 65535',
    'invalid_text': 'must contain visible text without control characters',
    'invalid_host': 'must be a hostname, service name, or IP without a port',
    'invalid_identifier': 'must be nonempty without edge spaces or controls',
    'invalid_migrator_role': 'must be litewallet_migrator',
    'blank_password': 'must not be blank',
    'invalid_password': 'must not contain NUL or line breaks',
    'example_password': 'must not use the example password',
    'development_example': 'must not use a development example in production',
    'production_option': 'is not allowed in production',
    'production_sslmode': 'must be verify-full in production',
    'sslrootcert_required': 'is required with verify-full',
    'invalid_sslrootcert': 'must be an absolute path to a readable CA file',
}


class ConfigurationError(RuntimeError):
    """Configuration could not be loaded safely."""


def _invalid(code: str) -> PydanticCustomError:
    return PydanticCustomError(code, _FIELD_REASONS[code])


def _has_controls(value: str) -> bool:
    return any(
        category(char) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for char in value
    )


def _is_hostname(value: str) -> bool:
    name = value.removesuffix('.')
    if _SERVICE_NAME.fullmatch(name):
        return True
    labels = name.split('.')
    return (
        len(name) <= _MAX_HOST_LENGTH
        and all(_HOST_LABEL.fullmatch(label) for label in labels)
        and not all(label.isdecimal() for label in labels)
    )


class _LiteralDotenvSource(InitSettingsSource):
    """Read dotenv values as an alias-aware mapping without interpolation."""

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        path: Path,
        excluded: frozenset[str],
    ) -> None:
        values = dotenv_values(
            Path(path).expanduser(),
            encoding=settings_cls.model_config.get('env_file_encoding'),
            interpolate=False,
        )
        super().__init__(
            settings_cls,
            init_kwargs={
                key: value
                for key, value in values.items()
                if value is not None and key not in excluded
            },
        )


class Settings(BaseSettings):
    """Immutable settings with uppercase aliases and opt-in local dotenv."""

    _dotenv_excluded: ClassVar[frozenset[str]] = frozenset()

    model_config = SettingsConfigDict(
        case_sensitive=True,
        extra='ignore',
        env_ignore_empty=False,
        env_file=None,
        env_file_encoding='utf-8',
        hide_input_in_errors=True,
        frozen=True,
    )

    app_env: AppEnvironment = Field(validation_alias='APP_ENV')
    app_name: str = Field(
        default='LiteWallet',
        validation_alias='APP_NAME',
        min_length=1,
        max_length=64,
    )
    debug: bool = Field(default=False, validation_alias='DEBUG')
    log_level: LogLevel = Field(default='INFO', validation_alias='LOG_LEVEL')
    postgres_host: str = Field(validation_alias='POSTGRES_HOST')
    postgres_port: int = Field(
        validation_alias='POSTGRES_PORT', ge=1, le=65535
    )
    postgres_db: str = Field(validation_alias='POSTGRES_DB')
    postgres_user: str = Field(validation_alias='POSTGRES_USER')
    postgres_password: SecretStr = Field(
        validation_alias='POSTGRES_PASSWORD', repr=False
    )
    database_echo: bool = Field(
        default=False, validation_alias='DATABASE_ECHO'
    )
    database_sslmode: Literal['disable', 'verify-full'] = Field(
        default='disable', validation_alias='DATABASE_SSLMODE'
    )
    database_sslrootcert: Path | None = Field(
        default=None, validation_alias='DATABASE_SSLROOTCERT'
    )

    def __init__(
        self, *, _env_file: Path | None = None, **values: Any
    ) -> None:
        process_env = environ.get('APP_ENV')
        if (
            process_env != AppEnvironment.DEVELOPMENT
            or values.get('APP_ENV', process_env) != AppEnvironment.DEVELOPMENT
        ):
            _env_file = None
        # The built-in source reads eagerly, before settings_customise_sources.
        with _dotenv_path.set(_env_file):
            super().__init__(_env_file=None, **values)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        path = _dotenv_path.get()
        if path is None:
            return init_settings, env_settings, file_secret_settings
        return (
            init_settings,
            env_settings,
            _LiteralDotenvSource(settings_cls, path, cls._dotenv_excluded),
            file_secret_settings,
        )

    @classmethod
    def _settings_log_debug(cls, states: dict[str, dict[str, Any]]) -> None:
        """Suppress Pydantic Settings' opt-in dump of raw source values."""

    @model_validator(mode='before')
    @classmethod
    def _environment_defaults(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        if values.get('APP_ENV') == AppEnvironment.DEVELOPMENT:
            return {
                'POSTGRES_HOST': 'localhost',
                'POSTGRES_PORT': 5432,
                **values,
            }
        if values.get('APP_ENV') == AppEnvironment.PRODUCTION:
            return {'DATABASE_SSLMODE': 'verify-full', **values}
        return values

    @field_validator('app_name')
    @classmethod
    def _validate_app_name(cls, value: str) -> str:
        if not value.strip() or _has_controls(value):
            raise _invalid('invalid_text')
        return value

    @field_validator('debug', 'database_echo', 'log_level')
    @classmethod
    def _validate_production_option(
        cls, value: bool | LogLevel, info: ValidationInfo
    ) -> bool | LogLevel:
        if info.data.get('app_env') == AppEnvironment.PRODUCTION and (
            value is True or value == 'DEBUG'
        ):
            raise _invalid('production_option')
        return value

    @field_validator('postgres_host')
    @classmethod
    def _validate_host(cls, value: str) -> str:
        try:
            ip_address(value)
        except ValueError:
            if _is_hostname(value):
                return value
        else:
            if '%' not in value:
                return value
        raise _invalid('invalid_host')

    @field_validator('postgres_port', mode='before')
    @classmethod
    def _validate_port(cls, value: object) -> object:
        if type(value) is int or (
            isinstance(value, str) and _PORT_NUMBER.fullmatch(value)
        ):
            return value
        raise _invalid('int_parsing')

    @field_validator('postgres_db', 'postgres_user')
    @classmethod
    def _validate_database_identifier(
        cls, value: str, info: ValidationInfo
    ) -> str:
        if not value or value != value.strip() or _has_controls(value):
            raise _invalid('invalid_identifier')
        if (
            info.data.get('app_env') == AppEnvironment.PRODUCTION
            and value in _DEVELOPMENT_EXAMPLES[info.field_name]
        ):
            raise _invalid('development_example')
        return value

    @field_validator('postgres_password')
    @classmethod
    def _validate_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if not password or password.isspace():
            raise _invalid('blank_password')
        if '\0' in password or password.splitlines() != [password]:
            raise _invalid('invalid_password')
        if password == 'your_password_here':
            raise _invalid('example_password')
        return value

    @field_validator('database_sslmode')
    @classmethod
    def _validate_sslmode(
        cls, value: Literal['disable', 'verify-full'], info: ValidationInfo
    ) -> Literal['disable', 'verify-full']:
        if (
            info.data.get('app_env') == AppEnvironment.PRODUCTION
            and value != 'verify-full'
        ):
            raise _invalid('production_sslmode')
        return value

    @field_validator('database_sslrootcert')
    @classmethod
    def _validate_sslrootcert(
        cls, value: Path | None, info: ValidationInfo
    ) -> Path | None:
        if info.data.get('database_sslmode') != 'verify-full':
            return value
        if value is None:
            raise _invalid('sslrootcert_required')
        try:
            if value.is_absolute() and value.is_file():
                with value.open('rb'):
                    return value
        except OSError, ValueError:
            pass
        raise _invalid('invalid_sslrootcert')


class MigrationSettings(Settings):
    """Use the common database settings with an independent process login."""

    _dotenv_excluded: ClassVar[frozenset[str]] = frozenset({
        'POSTGRES_MIGRATOR_USER',
        'POSTGRES_MIGRATOR_PASSWORD',
    })

    postgres_user: str = Field(validation_alias='POSTGRES_MIGRATOR_USER')
    postgres_password: SecretStr = Field(
        validation_alias='POSTGRES_MIGRATOR_PASSWORD', repr=False
    )

    @field_validator('postgres_user')
    @classmethod
    def _validate_migrator_role(cls, value: str) -> str:
        if value != 'litewallet_migrator':
            raise _invalid('invalid_migrator_role')
        return value


def _validation_details(
    error: ValidationError, settings_cls: type[Settings]
) -> str:
    aliases = {
        field.validation_alias for field in settings_cls.model_fields.values()
    }
    details = []
    for issue in error.errors(
        include_input=False, include_context=False, include_url=False
    ):
        field = next(iter(issue['loc']), None)
        name = field if field in aliases else 'settings'
        reason = _FIELD_REASONS.get(issue['type'], 'has an invalid value')
        if name == 'DATABASE_SSLMODE' and issue['type'] == 'literal_error':
            reason = 'must be disable or verify-full'
        details.append(f'{name}: {reason}')
    return '; '.join(details)


def _load_settings[SettingsType: Settings](
    settings_cls: type[SettingsType],
) -> SettingsType:
    environment = environ.get('APP_ENV')
    if environment is None:
        raise ConfigurationError('APP_ENV: is required in the process')
    if environment not in AppEnvironment:
        raise ConfigurationError(
            'APP_ENV: must be development, test, or production'
        )

    try:
        dotenv = (
            Path.cwd() / '.env'
            if environment == AppEnvironment.DEVELOPMENT
            else None
        )
        return settings_cls(
            APP_ENV=AppEnvironment(environment), _env_file=dotenv
        )
    except ValidationError as error:
        message = _validation_details(error, settings_cls)
    except OSError, SettingsError, UnicodeError:
        message = 'Settings sources could not be read'

    raise ConfigurationError(message)


@cache
def get_settings() -> Settings:
    """Load and cache the API settings."""
    return _load_settings(Settings)


def get_migration_settings() -> MigrationSettings:
    """Load the migrator settings when Alembic runs online."""
    return _load_settings(MigrationSettings)
