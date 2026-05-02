from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    environment: str = "development"
    log_level: str = "info"
    jwt_secret: str
    
    database_url: str
    redis_url: str
    kafka_bootstrap_servers: str
    
    neo4j_uri: str
    neo4j_user: str = "neo4j"
    neo4j_password: str
    
    mapbox_token: str = ""
    openweather_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file=".env", 
        env_file_encoding="utf-8", 
        extra="ignore"
    )

settings = Settings()
