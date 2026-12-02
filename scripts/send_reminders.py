"""Send today's deadline reminders (run every morning by .github/workflows/reminders.yml).

Reads the same settings as the app from .streamlit/secrets.toml ([kpi_db], [email], [kpi_app]).
    python scripts/send_reminders.py            # send
    python scripts/send_reminders.py --dry-run  # only list what would be sent
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kpi_tracker import db, reminders  # noqa: E402


def main() -> int:
    dry = "--dry-run" in sys.argv
    try:
        r = reminders.run(dry_run=dry)
    except db.KpiError as e:
        print(f"KPI database: {e}")
        return 1
    if r.get("error"):
        print(r["error"])
        return 1
    print(f"Due today: {r['due']}")
    for x in r.get("planned", []):
        print("  would send:", x)
    for x in r["sent"]:
        print("  sent:", x)
    for x in r["failed"]:
        print("  FAILED:", x)
    return 1 if r["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
