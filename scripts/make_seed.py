"""Writes data/seed.json: applications a new workspace opens with, so the first screen has a history. They are real runs of
the test vendors through the real checks. Run it again after changing a rule."""
import json, os, sys, tempfile, time
from pathlib import Path
os.environ |= {"COUNTERSIGN_VAR": tempfile.mkdtemp(), "SEED": "off", "STAGE_PAUSE_MS": "0"}; os.environ.pop("DATABASE_URL", None)
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from app import api, pipeline, store
HOURS = [("a_real_layout", 98), ("03_owner_named_account", 95), ("04_linked_to_blocked", 74), ("a_reseller", 71), ("08_stolen_identity", 49), ("d_north_south", 46), ("v_cancelled_register", 27), ("05_wrong_document", 25), ("a_other_bank", 22), ("10_expired_licence", 5), ("v_foreign", 3)]  # oldest first
pipeline.submit = pipeline.process; ws, runs, vendors = "5" * 32, [], []


def build():
    for key, hours in HOURS:
        r = store.get_run(ws, api.handle(ws, "POST", "tests/" + key, {"fast": True})["id"]); assert api.result(api.CASES[key], r["first"]), key
        for k in ("ws", "token"): r.pop(k)
        runs.append(r | {"ago": hours * 3600})
    ids = {r["id"] for r in runs}
    return {"runs": runs, "vendors": [v for v in store.vendors(ws) if v.get("run_id") in ids]}


if __name__ == "__main__":
    (ROOT / "data" / "seed.json").write_text(json.dumps(build(), separators=(",", ":"))); print(len(runs), "applications,", len(json.loads((ROOT / "data" / "seed.json").read_text())["vendors"]), "vendors")
