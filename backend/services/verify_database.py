
import sqlite3
from pathlib import Path

# Locate project directory
BASE_DIR = Path(__file__).resolve().parents[2]

# Database location
DATABASE_PATH = BASE_DIR / "data" / "phalombe_flood_system.db"


def verify_database():

    connection = sqlite3.connect(DATABASE_PATH)

    try:
        # Enable foreign key checking
        connection.execute("PRAGMA foreign_keys = ON")

        print("\n===================================")
        print("DATABASE VERIFICATION")
        print("===================================")

        tables = [
            "settlements",
            "flood_zones",
            "evacuation_centres",
            "centre_assessments",
            "nearest_centre_results",
            "accessibility_results"
        ]

        total_records = 0

        # Check records in each table
        for table in tables:

            result = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()

            count = result[0]
            total_records += count

            print(f"{table}: {count} records")

        print("-----------------------------------")
        print(f"TOTAL RECORDS: {total_records}")

        # Check foreign key relationships
        violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("\nFOREIGN KEY VERIFICATION")
        print("-----------------------------------")

        if violations:
            print("Foreign key violations detected!")

            for violation in violations:
                print(violation)

        else:
            print("No foreign key violations found.")

        print("\n===================================")
        print("VERIFICATION COMPLETED")
        print("===================================")

    finally:
        connection.close()


if __name__ == "__main__":
    verify_database()
