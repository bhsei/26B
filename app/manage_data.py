"""Preview history retention: python -m app.manage_data prune [--apply]."""

import argparse
import json
from dataclasses import asdict

from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import make_database
from app.errors import AppError
from app.services.history import prune_history


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prune"])
    parser.add_argument("--apply", action="store_true", help="Actually erase eligible history.")
    args = parser.parse_args(argv)
    settings = Settings()
    if settings.data_retention_days <= 0:
        parser.exit(2, "Retention is disabled. Agree a policy and set DATA_RETENTION_DAYS first.\n")
    engine, sessions = make_database(settings.database_url)
    try:
        counts = prune_history(sessions, days=settings.data_retention_days, apply=args.apply)
        print(
            json.dumps(
                {
                    "mode": "applied" if args.apply else "preview",
                    "retention_days": settings.data_retention_days,
                    "counts": asdict(counts),
                },
                sort_keys=True,
            )
        )
    except AppError:
        parser.exit(1, "History is referenced by retained rows. No changes were committed.\n")
    except SQLAlchemyError:
        parser.exit(1, "Database operation failed. No changes were committed. Check migrations.\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
