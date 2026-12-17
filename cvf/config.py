"""Settings. Everything can be changed with environment variables (see .env.example)."""
import os
from dataclasses import dataclass


def _bool(name, default):
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    mongo_uri: str = "mongodb://localhost:27017,localhost:27018,localhost:27019/?replicaSet=rs0"
    delayed_uri: str = "mongodb://localhost:27020/?directConnection=true"
    db_name: str = "chainvault_finops"
    use_majority: bool = True            # write concern "majority" (needs a replica set)
    witness_url: str = "http://127.0.0.1:9100"
    witness_write_token: str = "sealer-token-change-me"
    witness_read_token: str = "reader-token-change-me"
    seal_grace_seconds: int = 5          # wait this long after a minute ends before sealing it
    backup_dir: str = "backups"
    project: str = "demo-co"
    secret_key: str = "dev-only-change-me"

    @staticmethod
    def from_env():
        d = Settings()
        g = os.environ.get
        return Settings(
            mongo_uri=g("CV_MONGO_URI", d.mongo_uri), delayed_uri=g("CV_DELAYED_URI", d.delayed_uri),
            db_name=g("CV_DB_NAME", d.db_name), use_majority=_bool("CV_USE_MAJORITY", d.use_majority),
            witness_url=g("CV_WITNESS_URL", d.witness_url),
            witness_write_token=g("CV_WITNESS_WRITE_TOKEN", d.witness_write_token),
            witness_read_token=g("CV_WITNESS_READ_TOKEN", d.witness_read_token),
            seal_grace_seconds=int(g("CV_SEAL_GRACE", d.seal_grace_seconds)),
            backup_dir=g("CV_BACKUP_DIR", d.backup_dir), project=g("CV_PROJECT", d.project),
            secret_key=g("CV_SECRET_KEY", d.secret_key))


def get_settings() -> Settings:
    return Settings.from_env()
