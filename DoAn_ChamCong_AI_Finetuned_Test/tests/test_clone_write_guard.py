from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_operational_writes_are_durable_and_kiosk_uses_server_validated_sessions():
    env = (ROOT / ".env.example").read_text(encoding="utf-8-sig")
    values = {line.partition("=")[0]: line.partition("=")[2] for line in env.splitlines() if "=" in line}
    assert values.get("APP_DB_WRITES_ENABLED") == "1"
    assert values.get("KIOSK_AUTO_PILOT_ENABLED") == "0"
    assert "CLONE_TEST_DB_WRITES_ENABLED" not in values
    assert "KIOSK_ATTENDANCE_WRITES_ENABLED" not in values
    router = (ROOT / "index.php").read_text(encoding="utf-8")
    assert "RECOGNITION_SESSION_REQUIRED" in router


def test_clone_pdo_allowlist_targets_only_xampp_clone():
    source = (ROOT / "Model" / "Database" / "Database.php").read_text(encoding="utf-8")
    assert "doan_chamcong_ai_finetuned_test" in source
    assert "127.0.0.1" in source
    assert "3306" in source
    assert "Refusing database settings outside the XAMPP clone allowlist" in source


def test_kiosk_requires_explicit_auto_pilot_and_clone_database_guard():
    source = (ROOT / "Controller" / "KioskController.php").read_text(encoding="utf-8")
    database = (ROOT / "Model" / "Database" / "Database.php").read_text(encoding="utf-8")
    assert "KIOSK_AUTO_PILOT_ENABLED" in source
    assert "if (!$this->autoPilotEnabled())" in source
    assert "Database::assertFineTunedCloneConnection();" in source
    assert "assertFineTunedCloneConnection" in database
def test_legacy_flask_sqlserver_connector_fails_closed():
    source = (ROOT / "database.py").read_text(encoding="utf-8")
    seed = (ROOT / "tools" / "seed_accounts.py").read_text(encoding="utf-8")
    assert "pyodbc" not in source.lower()
    assert "SQL Server access is disabled" in source
    assert "pyodbc" not in seed.lower()
    assert "this tool must never write to a database" in seed
