"""Issue an access token for a user (operator tool).

docker compose exec backend python -m scripts.issue_token alice engineering [--upload] [--hours 12]
"""

import argparse

from app.core.config import DEPARTMENTS
from app.core.security import issue_token


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("user")
    ap.add_argument("department", choices=DEPARTMENTS)
    ap.add_argument("--upload", action="store_true", help="allow uploading documents")
    ap.add_argument("--hours", type=int, default=12)
    a = ap.parse_args()
    print(issue_token(a.user, a.department, a.upload, a.hours))


if __name__ == "__main__":
    main()
