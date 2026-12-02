"""Legacy SQL Server account seeding is intentionally disabled in the XAMPP clone."""

if __name__ == "__main__":
    raise SystemExit(
        "Account seeding is disabled. Use the clone's PHP administration flow; "
        "this tool must never write to a database."
    )