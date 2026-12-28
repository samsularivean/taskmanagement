from pydantic_settings import BaseSettings
from pydantic import ConfigDict

class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+psycopg2://postgres:Legian.2013@localhost:5432/TASK"
    SECRET_KEY: str = "dev-secret-change-me"
    SESSION_COOKIE_NAME: str = "session"
    model_config = ConfigDict(env_file=".env", extra="ignore")

settings = Settings()
