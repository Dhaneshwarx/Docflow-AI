import json
from pathlib import Path

from scripts.clean_n8n_export import clean

ROOT = Path(__file__).resolve().parent.parent


def test_personal_data_is_removed():
    export = [{"name": "Flow", "nodes": [], "connections": {}, "createdAt": "2026-12-08",
               "shared": [{"project": {"name": "Someone <someone@example.com>"}}]}]
    cleaned, removed = clean(export)
    assert "shared" not in cleaned[0] and "createdAt" not in cleaned[0]
    assert cleaned[0]["nodes"] == [] and cleaned[0]["name"] == "Flow"
    assert removed == ["createdAt", "shared"]


def test_committed_workflows_contain_no_email_addresses():
    for path in (ROOT / "n8n").glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "@gmail" not in text and "@gamil" not in text and '"shared"' not in text, path.name
        json.loads(text)  # and it is still valid JSON
