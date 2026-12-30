"""Run once after setting GEMINI_API_KEY (or ANTHROPIC_API_KEY). Sends every test case through the real AI reader and
checks that each one still gives the expected result."""
import os, sys, tempfile
from pathlib import Path
os.environ["COUNTERSIGN_VAR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import api, pipeline, store
from app.extract import provider
from app.testpacks import CASES, result
if not provider(): sys.exit("No API key found. Set GEMINI_API_KEY first.")
pipeline.submit = pipeline.process; ws, bad, used = "c" * 32, 0, set()
for key, c in CASES.items():
    r = store.get_run(ws, api.handle(ws, "POST", "tests/" + key, {"fast": True})["id"]); readers = {d["reader"] for d in r["documents"].values() if d.get("reader")}
    used |= readers; ok = bool(result(c, r["first"])); bad += not ok
    print("OK  " if ok else "LOOK", c["id"], c["title"], "|", ", ".join(readers), "|", r["status"], "|", (r["decision"] or {}).get("headline") or r["error"])
if used == {"Built-in reader"}: sys.exit("The AI reader never answered. Check the key and the model name.")
print(len(CASES) - bad, "of", len(CASES), "as expected"); sys.exit(bool(bad))
