"""Check the n8n workflow files without opening n8n.

A typo in a workflow file (a connection to a node that doesn't exist, or a call to an
API address that doesn't exist) would otherwise only show up when clicking through
the form in the browser.
"""
import json
import re
from pathlib import Path

import pytest

from app.api import app

N8N = Path(__file__).resolve().parent.parent / "n8n"
WORKFLOW_FILES = sorted(N8N.glob("*.json"))
API_PATHS = {route.path for route in app.routes}
TRIGGERS = {"n8n-nodes-base.formTrigger"}


WORKFLOWS = [pytest.param(wf, id=f"{path.name}:{wf['name']}")
             for path in WORKFLOW_FILES for wf in json.loads(path.read_text(encoding="utf-8"))]


def api_paths_called(wf):
    """Literal API paths in the workflow's HTTP Request URLs, e.g. '/invoices/' or '/queue/next'."""
    for node in wf["nodes"]:
        if node["type"] == "n8n-nodes-base.httpRequest":
            for match in re.finditer(r"host\.docker\.internal:8000(/[A-Za-z0-9_/.\-]*)", node["parameters"]["url"]):
                yield node["name"], match.group(1)


def test_workflow_files_exist():
    assert {p.name for p in WORKFLOW_FILES} >= {"docflow_workflows.json", "docflow_v0_5_review.json",
                                                "docflow_review_queue.json"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_connections_point_to_real_nodes(wf):
    names = [n["name"] for n in wf["nodes"]]
    assert len(names) == len(set(names)), "node names must be unique"
    for source, outputs in wf["connections"].items():
        assert source in names, f"connection from unknown node {source!r}"
        for group in outputs["main"]:
            for target in group:
                assert target["node"] in names, f"{source} -> unknown node {target['node']!r}"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_node_can_be_reached_from_the_trigger(wf):
    reached = {n["name"] for n in wf["nodes"] if n["type"] in TRIGGERS}
    assert reached, "workflow needs a trigger"
    changed = True
    while changed:
        changed = False
        for source, outputs in wf["connections"].items():
            if source in reached:
                for group in outputs["main"]:
                    for target in group:
                        if target["node"] not in reached:
                            reached.add(target["node"])
                            changed = True
    assert reached == {n["name"] for n in wf["nodes"]}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_api_addresses_exist_in_the_api(wf):
    for node_name, path in api_paths_called(wf):
        exact = path in API_PATHS
        prefix = path.endswith("/") and any(p.startswith(path) and "{" in p for p in API_PATHS)
        assert exact or prefix, f"{node_name} calls {path}, which the API does not have"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_error_outputs_are_connected(wf):
    for node in wf["nodes"]:
        if node.get("onError") == "continueErrorOutput":
            outputs = wf["connections"][node["name"]]["main"]
            assert len(outputs) == 2 and outputs[1], f"{node['name']} has an error output with nothing attached"


def test_form_webhook_ids_are_unique_across_workflows():
    ids = [n["webhookId"] for path in WORKFLOW_FILES for wf in json.loads(path.read_text(encoding="utf-8"))
           for n in wf["nodes"] if "webhookId" in n]
    assert len(ids) == len(set(ids))


def test_review_pages_send_every_field():
    for name in ("docflow_v0_5_review.json", "docflow_review_queue.json"):
        wf = json.loads((N8N / name).read_text(encoding="utf-8"))[0]
        body = next(n for n in wf["nodes"] if n["name"] == "Send decision")["parameters"]["jsonBody"]
        for field in ("invoice_no", "date", "total", "supplier", "tax", "decision", "note"):
            assert field + ":" in body, f"{name} does not send {field}"
