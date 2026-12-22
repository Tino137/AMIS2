from __future__ import annotations

import json

from amis.data_audit import audit_market_data
from amis.db import SessionLocal


def main() -> None:
    with SessionLocal() as session:
        report = audit_market_data(session)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
