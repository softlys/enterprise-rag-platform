"""Resolve volume credentials at runtime, then replace this process with the service."""

import json
import os
import sys
import time
from pathlib import Path

password = Path("/run/db/password").read_text().strip()
os.environ["DATABASE_URL"] = f"postgresql+psycopg://evidence:{password}@db/evidence"
identity = json.loads(Path("/run/s3/identity.json").read_text())["identities"][0]
os.environ["S3_SECRET_KEY"] = identity["credentials"][0]["secretKey"]

if sys.argv[1] != "alembic":
    # The object server may be accepting TCP before its S3 service is ready.
    sys.path.insert(0, os.getcwd())
    from app.storage import storage

    for attempt in range(30):
        try:
            storage()
            break
        except Exception:
            if attempt == 29:
                raise
            time.sleep(2)
os.execvp(sys.argv[1], sys.argv[1:])
