from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

NonBlank = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1)
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
        hide_input_in_errors=True,
    )

    app_env: Literal['development', 'test', 'production'] = 'development'
    app_name: NonBlank = 'LiteWallet'
    debug: bool = False
    log_level: Literal['CRITICAL', 'ERROR', 'WARNING', 'INFO', 'DEBUG'] = (
        'INFO'
    )
    postgres_host: NonBlank = 'localhost'
    postgres_port: Annotated[int, Field(ge=1, le=65535)] = 5432
    postgres_db: NonBlank
    postgres_user: NonBlank = Field(repr=False)
    postgres_password: Annotated[SecretStr, Field(min_length=1)]
    database_echo: bool = False

    @field_validator('postgres_password')
    @classmethod
    def password_is_not_blank(cls, password: SecretStr) -> SecretStr:
        if not password.get_secret_value().strip():
            raise ValueError('A senha do PostgreSQL não pode estar em branco.')
        return password

    @property
    def database_url(self) -> URL:
        return URL.create(
            'postgresql+psycopg',
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
