import os


class Config:
    """Default configuration, read from environment variables.

    Values can be overridden per app instance by passing a mapping to
    `create_app()` (useful in tests).
    """

    MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
    MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "year2_greenhouse_db")
    MONGO_SERVER_SELECTION_TIMEOUT_MS = int(
        os.environ.get("MONGO_SERVER_SELECTION_TIMEOUT_MS", "5000")
    )
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
    GATEWAY_API_TOKEN = os.environ.get("GATEWAY_API_TOKEN")

    # Public URL of the frontend, used to build links back into the app
    # (e.g. from notification emails). Not set in deployments without one.
    SITE_URL = os.environ.get("SITE_URL")

    # Sensor health: a sensor is stale when its last reading is older than
    # STALE_FACTOR * its expected reporting interval.
    SENSOR_REPORT_INTERVAL_MINUTES = int(os.environ.get("SENSOR_REPORT_INTERVAL_MINUTES", "120"))
    SENSOR_STALE_FACTOR = float(os.environ.get("SENSOR_STALE_FACTOR", "2"))
    LOW_BATTERY_PERCENT = int(os.environ.get("LOW_BATTERY_PERCENT", "20"))

    # Email (SMTP)
    SMTP_HOST = os.environ.get("SMTP_HOST")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USER = os.environ.get("SMTP_USER")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")

        # AI/LangChain configuration
    AI_BASE_URL = os.environ.get("AI_BASE_URL")
    AI_API_KEY = os.environ.get("AI_API_KEY")
    AI_MODEL = os.environ.get("AI_MODEL")
    AI_TEMPERATURE = float(
        os.environ.get("AI_TEMPERATURE", "0.7")
    )
    AI_MAX_TOKENS = int(
        os.environ.get("AI_MAX_TOKENS", "2048")
    )
    AI_TIMEOUT = int(
        os.environ.get("AI_TIMEOUT", "30")
    )
    REPORT_SUMMARY_DEADLINE_SECONDS = float(
        os.environ.get("REPORT_SUMMARY_DEADLINE_SECONDS", "8")
    )

    # Alert explanations: repeated alerts for the same sensor/measurement
    # within this many minutes of the last explanation reuse it instead of
    # generating a near-identical one.
    ALERT_EXPLANATION_COOLDOWN_MINUTES = int(
        os.environ.get("ALERT_EXPLANATION_COOLDOWN_MINUTES", "60")
    )
