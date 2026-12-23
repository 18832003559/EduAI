"""Initial schema. Run once per independent database before starting the app."""

from services.api.db import meta, engine


def upgrade():
    meta.create_all(engine)


if __name__ == "__main__":
    upgrade()
