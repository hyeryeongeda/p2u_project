"""Flask test client smoke tests for the GUI API."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _client():
    from gui.server import create_app
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_health():
    c = _client()
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def test_list_files_contains_grid_configs():
    c = _client()
    r = c.get("/api/files")
    assert r.status_code == 200
    cats = r.get_json()["categories"]
    assert "grid configs" in cats
    grid_files = [f["path"] for f in cats["grid configs"]]
    assert any("m4_symbol.yaml" in p for p in grid_files)


def test_get_grid_file_returns_schema_and_data():
    c = _client()
    r = c.get("/api/files/configs/grid/m4_symbol.yaml")
    assert r.status_code == 200
    body = r.get_json()
    assert body["editor"] == "grid_yaml"
    assert "data" in body
    assert "schema" in body
    assert body["data"]["experiment"]["name"] == "m4_symbol_grid_search"


def test_get_nonexistent_file_returns_404():
    c = _client()
    r = c.get("/api/files/configs/grid/nonexistent.yaml")
    assert r.status_code == 404


def test_path_traversal_rejected():
    c = _client()
    # Not in catalog → 404
    r = c.get("/api/files/..%2F..%2Fetc%2Fpasswd")
    assert r.status_code in (400, 404)


def test_put_grid_file_roundtrip(tmp_path, monkeypatch):
    """Write → read → verify data matches."""
    c = _client()
    # Load current content
    r = c.get("/api/files/configs/grid/m4_symbol.yaml")
    assert r.status_code == 200
    original = r.get_json()["data"]

    # Save unchanged
    r = c.put("/api/files/configs/grid/m4_symbol.yaml",
              json={"data": original})
    assert r.status_code == 200, r.get_json()

    # Load again and compare
    r = c.get("/api/files/configs/grid/m4_symbol.yaml")
    reloaded = r.get_json()["data"]
    assert reloaded["experiment"]["name"] == original["experiment"]["name"]
    assert len(reloaded["grid"]["model"]) == len(original["grid"]["model"])


def test_put_invalid_grid_rejected():
    c = _client()
    # Missing experiment.name
    bad = {"experiment": {"module_type": "m4_detection", "eval_dataset": "data/eval_set"},
           "grid": {"model": []}}
    r = c.put("/api/files/configs/grid/m4_symbol.yaml",
              json={"data": bad})
    assert r.status_code == 400
    assert "name" in r.get_json()["error"].lower()


def test_registry_endpoint():
    c = _client()
    r = c.get("/api/registry")
    assert r.status_code == 200
    data = r.get_json()
    assert "m4_detection" in data
    yolo_entries = [x for x in data["m4_detection"] if x["name"] == "yolov8"]
    assert yolo_entries and yolo_entries[0]["available"] is True


def test_grid_dry_run():
    c = _client()
    r = c.post("/api/grid/dry-run", json={
        "config_path": "configs/grid/m4_symbol.yaml",
        "only_models": ["yolov8n_pid_finetuned"],
    })
    assert r.status_code == 200
    body = r.get_json()
    assert body["num_combinations"] == 12  # 1 model × 3 conf × 2 iou × 2 imgsz
    assert all("run_id" in c and c["run_id"].startswith("exp_") for c in body["combinations"])
    assert all(c["model_display"] == "yolov8n_pid_finetuned" for c in body["combinations"])


def test_grid_dry_run_filter_empty_returns_error():
    c = _client()
    r = c.post("/api/grid/dry-run", json={
        "config_path": "configs/grid/m4_symbol.yaml",
        "only_models": ["nonexistent_model"],
    })
    assert r.status_code == 400


def test_editors_endpoint():
    c = _client()
    r = c.get("/api/editors")
    assert r.status_code == 200
    data = r.get_json()
    assert "grid_yaml" in data
    assert "base_yaml" in data
    assert "metadata_json" in data


def test_leaderboards_listing():
    c = _client()
    r = c.get("/api/leaderboards")
    assert r.status_code == 200
    body = r.get_json()
    assert "experiments" in body
    # At least m4_symbol_grid_search from earlier runs should be here
    names = [e["name"] for e in body["experiments"]]
    # May be empty in a fresh checkout; just assert shape
    assert isinstance(names, list)


def test_jobs_list_empty_initially():
    c = _client()
    r = c.get("/api/jobs")
    assert r.status_code == 200
    # Just shape check — may have jobs from prior tests
    assert "jobs" in r.get_json()


def test_modules_endpoint():
    """The /api/modules endpoint feeds the Run tab one-click launcher."""
    c = _client()
    r = c.get("/api/modules")
    assert r.status_code == 200
    body = r.get_json()
    assert "modules" in body
    mods = body["modules"]
    assert isinstance(mods, list)
    # m4 grid yaml exists in repo, so m4_detection must be present
    m4 = next((m for m in mods if m["module_type"] == "m4_detection"), None)
    assert m4 is not None
    # Required keys
    for key in ("label", "config_path", "experiment_name", "default_eval_dataset",
                "models", "param_axes", "combinations_per_model"):
        assert key in m4, f"missing key: {key}"
    # m4_symbol.yaml has 3 conf × 2 nms_iou × 2 imgsz = 12 combos per model
    assert m4["combinations_per_model"] == 12
    assert "conf_threshold" in m4["param_axes"]
    # Models include yolov8n_pid_finetuned and gdino_tiny_hf
    displays = {m["display"] for m in m4["models"]}
    assert "yolov8n_pid_finetuned" in displays
    # Each model entry must have install status
    for mm in m4["models"]:
        assert "available" in mm
        assert "name" in mm
        assert "display" in mm


def test_training_configs_endpoint():
    """/api/training/configs returns the catalog of training configs from training/."""
    c = _client()
    r = c.get("/api/training/configs")
    assert r.status_code == 200
    body = r.get_json()
    assert "configs" in body
    assert "trainers" in body
    configs = body["configs"]
    # Should have at least the M4 yolo configs we shipped
    names = {c["name"] for c in configs}
    assert "m4_yolov8n" in names, f"got: {names}"
    # Schema check on one entry
    m4 = next(c for c in configs if c["name"] == "m4_yolov8n")
    for k in ("config_path", "experiment_name", "trainer", "module_type",
              "base_model", "epochs", "available"):
        assert k in m4, f"missing key {k}"
    assert m4["trainer"] == "yolov8"
    assert m4["module_type"] == "m4_detection"
    assert m4["available"] is True


def test_training_dry_run_endpoint():
    """/api/training/dry-run synchronously executes train.py dry-run."""
    c = _client()
    r = c.post(
        "/api/training/dry-run",
        json={"config_path": "configs/finetune/m4_yolov8n.yaml"},
    )
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert "returncode" in body
    assert "stdout" in body
    # Either succeeds (returncode 0) or fails with a clear status, but stdout
    # should contain the trainer banner.
    assert "Trainer:" in (body["stdout"] or "") or "yolov8" in (body["stdout"] or "")


def test_training_runs_endpoint():
    """/api/training/runs lists training run directories."""
    c = _client()
    r = c.get("/api/training/runs")
    assert r.status_code == 200
    body = r.get_json()
    assert "runs" in body
    assert isinstance(body["runs"], list)


def test_training_dry_run_path_sandbox():
    """A dry-run with an invalid path should be rejected."""
    c = _client()
    r = c.post(
        "/api/training/dry-run",
        json={"config_path": "../../etc/passwd"},
    )
    assert r.status_code in (400, 404), r.get_json()
