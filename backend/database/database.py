
import sqlite3
from pathlib import Path

# ==========================================
# DATABASE CONFIGURATION
# ==========================================

# Locate the main project directory
BASE_DIR = Path(__file__).resolve().parents[2]

# Database file location
DATABASE_PATH = BASE_DIR / "data" / "phalombe_flood_system.db"

# SQL schema location
SCHEMA_PATH = BASE_DIR / "backend" / "database" / "schema.sql"


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():
    """Create and return a database connection."""

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    # Enable foreign-key enforcement
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


# ==========================================
# DATABASE INITIALISATION
# ==========================================

def initialise_database():
    """Create the database and its tables."""

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(
            f"Database schema not found: {SCHEMA_PATH}"
        )

    connection = get_connection()

    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as schema_file:
            schema = schema_file.read()

        connection.executescript(schema)
        connection.commit()

        print("Database initialised successfully!")
        print(f"Database location: {DATABASE_PATH}")

    except Exception as error:
        print(f"Database initialisation failed: {error}")
        raise

    finally:
        connection.close()


# ==========================================
# DATABASE INSPECTION
# ==========================================

def inspect_database():
    """Display all database tables, columns and record counts."""

    connection = get_connection()

    try:
        print("\n===================================")
        print("       DATABASE INSPECTION")
        print("===================================")

        tables = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()

        if not tables:
            print("No database tables found.")
            return

        for table in tables:

            table_name = table["name"]

            print(f"\nTABLE: {table_name}")
            print("-----------------------------------")

            columns = connection.execute(
                f"PRAGMA table_info({table_name})"
            ).fetchall()

            print("COLUMNS:")

            for column in columns:
                print(
                    f"  - {column['name']} "
                    f"({column['type']})"
                )

            count = connection.execute(
                f"SELECT COUNT(*) FROM {table_name}"
            ).fetchone()[0]

            print(f"\nCURRENT ROWS: {count}")

        print("\n===================================")
        print("       INSPECTION COMPLETED")
        print("===================================")

    except Exception as error:
        print(f"Database inspection failed: {error}")
        raise

    finally:
        connection.close()


# ==========================================
# MAIN EXECUTION
# ==========================================

if __name__ == "__main__":

    initialise_database()

    inspect_database()
