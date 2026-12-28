"""Run once after setting GEMINI_API_KEY (or ANTHROPIC_API_KEY). Sends every test vendor's documents to the
real AI reader and checks that the decisions are the ones we expect."""
import json, os, sys, tempfile, time
from pathlib import Path
os.environ["COUNTERSIGN_VAR"] = tempfile.mkdtemp(); os.environ["STAGE_PAUSE_MS"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import pipeline, store
from app.extract import provider
EXPECT = {"01": None, "02": "identity", "03": None, "04": "blocked", "05": "wrong_document", "06": "holder", "07": "format", "08": "bank_real_name", "09": "outside_down", "10": "expired", "11": "third_party", "12": None, "13": "staff", "14": "sanctions", "15": "bank_country", "16": "format", "17": "no_identity"}
if not provider(): sys.exit("No API key found. Set GEMINI_API_KEY first.")
store.ensure_workspace("check"); bad = 0
for d in sorted(p for p in store.SAMPLES.glob("[0-9]*") if p.is_dir()):
    run = pipeline.new_run("check", json.loads((d / "form.json").read_text()), {p.stem: (p.name, p.read_bytes()) for p in d.glob("*.pdf")})
    while (r := store.get_run("check", run["id"]))["status"] in ("queued", "running"): time.sleep(0.2)
    readers = {x["reader"] for x in r["documents"].values() if x.get("reader")}; lead = (r["decision"] or {"lead": "failed"})["lead"]
    ok = lead == EXPECT[d.name[:2]] and "Pattern reader" not in readers; bad += not ok
    print("OK  " if ok else "LOOK", d.name, "|", ", ".join(map(str, readers)), "|", r["status"], "|", (r["decision"] or {}).get("headline") or r["error"], "" if ok else "| " + "; ".join(l["text"] for l in r["log"]))
os._exit(1 if bad else 0)
