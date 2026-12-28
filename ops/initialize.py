"""Generate per-installation credentials inside dedicated, read-only consumer volumes."""

import json
import secrets
from pathlib import Path


def provision(path: str, content: str) -> None:
    target = Path(path)
    if not target.exists():
        temporary = target.with_suffix(".tmp")
        temporary.write_text(content)
        # Each volume is mounted only by services that need this credential.
        temporary.chmod(0o444)
        temporary.replace(target)


for directory in ("db", "dash", "root"):
    provision(f"/run/{directory}/password", secrets.token_hex(32))

identity = {
    "name": "ingestion",
    "credentials": [{"accessKey": "documents", "secretKey": secrets.token_hex(24)}],
    "actions": ["Admin", "Read", "Write", "List", "Tagging"],
}
provision("/run/s3/identity.json", json.dumps({"identities": [identity]}))
