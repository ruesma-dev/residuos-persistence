# config/settings.py
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from pydantic import Field
from pydantic_settings import BaseSettings

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    pg_host: str = Field("localhost", alias="PG_HOST")
    pg_port: int = Field(5432, alias="PG_PORT")
    pg_db: str = Field(..., alias="PG_DB")
    pg_user: str = Field(..., alias="PG_USER")
    pg_password: str = Field("", alias="PG_PASSWORD")

    # Para crear la BBDD si no existe (por defecto usamos el mismo user/pass)
    pg_admin_db: str = Field("postgres", alias="PG_ADMIN_DB")
    pg_admin_user: str = Field("", alias="PG_ADMIN_USER")
    pg_admin_password: str = Field("", alias="PG_ADMIN_PASSWORD")

    log_level: str = Field("INFO", alias="LOG_LEVEL")
    log_dir: str = Field("logs", alias="LOG_DIR")

    def admin_connect_kwargs(self) -> Dict[str, Any]:
        user = self.pg_admin_user or self.pg_user
        pwd = self.pg_admin_password if self.pg_admin_user else self.pg_password
        return {
            "host": self.pg_host,
            "port": self.pg_port,
            "dbname": self.pg_admin_db,
            "user": user,
            "password": pwd,
        }

    def target_connect_kwargs(self) -> Dict[str, Any]:
        return {
            "host": self.pg_host,
            "port": self.pg_port,
            "dbname": self.pg_db,
            "user": self.pg_user,
            "password": self.pg_password,
        }

    class Config:
        env_file = str(PROJECT_ROOT / ".env")
        extra = "ignore"
