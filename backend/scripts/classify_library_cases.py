from __future__ import annotations

"""
Classify case-library records for the product library (PR: product
experience pass). Classification is EXPLICIT provenance only — this script
never infers from titles, and never deletes data.

Usage (from backend/):
  PYTHONPATH=. python scripts/classify_library_cases.py \
      --set-example <case_uuid> [more uuids...] \
      --set-fixture <case_uuid> [more uuids...]

Everything not explicitly listed stays/becomes "standard" (null in DB).
Documented mapping for this repository's dev database:
  - Cases created by tests/test_*.py E2E runs (e.g. "Issue 6/7 Memory
    Search E2E", "Browser E2E Verification Case") are development fixtures.
  - The self-generated trainer case is the product EXAMPLE dataset
    (provenance recorded in docs/evaluation/ws-f-results.md section 8).
"""

import argparse
import sys
from uuid import UUID

from sqlmodel import Session, select

from app.db import create_db_and_tables, get_engine
from app.models import Case

VALID = ("standard", "example", "development_fixture")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set-example", nargs="*", default=[], help="Case ids to classify as example")
    parser.add_argument("--set-fixture", nargs="*", default=[], help="Case ids to classify as development_fixture")
    parser.add_argument("--set-standard", nargs="*", default=[], help="Case ids to reset to standard")
    args = parser.parse_args()

    mapping: dict[str, list[str]] = {
        "example": args.set_example,
        "development_fixture": args.set_fixture,
        "standard": args.set_standard,
    }
    engine = get_engine()
    create_db_and_tables()
    changed = 0
    with Session(engine) as session:
        for kind, ids in mapping.items():
            for case_id in ids:
                case = session.get(Case, UUID(case_id))
                if case is None:
                    print(f"SKIP (not found): {case_id}")
                    continue
                case.case_class = kind
                session.add(case)
                changed += 1
        session.commit()
    print(f"classified {changed} case(s); everything else reads as standard")
    sys.exit(0)


if __name__ == "__main__":
    main()
