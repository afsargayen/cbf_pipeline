from pathlib import Path
from typing import Annotated, Any, Literal, ClassVar
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # AWS
    S3_BUCKET_NAME: str
    AWS_ACCESS_KEY_ID: str
    AWS_SECRET_ACCESS_KEY: str
    AWS_DEFAULT_REGION: str = "ap-south-1"

    # Mongo / DocumentDB
    mongodb_uri: str = "None"
    mongodb_database: str = "None"

    # Airflow
    airflow_admin_username: str
    airflow_admin_password: str

    # Alert
    alert_email: str
    
    IS_REPORT_SCRAPPED_FROM_JSON_FILE: bool
    BASE_DIR: ClassVar[Path] = Path(__file__).resolve().parent.parent

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore"
    )


settings = Settings()