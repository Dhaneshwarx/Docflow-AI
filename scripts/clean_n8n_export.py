"""Remove personal and instance-only data from an n8n workflow export before committing it.

n8n's export includes the owner's project (whose name contains their email address),
timestamps and version counters. None of that is needed to import the workflow elsewhere.

Usage (from the project root):
    python scripts/clean_n8n_export.py n8n/docflow_workflows.json
"""
import json
import sys

DROP = {"shared", "createdAt", "updatedAt", "versionId", "activeVersionId", "versionCounter",
        "triggerCount", "versionMetadata", "sourceWorkflowId"}


def clean(data):
    """Return (cleaned data, sorted list of removed keys). Works on one workflow or a list of them."""
    workflows = data if isinstance(data, list) else [data]
    removed = set()
    for wf in workflows:
        for key in DROP & set(wf):
            del wf[key]
            removed.add(key)
    return data, sorted(removed)


def main(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data, removed = clean(data)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"{path}: removed {', '.join(removed) if removed else 'nothing'}")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)
