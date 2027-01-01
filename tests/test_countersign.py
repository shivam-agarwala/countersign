import threading
import io, json, os, sys, tempfile
from datetime import date
from pathlib import Path
os.environ.update(COUNTERSIGN_VAR=tempfile.mkdtemp(), STAGE_PAUSE_MS="0", WATCHLIST="off", SEED="off")
for k in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "CASHFREE_CLIENT_ID", "CASHFREE_CLIENT_SECRET", "CASHFREE_PUBLIC_KEY", "CASHFREE_ENV", "TEAM_PASSWORD", "RENDER", "DATABASE_URL"): os.environ.pop(k, None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx, pytest
from fastapi.testclient import TestClient
from app import access, analytics, api, banks, external, extract, handbook, identity as I, mail, names, pipeline, questions as Q, rules, store, watchlist
from app.main import app
from app.testpacks import CASES

pipeline.submit = lambda r: pipeline.process(r)  # run at once, no queue
P = store.POLICY


@pytest.fixture
def c(): return TestClient(app)


def get(c, id): return c.get(f"/api/team/submissions/{id}").json()
def go(c, key): return get(c, c.post(f"/api/team/tests/{key}").json()["id"])
def resend(c, key): return send(c, *api.pack(key))  # the same papers again, as a new application
def upload(files): return {k: (n, b, "application/pdf") for k, (n, b) in files.items()}
def send(c, form, files): return get(c, c.post("/api/portal/submissions", data={"body": json.dumps({"form": form})}, files=upload(files) or {"none": ("x", b"")}).json()["id"])
def problems(r): return {k["id"] for s in r["stages"] for k in s["checks"] if k["status"] in ("vendor", "person", "reject")}
def ids(r): return {k["id"]: k for s in r["stages"] for k in s["checks"]}
def form(**k): return pipeline.clean_form(api.pack("01_clean")[0]) | k
def status(checks, id): return next((x["status"] for x in checks if x["id"] == id), None)
def around(c, form, files):
    """An application that did not come through the form, to see that our own checks do not depend on it."""
    c.get("/api/portal/home"); return get(c, api.start(c.cookies["ws"], form, {k: (n, b) for k, (n, b) in files.items()})["id"])
def change_url(c, id): return "/api/portal/change/" + c.get(f"/api/team/vendors/{id}/link").json()["token"]
def token(c, r): return store.get_run(c.cookies["ws"], r["id"])["token"]


@pytest.mark.parametrize("key", CASES)
def test_every_case(c, key): r = go(c, key); assert r["case"]["ok"], (r["first"], r["decision"]["reason"])


@pytest.mark.parametrize("key,end", [(k, {"07_wrong_country_format": "signoff", "c_iban": "signoff", "c_treaty": "signoff", "d_letter": "third_party", "d_north_south": "near_name"}.get(k)) for k in CASES if (store.SAMPLES / k / "fix").exists()])
def test_prepared_replies(c, key, end):
    r = go(c, key); assert r["has_reply"] and c.post(f"/api/team/submissions/{r['id']}/reply").status_code == 200
    r = get(c, r["id"]); assert r["decision"]["lead"] == end and r["round"] == 2


def test_suite_can_be_run_again(c):
    for _ in range(2):
        for k in ("01_clean", "v_returning", "b_change"): assert go(c, k)["case"]["ok"]
    x = {t["key"]: t for t in c.get("/api/team/tests").json()["cases"]}; assert x["01_clean"]["last"]["ok"] and x["a_llp"]["last"] is None and len(c.get("/api/team/vendors").json()["vendors"]) == 4
def test_every_outcome_has_a_case():
    """If a new reason for stopping an application is added, this fails until the suite covers it. Three need an unreadable value, which only the AI reader produces."""
    assert set(rules.WORRIES) - {x["lead"] for x in CASES.values()} <= {"traceable", "bank_holder", "entity_unknown", "renamed", "explained", "twin", "outside_down"}
def test_stages_that_did_not_run_are_not_shown_as_passed(c): s = {x["id"]: x["status"] for x in go(c, "05_wrong_document")["stages"]}; assert s["outside"] == s["bank"] == "skipped" and s["identity"] == "pass"
def test_policy_lists_every_document(c): p = c.get("/api/portal/policy").json(); assert len(p["documents"]) == len(Q.DOCS) - 2 and set(Q.WHO) | {"extra", "quality"} == set(Q.DOCS)
def test_every_question_has_a_section(): assert set(Q.SECTION) == set(Q.FIELDS)


def test_documents_are_recognised_when_attached(c):
    say = lambda key, slot: c.post("/api/portal/identify", files={"extra": ("x.pdf", (store.SAMPLES / key / f"{slot}.pdf").read_bytes(), "application/pdf")}).json()
    assert say("01_clean", "pan")["slot"] == "pan" and "expired on 31 March 2026" in say("10_expired_licence", "licence")["problem"] and say("c_locked", "pan")["slot"] is None and say("c_locked", "pan")["problem"]


# ---- the owner's rules: papers decide, not people
def test_declared_family_is_approved_with_a_condition(c): r = go(c, "12_declared_family"); assert r["status"] == "approved" and "Neha Kulkarni" in r["decision"]["conditions"][0]
def test_the_same_family_undeclared_is_held(c):
    f, d = api.pack("13_hidden_family"); r = send(c, f | {"staff_link": "yes", "staff_name": "Farhan Mistry", "staff_relation": "Brother"}, d); assert r["status"] == "approved"
    assert go(TestClient(app), "13_hidden_family")["decision"]["lead"] == "staff"
def test_gstin_wrong_pan_right_asks_again(c): r = go(c, "16_gstin_typo"); assert r["decision"]["waiting_on"] == "vendor" and r["decision"]["asks"][0]["fields"] == ["tax_id"]
def test_no_valid_identity_is_rejected_but_may_apply_again(c):
    r = go(c, "17_no_identity"); t = c.get("/api/portal/track/" + token(c, r)).json(); assert t["state"] == "again" and "apply again" in " ".join(t["message"])
    assert "retry" not in problems(resend(c, "17_no_identity"))  # an honest second try is not held against them
def test_typed_numbers_wrong_but_paper_right_is_not_a_rejection(c): f, d = api.pack("01_clean"); r = send(c, f | {"tax_id": "XX", "pan": "YY"}, d); assert r["status"] == "pending" and r["decision"]["waiting_on"] == "vendor"
def test_no_gstin_needs_a_declaration_and_a_pan_record(c, monkeypatch):
    f, d = api.pack("01_clean"); r = around(c, f | {"no_tax_id": "yes"}, {k: d[k] for k in ("pan", "bank")}); assert problems(r) == {"missing_document"}  # asked for the declaration first
    r = go(c, "v_no_gst"); assert r["status"] == "approved" and "GST" in r["decision"]["conditions"][0] and "PAN record" in r["decision"]["reason"]
    pan = r["form"]["pan"]; real = external.DEMO[pan]
    for rec, lead in (({"state": "found", "legal_name": "Someone Else"}, "register_name"), (None, "register_missing")):
        monkeypatch.setitem(external.DEMO, pan, {k: v for k, v in real.items() if k != "pan"} | ({"pan": rec} if rec else {})); d = go(TestClient(app), "v_no_gst")["decision"]; assert (d["lead"], d["waiting_on"]) == (lead, "us")


# ---- what the vendor may see and change
def test_link_changes_only_what_was_asked(c):
    r = go(c, "05_wrong_document"); u = f"/api/portal/track/{token(c, r)}"
    assert c.post(u, json={"form": {"account_number": "999", "legal_name": "Evil"}}).status_code == 422
    _, files = api.pack("05_wrong_document", "fix"); c.post(u, data={"body": json.dumps({"form": {"account_number": "999"}})}, files=upload(files)); r = get(c, r["id"])
    assert r["form"]["account_number"] == "4312007799" and r["status"] == "approved" and c.post(u, json={"form": {}}).status_code == 409


@pytest.mark.parametrize("key,secret", [("08_stolen_identity", "TRADING"), ("13_hidden_family", "Farhan"), ("14_sanctioned_owner", "sanction"), ("04_linked_to_blocked", "Eastmoor")])
def test_vendor_is_never_told_about_suspicion(c, key, secret):
    r = go(c, key); t = c.get("/api/portal/track/" + token(c, r)).json(); assert t["state"] in ("review", "declined") and not t["asks"] and secret.lower() not in json.dumps(t).lower()
    n = r["decision"]["vendor_note"]; assert secret.lower() not in json.dumps(n).lower() and "(internal)" in r["decision"]["message"]["to"]


def test_person_can_ask_the_vendor(c):
    r = go(c, "08_stolen_identity"); u, t = f"/api/team/submissions/{r['id']}/review", token(c, r); _, d = api.pack("08_stolen_identity")
    assert c.post(u, json={"action": "ask", "reason": "Send the company account"}).status_code == 422  # nothing they could answer with
    assert c.post(u, json={"action": "ask", "reason": "Send the company account", "document": True}).status_code == 200
    q = c.get("/api/portal/track/" + t).json(); assert q["state"] == "asked" and [x["slot"] for x in q["documents"]] == ["extra"]
    c.post("/api/portal/track/" + t, data={"body": "{}"}, files={"extra": ("x.pdf", d["bank"][1], "application/pdf")}); r = get(c, r["id"]); assert r["round"] == 2 and r["decision"]["lead"] == "bank_real_name" and r["asked"] is None


def test_asked_for_the_right_account_it_can_still_be_approved(c, tmp_path):
    r = go(c, "06_company_personal_account"); t = token(c, r); f, d = api.pack("06_company_personal_account"); assert r["decision"]["waiting_on"] == "vendor"
    assert c.get("/api/portal/track/" + t).json()["documents"][0]["slot"] == "bank"
    from scripts.make_samples import cheque
    new = f | {"account_holder": f["legal_name"], "account_number": "000401559900"}; cheque(tmp_path / "b.pdf", new)
    c.post("/api/portal/track/" + t, data={"body": json.dumps({"form": {k: new[k] for k in ("account_holder", "account_number")}})}, files={"bank": ("b.pdf", (tmp_path / "b.pdf").read_bytes(), "application/pdf")})
    r = get(c, r["id"]); assert r["status"] == "approved" and r["form"]["payee"] == "", r["decision"]


def test_invitation_lands_in_the_right_inbox(c):
    t = c.get("/api/team/invite").json()["token"]; other = TestClient(app); f, d = api.pack("01_clean")
    x = other.post("/api/portal/submissions", data={"body": json.dumps({"form": f, "invite": t})}, files=upload(d)).json(); assert get(c, x["id"])["status"] == "approved" and not other.get("/api/team/submissions").json()["runs"]
    assert other.get("/api/portal/track/" + x["token"]).json()["state"] == "approved" and other.get("/api/portal/track/" + x["token"]).json()["apply"] == t
    c.post("/api/team/reset"); assert c.get("/api/team/invite").json()["token"] == t and other.post("/api/portal/submissions", json={"form": f, "invite": "nope"}).status_code == 404


# ---- changing a bank account
def test_bank_change_always_needs_a_call(c):
    form, files = api.pack("b_change"); r = get(c, c.post(change_url(c, "V-102"), data={"body": json.dumps({"form": form | {"phone": "+91 999", "legal_name": "Evil"}})}, files=upload(files)).json()["id"])
    assert problems(r) == {"bank_change"} and "5550 0113" in r["decision"]["action"] and r["form"]["legal_name"] == "Ombrel Freight Lines LLP"
    u = f"/api/team/submissions/{r['id']}/review"; assert c.post(u, json={"action": "approve", "reason": "looks fine"}).status_code == 422 and c.get("/api/team/vendors/V-102").json()["account_number"].endswith("2093")
    assert c.post(u, json={"action": "approve", "reason": "they confirmed", "confirmed": True}).status_code == 200
    v = c.get("/api/team/vendors/V-102").json(); assert v["account_number"].endswith("0471") and v["history"][0]["account_number"].endswith("2093")
    assert c.get("/api/team/vendors/V-103/link").status_code == 409  # blocked vendors cannot


# ---- robustness
def test_second_submission_is_not_a_second_vendor(c): go(c, "01_clean"); r = resend(c, "01_clean"); assert r["decision"]["lead"] == "existing" and c.post(f"/api/team/submissions/{r['id']}/review", json={"action": "approve", "reason": "do it anyway", "confirmed": True}).status_code == 422
def test_rejected_vendor_returning_with_a_new_account(c): go(c, "04_linked_to_blocked"); f, d = api.pack("04_linked_to_blocked"); assert "retry" in problems(send(c, f | {"account_number": "111122223333"}, d))
def test_swapped_files_are_sorted_out(c): f, d = api.pack("01_clean"); r = send(c, f, {"tax": d["pan"], "pan": d["tax"], "bank": d["bank"]}); assert r["status"] == "approved" and "refiled" in ids(r)
def test_empty_form(c): r = around(c, {}, {}); assert r["status"] == "rejected" and r["decision"]["lead"] == "no_identity"
def test_broken_pdf(c): f, d = api.pack("01_clean"); assert problems(send(c, f, d | {"pan": ("p.pdf", b"%PDF-1.4 broken")})) == {"unreadable"}
def test_not_a_document(c): assert c.post("/api/portal/submissions", data={"body": "{}"}, files={"tax": ("a.pdf", b"hi")}).status_code == 415
def test_bad_json(c): assert c.post("/api/portal/submissions", content=b"{oops").status_code == 422
def test_short_outage_settles_itself(c): r = go(c, "09_register_down"); assert r["status"] == "approved" and "attempt 2" in json.dumps(r["stages"])
def test_recheck_after_an_outage(c, monkeypatch): t = api.pack("09_register_down")[0]["tax_id"]; monkeypatch.setitem(external.DEMO, t, external.DEMO[t] | {"down": 3}); r = go(c, "09_register_down"); assert r["can_recheck"] and r["decision"]["lead"] == "outside_down"; c.post(f"/api/team/submissions/{r['id']}/recheck"); assert get(c, r["id"])["status"] == "approved"
def test_isolation(c): r = go(c, "01_clean"); assert TestClient(app).get(f"/api/team/submissions/{r['id']}").status_code == 404
def test_csv_cannot_run_formulas(c): around(c, {"legal_name": "=HYPERLINK(1)"}, {}); assert "'=HYPERLINK" in c.get("/api/team/export.csv").text


def test_a_phone_photo_works(c):
    import pypdfium2
    f, d = api.pack("01_clean"); im = pypdfium2.PdfDocument(d["bank"][1])[0].render(scale=2.5).to_pil().convert("RGB"); b = io.BytesIO(); im.save(b, "JPEG", quality=85)
    r = send(c, f, d | {"bank": ("cheque.jpg", b.getvalue())}); assert r["status"] == "approved" and r["documents"]["bank"]["method"] == "ocr"


def test_three_strikes_goes_to_a_person():
    bad = lambda: [rules.check("format", "x", "vendor", "d", "a")]
    assert rules.decide(form(), bad(), 1, P)["waiting_on"] == "vendor" and rules.decide(form(), bad(), 3, P)["waiting_on"] == "us" and rules.decide(form(), bad(), 3, P, allowance=1)["waiting_on"] == "vendor"


# ---- the form asks only what applies
def test_questions_follow_the_vendor():
    f = form(); assert set(Q.documents(f)) == {"tax", "pan", "bank", "support"} and "owners" in Q.fields(f) and "owners" not in Q.fields(f | {"entity_type": "proprietor"})
    assert "licence" in Q.documents(form(supply="food")) and {"labour", "insurance"} <= set(Q.documents(form(supply="labour")))
    g = pipeline.clean_form({"country": "DE", "entity_type": "company", "treaty": "yes"}); assert {"incorporation", "trc", "form41", "nope"} <= set(Q.documents(g)) and "pan" not in Q.fields(g) and Q.fields(g)["owners"] == "must"
def test_every_question_has_a_format_or_a_reader(): assert all(v[0] in Q.STEPS for v in Q.FIELDS.values()) and all(len(v) == 4 for v in Q.FIELDS.values())
def test_plan_stops_bad_formats_and_only_warns_on_conflicts(c):
    p = {x["key"]: x for x in c.post("/api/portal/plan", json={"form": form(tax_id="27ZZZCB4101K1Z8")}).json()["fields"]}; assert p["tax_id"]["problem"]
    p = {x["key"]: x for x in c.post("/api/portal/plan", json={"form": form(pan="ZZZCB4101L")}).json()["fields"]}; assert p["pan"]["warning"] and not p["pan"]["problem"]


# ---- single rules
def test_gstin():
    assert I.valid_tax_id("IN", "29AAZCS9478E1Z7") is None and "mistyped" in I.valid_tax_id("IN", "29AAZCS9478E1Z8") and "state code" in I.valid_tax_id("IN", "99AAZCS9478E1Z7")
    assert all(I.valid_tax_id("IN", v["tax_id"]) is None and I.pan_in(v["tax_id"]) == v["pan"] for v in store._csv("vendors.csv"))
def test_iban(): assert I.valid_iban("GB82 WEST 1234 5698 7654 32") and not I.valid_iban("GB82 WEST 1234 5698 7654 33")
def test_names():
    n = names.same_name; assert n("Brindle Packaging Pvt. Ltd.", "BRINDLE PACKAGING PRIVATE LIMITED") == "exact" and n("Verdane Textiles Pvt Ltd", "Verdane Textiles") == "kind" and n("Halden Office Supplies Pvt Ltd", "Halden Ofice Supplies Pvt Ltd") == "near" and n("Corvant Media Pvt Ltd", "Arjun Mehra") == "no"
def test_pin_in_another_state(): assert status(rules.check_identity(form(postcode="560025"), {}), "state") == "vendor"
def test_wrong_entity(): assert status(rules.check_identity(form(entity_type="proprietor"), {}), "entity") == "vendor"
def test_cancelled_registration(): assert status(rules.compare(form(), {"tax": dict(extract.EMPTY if hasattr(extract, "EMPTY") else {k: None for k in extract.FIELDS}, tax_id=form()["tax_id"], legal_name=form()["legal_name"], status="Cancelled suo moto")}), "tax_status") == "reject"
def test_expiry(): v = {"valid_until": "1 March 2026"}; assert status(rules.check_dates({"licence": v}, date(2026, 3, 2)), "expired") == "vendor" and status(rules.check_dates({"licence": v}, date(2026, 2, 20)), "expiring") == "info" and status(rules.check_dates({"licence": v}, date(2026, 1, 1)), "in_date") == "pass"
def test_swift_from_the_wrong_country(): assert "Singapore" in rules.format_problems(form(bank_country="DE", bank_code="DBSSSGSG", account_number="DE89370400440532013000"))["bank_code"]
def test_shared_account():
    v = [dict(vendor_id="V-9", legal_name="Other Ltd", status="approved", tax_id="x", pan="y", account_number=form()["account_number"], bank_code=form()["bank_code"], phone="1", note="")]
    assert status(rules.check_known(form(), v, [], []), "shared_account") == "person" and status(rules.check_known(form(), [v[0] | {"account_number": "1", "status": "blocked", "phone": form()["phone"]}], [], []), "blocked_phone") == "person"
def test_letter_naming_another_company():
    f, d = api.pack("11_finance_company"); f = pipeline.clean_form(f); none = {k: None for k in extract.FIELDS}
    ev = {"bank": none | dict(account_holder=f["account_holder"], account_number=f["account_number"], bank_code=f["bank_code"]), "payee_letter": none | dict(legal_name=f["legal_name"], payee="Someone Else Ltd")}; assert status(rules.check_bank(f, ev), "payee_letter") == "vendor"


# ---- outside sources, with the network replaced
def reply(monkeypatch, fn): monkeypatch.setattr(external.httpx, "get", lambda url, **k: httpx.Response(200, json=fn(url), request=httpx.Request("GET", url)))
def test_vies(monkeypatch):
    reply(monkeypatch, lambda u: {"isValid": True, "userError": "VALID", "name": "ACME GMBH", "address": "---"}); x = external.lookup_vies("DE123456789"); assert x["state"] == "found" and x["legal_name"] == "ACME GMBH" and x["address"] is None
    reply(monkeypatch, lambda u: {"isValid": False, "userError": "INVALID"}); assert external.lookup_vies("DE1")["state"] == "missing"
    reply(monkeypatch, lambda u: {"isValid": False, "userError": "MS_UNAVAILABLE"}); assert external.lookup_vies("DE1")["state"] == "down"
def test_real_vendor_without_a_provider_is_never_approved():
    x = external.look_up(form(tax_id="29AAZCS9478E1Z7", pan="AAZCS9478E"), 0); assert x["tax"]["state"] == "off" and x["watch"]["state"] == "down" and status(rules.check_outside(form(), x), "outside_down") == "person"
def cash(monkeypatch, body, code=200):
    monkeypatch.setenv("CASHFREE_CLIENT_ID", "x"); monkeypatch.setenv("CASHFREE_CLIENT_SECRET", "y"); monkeypatch.setattr(external.time, "sleep", lambda s: None)
    monkeypatch.setattr(external.httpx, "post", lambda url, **k: httpx.Response(code, json=body, request=httpx.Request("POST", url)))
@pytest.mark.parametrize("body,code,state", [({"account_status": "VALID", "name_at_bank": "A LTD"}, 200, "valid"), ({"account_status": "INVALID", "account_status_code": "INVALID_ACCOUNT_FAIL"}, 200, "invalid"), ({"account_status": "INVALID", "account_status_code": "FRAUD_ACCOUNT"}, 200, "blocked"), ({"code": "authentication_failed"}, 401, "down"), ({}, 503, "down")])
def test_cashfree_bank(monkeypatch, body, code, state): cash(monkeypatch, body, code); assert external.lookup_bank("1", "HDFC0001102")["state"] == state
def test_cashfree_gst(monkeypatch): cash(monkeypatch, {"valid": True, "legal_name_of_business": "A LTD", "gst_in_status": "Cancelled"}); x = external.lookup_gst("x"); assert status(rules.check_outside(form(), {"tax": x, "bank": external.NA, "watch": external.NA}), "register_status") == "reject"
def test_live_lookups_are_off_in_production(c, monkeypatch): cash(monkeypatch, {}); monkeypatch.setenv("CASHFREE_ENV", "production"); assert c.post("/api/team/try/bank", json={"a": "1", "b": "2"}).status_code == 403


def test_screening(monkeypatch):
    csv_text = "source,type,name,addresses,alt_names,dates_of_birth,nationalities\nSDN - X,Individual,\"DOE, Jonathan Q\",,\"SMYTHE, Alan\",1970-01-01,XX\nSDN - X,Entity,Blackfen Shipping LLC,,,,\nSDN - X,Vessel,Brindle Packaging,,,,\n"
    n, i = watchlist._index(watchlist._rows(io.StringIO(csv_text))); monkeypatch.setitem(watchlist._state, "names", n); monkeypatch.setitem(watchlist._state, "index", i); monkeypatch.setitem(watchlist._state, "count", len(n))
    s = lambda *a: watchlist.screen(list(a), False)["state"]; assert s("Alan Smythe") == "hit" and s("Blackfen Shiping Ltd") == "hit" and s("Brindle Packaging Pvt Ltd", "Alan Jones") == "clear"
    assert "another name for DOE, Jonathan Q, born 1970-01-01" in watchlist.screen(["Alan Smythe"], False)["hits"][0]["about"]


# ---- the AI reader, with the network replaced
def forget(): extract._seen.clear(); store.db.e.run("delete from records where kind=?", ("reading",))
def fake(monkeypatch, body, code=200, always=True):
    forget(); monkeypatch.setattr(extract.time, "sleep", lambda s: None)
    if always: monkeypatch.setattr(extract, "_sure", lambda v, doc, form=None: False)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(extract.httpx, "post", lambda url, **k: httpx.Response(code, request=httpx.Request("POST", url), json={"candidates": [{"content": {"parts": [{"text": json.dumps(body(k["json"]["contents"][0]["parts"][0]["text"]) if body else None)}]}}]}))
def ai(text):
    f = form()
    if "Cancelled cheque" in text: return dict(doc_type="bank", account_holder="BRINDLE PACKAGING PVT LTD", account_number=f["account_number"], bank_code=f["bank_code"])
    if "Permanent Account Number details" in text: return dict(doc_type="pan", pan=f["pan"], legal_name=f["legal_name"])
    return dict(doc_type="tax", tax_id=f["tax_id"], legal_name=f["legal_name"], status="Active")
def test_ai_only_reads_what_is_unclear(c, monkeypatch): fake(monkeypatch, ai, always=False); assert go(c, "01_clean")["reader"] == "Built-in reader" and go(c, "a_angle")["reader"] == "Built-in reader"
def test_ai_happy(c, monkeypatch): fake(monkeypatch, ai); r = go(c, "01_clean"); assert r["status"] == "approved" and r["reader"].startswith("gemini")
def test_ai_invented_value(c, monkeypatch): fake(monkeypatch, lambda t: ai(t) | ({"account_holder": "Someone Else Ltd"} if "cheque" in t else {})); assert "traceable" in problems(go(c, "01_clean"))
@pytest.mark.parametrize("body,code", [(None, 429), (lambda t: "text", 200)])
def test_ai_failure_falls_back(c, monkeypatch, body, code): fake(monkeypatch, body, code); r = go(c, "01_clean"); assert r["status"] == "approved" and r["reader"] == "Built-in reader"


# ---- what a sceptical evaluator would try
NORTH = "Petworth Logistics North Pvt Ltd"
@pytest.mark.parametrize("a,b,how", [("Reva Steels", "Rewa Steels", "near"), (NORTH, NORTH.replace("North", "South"), "near"), ("Kumar Works 1 Pvt Ltd", "Kumar Works 2 Pvt Ltd", "near"), ("Rohan K Mehta", "Rohan Kumar Mehta", "near"), ("Brindle Packaging Pvt Ltd", "M/S. BRINDLE PACKAGING PRIVATE LIMITED", "exact"),
                                     ("Ashwell LLP", "Ashwell Pvt Ltd", "kind"), ("\u0930\u093e\u092e \u0938\u094d\u091f\u0940\u0932", "\u0936\u094d\u0930\u0940 \u0917\u0923\u0947\u0936", "no"), ("Mr. Rohan Kulkarni", "Rohan Kulkarni", "exact")])
def test_only_exact_names_pass(a, b, how): assert names.same_name(a, b) == how and names.matches(a, b) == (how == "exact")
@pytest.mark.parametrize("cut,ok", [("FENNIMORE OFFICE FURNITURE PRIVATE L", True), ("FENNIMORE OFFICE FURNITURE", True), ("FENNIMORE OFFICE FURNIT", False), ("FENNIMORE OFFICE", False)])
def test_shortened_bank_names(cut, ok): assert names.matches(cut, "Fennimore Office Furniture Pvt Ltd") == ok
@pytest.mark.parametrize("k,v", [("phone", "00000000"), ("phone", "+91 12345"), ("city", "1"), ("contact_name", "1"), ("sign_role", "."), ("account_number", "00000000"), ("legal_name", "\u0930\u093e\u092e \u0938\u094d\u091f\u0940\u0932")])
def test_implausible_answers(k, v): assert k in rules.format_problems(form(**{k: v}))
def test_real_answers_are_not_refused(): assert not rules.format_problems(form(phone="079-26401234", reg_number="U21000MH2015PTC123456")) and not rules.format_problems(form(phone="98200 12345"))
def test_leading_zeros_do_not_hide_a_blocked_account(): f = form(account_number="0007012339911", bank_code="YESB0000991"); assert status(rules.check_known(f, store._csv("vendors.csv"), [], []), "blocked") == "reject"


@pytest.mark.parametrize("bank,ifsc,word", [("HDFC", "ICIC0000004", "belongs to ICICI Bank"), ("UBIN", "ANDB0000363", "now part of Union Bank of India")])
def test_bank_and_ifsc_must_agree(bank, ifsc, word): assert word in rules.format_problems(form(bank_name=bank, bank_code=ifsc))["bank_code"]
def test_every_listed_bank_has_branches(): assert all(banks._BRANCHES.get(k) for k in banks.LISTED) and banks.exists("HDFC0001102") and not banks.exists("ICIC0ZZZ999")
def test_unlisted_bank_needs_name_and_branch(): x = Q.fields(form(bank_name="other")); assert x["bank_other"] == x["bank_branch"] == "must" and "bank_branch" not in Q.fields(form())
def test_branch_lookup_survives_an_outage(monkeypatch): banks._cache.clear(); monkeypatch.setattr(banks.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down"))); assert banks.describe(banks.branch("HDFC0001102")) == "HDFC Bank (branch code 001102)"


def act(c, r, what, **b): return c.post(f"/api/team/submissions/{r['id']}/{what}", json=b)
def odd_pan(): return api.pack("05_wrong_document")[1]["tax"]
def test_reviewer_can_read_a_document_by_hand(c):
    f, d = api.pack("a_real_layout"); real = extract._built_in
    try:
        extract._seen.clear(); extract._built_in = lambda doc: real(doc) | ({"doc_type": "other"} if "INCOME TAX" in doc.text and "Goods and" not in doc.text else {})  # a layout the reader does not know
        r = send(c, f, d); assert problems(r) == {"wrong_document"} and [x["slot"] for x in r["readable"]] == ["pan"]
        assert act(c, r, "read", slot="pan", values={"pan": f["pan"]}, reason="clearly legible").status_code == 422 and act(c, r, "read", slot="tax", values={}, reason="clearly legible").status_code == 422
        assert act(c, r, "read", slot="pan", values={"pan": f["pan"], "legal_name": f["legal_name"]}, reason="clearly legible").status_code == 200
        r = get(c, r["id"]); assert r["status"] == "approved" and r["documents"]["pan"]["reader"] == "Reviewer" and "by hand" in str(r["log"])
        r = send(c, f | {"tax_id": f["tax_id"]}, d); act(c, r, "read", slot="pan", values={"pan": "ZZZCA6419D", "legal_name": f["legal_name"]}, reason="mistyped on purpose"); assert "traceable" in problems(get(c, r["id"]))
    finally: extract._built_in = real; extract._seen.clear()
def test_reviewer_can_accept_a_difference_but_not_a_wrong_number(c):
    r = go(c, "d_entity"); a = r["acceptable"][0]; assert act(c, r, "accept", check=a["check"], detail=a["detail"], reason="converted last month").status_code == 200 and get(c, r["id"])["status"] == "approved"
    r = go(c, "d_pan"); assert not r["acceptable"] and act(c, r, "accept", check="pan_number", detail="x", reason="looks fine").status_code == 422
def test_acceptance_ends_when_the_evidence_changes(c):
    r = go(c, "d_licence"); a = r["acceptable"][0]; x = store.get_run(c.cookies["ws"], r["id"]); x["accepted"] = [{"id": a["check"], "detail": "It is for Another Firm, not this one.", "reason": "seen"}]; store.save_run(x); pipeline.again(x, "again"); assert "paper_name" in problems(get(c, r["id"]))


def test_interrupted_checks_start_again(c):
    r = go(c, "01_clean"); x = store.get_run(c.cookies["ws"], r["id"]); x["status"] = "running"; store.save_run(x); pipeline.recover(); assert get(c, r["id"])["status"] == "approved" and len(c.get("/api/team/vendors").json()["vendors"]) == 4
    x = store.get_run(c.cookies["ws"], r["id"]); x |= {"status": "running", "restarts": 2}; store.save_run(x); pipeline.recover(); r = get(c, r["id"]); assert r["status"] == "failed" and r["can_recheck"] and act(c, r, "recheck").status_code == 200 and get(c, r["id"])["status"] == "approved"
def test_opening_history_is_up_to_date(c, monkeypatch):
    monkeypatch.setenv("SEED", "on"); runs = c.get("/api/team/submissions").json()["runs"]; seed = json.loads(store.SEED.read_text())["runs"]; assert len(runs) == len(seed) and runs[0]["created"] > runs[-1]["created"]
    for r in seed: now = go(c, r["sample"]); assert (now["decision"]["headline"], now["decision"]["reason"], now["case"]["ok"]) == (r["decision"]["headline"], r["decision"]["reason"], True), "run scripts/make_seed.py"
def test_one_file_with_everything(c): r = go(c, "a_one_file"); assert r["documents"]["pan"]["inside"] == "tax" and c.get(f"/api/team/submissions/{r['id']}/page/bank/2").status_code == 200 and c.get(f"/api/team/submissions/{r['id']}/page/bank/0").status_code == 404
def test_near_names_go_back_once_then_to_a_person(c):
    r = go(c, "d_north_south"); assert r["decision"]["waiting_on"] == "vendor" and "SOUTH" not in str(c.get(f"/api/portal/track/{token(c, r)}").json()).upper()  # the vendor is not told what the bank has
    c.post(f"/api/team/submissions/{r['id']}/reply"); r = get(c, r["id"]); assert r["decision"]["waiting_on"] == "us" and "difference remains" in r["decision"]["reason"] and act(c, r, "review", action="approve", reason="looks the same").status_code == 422
def test_ai_settles_a_scan_that_disagrees_with_the_form(c, monkeypatch):
    fake(monkeypatch, lambda t: dict(doc_type="bank", account_holder="DUNMERE FASTENERS PVT LTD", account_number="6402005514874", bank_code="KKBK0008034"), always=False); f, d = api.pack("a_angle"); r = send(c, f | {"account_number": "6402005514875"}, d); assert "gemini" in r["reader"] and "bank_account_number" in problems(r)
def test_ai_setting_refused_by_the_model(monkeypatch):
    calls = []; monkeypatch.setenv("GEMINI_API_KEY", "x"); monkeypatch.setattr(extract, "_b64", lambda d: [])
    def post(url, json, **k): calls.append("thinkingConfig" in json["generationConfig"]); return httpx.Response(400 if calls[-1] else 200, request=httpx.Request("POST", url), json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    monkeypatch.setattr(extract.httpx, "post", post); assert extract._call_gemini(type("D", (), {"text": ""})())[0] == "gemini-3.5-flash-lite" and calls == [True, False]
def test_ai_reads_an_unfamiliar_layout(c, monkeypatch):
    assert go(c, "a_unfamiliar")["decision"]["lead"] == "wrong_document"; f = api.pack("a_unfamiliar")[0]
    fake(monkeypatch, lambda t: dict(doc_type="bank", account_holder=f["legal_name"], account_number=f["account_number"], bank_code=f["bank_code"]), always=False); r = go(c, "a_unfamiliar"); assert r["status"] == "approved" and r["case"]["ok"] and "gemini" in r["documents"]["bank"]["reader"] and r["documents"]["tax"]["reader"] == "Built-in reader"
def test_stronger_model_gives_a_second_opinion(c, monkeypatch):
    f = api.pack("a_unfamiliar")[0]; forget(); monkeypatch.setenv("GEMINI_API_KEY", "x")
    def post(url, json, **k):
        body = dict(doc_type="bank", account_holder=f["contact_name"] if extract.FAST in url else f["legal_name"], account_number=f["account_number"], bank_code=f["bank_code"]); return httpx.Response(200, request=httpx.Request("POST", url), json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(body)}]}}]})
    monkeypatch.setattr(extract.httpx, "post", post); r = go(c, "a_unfamiliar"); assert r["status"] == "approved" and r["documents"]["bank"]["reader"] == extract.STRONG
def test_ai_tries_again_and_remembers(c, monkeypatch):
    f, n = api.pack("a_unfamiliar")[0], []; forget(); monkeypatch.setenv("GEMINI_API_KEY", "x")
    def post(url, json, **k):
        n.append(url)
        if len(n) == 1: raise httpx.ReadTimeout("slow")
        body = dict(doc_type="bank", account_holder=f["legal_name"], account_number=f["account_number"], bank_code=f["bank_code"]); return httpx.Response(200, request=httpx.Request("POST", url), json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(body)}]}}]})
    monkeypatch.setattr(extract.httpx, "post", post); assert go(c, "a_unfamiliar")["status"] == "approved" and len(n) == 2
    extract._seen.clear(); assert go(c, "a_unfamiliar")["status"] == "approved" and len(n) == 2  # as after a restart


# ---- two sides: vendors never reach anything internal
def test_portal_cannot_call_the_team_side(c):
    r = go(c, "d_north_south"); inside = [(m, p.pattern) for m, p, _, side in api.ROUTES if side == "team"]; assert len(inside) >= 18
    for m, p in inside:
        path = p.strip("^$").replace("(?P<id>[^/]+)", r["id"]).replace("(?P<key>[^/]+)", "01_clean"); path = __import__("re").sub(r"\(\?P<\w+>\[\^/\]\+\)", "bank", path)
        got = c.request(m, "/api/portal/" + path, **({"json": {}} if m == "POST" else {})); assert got.status_code in (404, 422) and "legal_name" not in got.text, path  # 422 is the vendor's own form, which shares one address
    assert c.get("/api/submissions").status_code == 404 and c.get("/api/other/submissions").status_code == 404
def test_team_side_has_no_vendor_requests(c): assert c.post("/api/team/plan", json={}).status_code == 404 and c.get("/api/team/track/x").status_code == 404
def test_pages_do_not_load_each_other(c):
    a = c.get("/").text; c.post("/api/signin", json={}); b = c.get("/team").text; assert "portal.js" in a and "team.js" not in a and "team.js" in b and "portal.js" not in b
    js = c.get("/portal.js").text; assert not any(w in js for w in ("submissions/${", "matrix", "Test vendors", "needs_call"))
def test_both_sides_show_the_same_application(c):
    f, d = api.pack("01_clean"); t = c.get("/api/portal/home").json()["apply"]; x = c.post("/api/portal/submissions", data={"body": json.dumps({"form": f, "invite": t})}, files=upload(d)).json()
    assert c.get("/api/portal/track/" + x["token"]).json()["state"] == "approved" and c.get("/api/team/submissions").json()["runs"][0]["id"] == x["id"] and get(c, x["id"])["vendor_sees"] == "approved"
@pytest.mark.parametrize("key,state", [("01_clean", "approved"), ("05_wrong_document", "asked"), ("08_stolen_identity", "review"), ("06_company_personal_account", "asked"), ("v_twin", "duplicate"), ("04_linked_to_blocked", "declined"), ("17_no_identity", "again")])
def test_team_sees_what_the_vendor_sees(c, key, state): r = go(c, key); assert r["vendor_sees"] == state == c.get("/api/portal/track/" + token(c, r)).json()["state"]
def test_lookup_by_reference_and_email(c):
    r = go(c, "01_clean"); mail = r["form"]["email"]; look = lambda ref, email, who=c: who.post("/api/portal/lookup", json={"ref": ref, "email": email})
    assert look(r["ref"], mail.upper()).json()["token"] == look(r["ref"].lower(), mail, TestClient(app)).json()["token"] == token(c, r)
    assert look(r["ref"], "someone@else.example").status_code == 404 and look("", mail).status_code == 422
    api._tries.clear(); codes = [look("0000%02x" % i, mail).status_code for i in range(11)]; assert codes == [404] * 10 + [429]; api._tries.clear()
def test_change_link_shows_little_and_belongs_to_one_vendor(c):
    u = change_url(c, "V-102"); assert u == change_url(c, "V-102") and set(c.get(u).json()) == {"legal_name", "vendor_id", "country", "account", "phone", "buyer", "contact"} and len(c.get(u).json()["phone"]) == 4
    assert c.get("/api/portal/change/V-102").status_code == 404; c.post("/api/team/reset"); assert c.get(u).status_code == 404
def test_approved_vendor_can_ask_to_change_account(c): r = go(c, "01_clean"); x = c.get("/api/portal/track/" + token(c, r)).json()["change"]; assert c.get("/api/portal/change/" + x).json()["vendor_id"] == r["vendor_id"]


# ---- team sign-in
def sign(c, password="pass phrase 1", name="Asha Rao", **h): return c.post("/api/signin", json={"name": name, "password": password}, headers=h)
@pytest.fixture
def locked(monkeypatch): monkeypatch.setenv("TEAM_PASSWORD", "pass phrase 1"); access._failed.clear(); yield TestClient(app); access._failed.clear()
def test_every_team_request_needs_sign_in(locked):
    for m, p, _, side in api.ROUTES:
        if side == "team": assert locked.request(m, "/api/team/" + p.pattern.strip("^$").replace("(?P<", "").replace(">[^/]+)", "")).status_code == 401
    assert "Team sign in" in locked.get("/team").text and "team.js" not in locked.get("/team").text and locked.get("/api/portal/home").status_code == 200
def test_sign_in_and_out(locked):
    assert sign(locked, "wrong").status_code == 401 and sign(locked, name=" ").status_code == 401; r = sign(locked); assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "pass" not in r.headers["set-cookie"]
    assert locked.get("/api/team/me").json() == {"name": "Asha Rao", "sign_in": True} and "team.js" in locked.get("/team").text
    locked.post("/api/signout"); assert locked.get("/api/team/submissions").status_code == 401
def test_cookie_cannot_be_forged_or_outlive_the_password(locked, monkeypatch):
    sign(locked); good = locked.cookies["team"]; text, mark = good.split(".")
    for bad in (text, text + ".", text + "." + mark[:-2] + "xx", "x." + mark, "." , "a.b.c", access.base64.urlsafe_b64encode(b'{"name":"x","until":9999999999}').decode().rstrip("=") + "." + mark): assert access.who(bad) is None, bad
    real = access.time.time; monkeypatch.setattr(access.time, "time", lambda: real() + 13 * 3600); assert access.who(good) is None; monkeypatch.setattr(access.time, "time", real)
    assert access.who(good) == "Asha Rao"; monkeypatch.setenv("TEAM_PASSWORD", "another"); assert access.who(good) is None
def test_guessing_is_cut_off(locked): assert [sign(locked, "no", **{"x-forwarded-for": "9.9.9.9"}).status_code for _ in range(8)] == [401] * 8 and "Too many" in sign(locked, **{"x-forwarded-for": "9.9.9.9"}).json()["detail"] and sign(locked, **{"x-forwarded-for": "8.8.8.8"}).status_code == 200
def test_without_a_password_one_click_opens_the_dashboard(c):
    x = c.get("/team").text; assert "Enter as team" in x and "team.js" not in x and 'type="password"' not in x
    assert c.post("/api/signin", json={}).status_code == 200 and "team.js" in c.get("/team").text; c.post("/api/signout"); assert "Enter as team" in c.get("/team").text
def test_entry_without_a_password_is_worth_nothing_once_one_is_set(c, monkeypatch): c.post("/api/signin", json={}); monkeypatch.setenv("TEAM_PASSWORD", "x y z"); assert c.get("/api/team/me").status_code == 401 and "Team sign in" in c.get("/team").text
def test_decision_carries_the_name(locked):
    sign(locked); r = go(locked, "v_foreign"); locked.post(f"/api/team/submissions/{r['id']}/review", json={"action": "approve", "reason": "exemption seen", "confirmed": True}); r = get(locked, r["id"])
    assert r["review"]["by"] == "Asha Rao" and any(l["text"].startswith("Asha Rao approved") for l in r["log"]) and "Asha" not in str(locked.get("/api/portal/track/" + r["token"]).json())


# ---- what the team reads must be what the system does
def test_faqs_cover_every_case_and_tell_the_truth():
    n, items = handbook.numbers(), [x for g in handbook.faqs()["groups"] for x in g["items"]]; assert sorted(i for x in items for i in x["cases"]) == sorted(n)
    assert all(handbook.expected(n[i]) == x["end"] for x in items for i in x["cases"]) and all(x["end"] is None or x["cases"] for x in items)
def test_rules_page_matches_the_cases():
    n, r = handbook.numbers(), handbook.rules(); assert all(i in n for x in r["principles"] + r["edges"] for i in x["cases"]) and all(x["action"] and x["why"] for x in r["person"]) and all(handbook.expected(n[i]) == x["end"] for x in r["edges"] for i in x["cases"])
    assert sorted(i for x in r["person"] for i in x["cases"]) == sorted(i for i, c in n.items() if handbook.expected(c) == "us")
    assert {t for g in r["vendor"] for t in g["items"]} == {rules.WORRIES[c["lead"]][0] for c in n.values() if handbook.expected(c) == "vendor"}
def test_every_edge_case_can_be_run_from_the_rules_page(): assert all(x["tests"] and all(CASES[t["key"]]["id"] == t["id"] for t in x["tests"]) for x in handbook.rules()["edges"])
def test_process_page_has_every_stage(): assert [s["id"] for s in handbook.process()["stages"]] == [s[0] for s in pipeline.STAGES]
def test_figures_add_up(c):
    for k in ("01_clean", "05_wrong_document", "04_linked_to_blocked", "08_stolen_identity", "c_three"): go(c, k)
    r = go(c, "10_expired_licence"); c.post(f"/api/team/submissions/{r['id']}/reply"); x = c.get("/api/team/analytics").json()
    assert x["total"] == 6 == sum(x["outcomes"].values()) and x["outcomes"] == {"approved": 2, "vendor": 1, "us": 2, "rejected": 1} and (x["straight"], x["first_time"], x["fixed"]) == (2, 1, 1)
    assert sum(p["stopped"] for p in x["path"]) + x["outcomes"]["approved"] == 6 and sum(d["count"] for d in x["days"]) == 6
    assert next(y for y in x["reasons"] if y["title"] == "Document expired")["approved"] == 1 and all(o["why"] for o in x["owners"])
def test_figures_with_nothing(): x = analytics.figures([]); assert x["total"] == 0 and x["reasons"] == [] and len(x["days"]) == 14


# ---- starting up on the hosting server
def test_visitors_see_a_page_while_the_server_starts(monkeypatch):
    from app import serve
    monkeypatch.setattr(serve, "_real", None); monkeypatch.setattr(serve, "begin", lambda: None)
    with TestClient(serve.app) as t:
        r = t.get("/"); assert r.status_code == 200 and "loads by itself" in r.text and 'http-equiv="refresh"' in r.text and "no-store" in r.headers["cache-control"]
        assert "loads by itself" in t.get("/team").text and t.get("/api/health").status_code == 503
        threading.Timer(0.5, lambda: setattr(serve, "_real", app)).start(); assert t.get("/api/portal/home").status_code == 200  # waits instead of failing
        assert t.get("/api/health").status_code == 200 and "portal.js" in t.get("/").text


# ---- the vendor's form
def plan(c, **f): return {x["key"]: x for x in c.post("/api/portal/plan", json={"form": f}).json()["fields"]}
def test_country_comes_first_in_the_tax_step(c):
    tax = lambda **f: [k for k, x in plan(c, **f).items() if x["step"] == "tax"]
    assert tax() == ["country"] and tax(country="IN") == ["country", "no_tax_id", "tax_id", "pan", "msme"] and tax(country="BR") == ["country", "tax_id", "treaty"]
    assert plan(c, postcode="SW1A 1AA")["postcode"]["problem"] is None and plan(c, postcode="SW1A 1AA", country="IN")["postcode"]["problem"]
def test_every_country_can_be_chosen(c):
    x = plan(c)["country"]["choices"]; assert len(x) > 200 and list(x)[0] == "IN" and list(x.values())[1:4] == ["Afghanistan", "Albania", "Algeria"] and x["TR"] == "T\u00fcrkiye"
    assert I.valid_tax_id("BR", "12.345.678/0001-95") is None and I.valid_tax_id("BR", "1")
    for k in I.COUNTRIES: assert plan(c, country=k, entity_type="company", tax_id="ABC12345")["tax_id"]["label"]
def test_other_asks_what_it_is(c):
    x = plan(c, entity_type="other", supply="other"); assert x["entity_other"]["need"] == x["supply_other"]["need"] == "must" and "entity_other" not in plan(c, entity_type="company", supply="goods")
    f, d = api.pack("01_clean"); r = send(c, f | {"supply": "other", "supply_other": "Exhibition stands"}, d); assert r["status"] == "approved" and any(a["value"] == "Exhibition stands" for a in r["answers"])
@pytest.mark.parametrize("a", ["12", "NN", "H-4", "Plot 7"])
def test_any_address_is_accepted(c, a): f, d = api.pack("01_clean"); assert send(c, f | {"address": a}, d)["status"] == "approved"
def test_incomplete_applications_cannot_be_submitted(c):
    f, d = api.pack("01_clean"); post = lambda f, d: c.post("/api/portal/submissions", data={"body": json.dumps({"form": f})}, files=upload(d) or {"none": ("x", b"")}); n = len(c.get("/api/team/submissions").json()["runs"])
    for form_, docs, word in ((f | {"phone": ""}, d, "Phone number"), (f | {"country": ""}, d, "Country"), (f | {"d_true": ""}, d, "declarations"), (f, {k: d[k] for k in ("tax", "pan")}, "proof of bank account"), ({}, {}, "Legal name")):
        x = post(form_, docs); assert x.status_code == 422 and word in x.json()["detail"]
    assert len(c.get("/api/team/submissions").json()["runs"]) == n
def test_company_name_and_mail(c): x = c.get("/api/portal/policy").json(); assert x["buyer_name"] == "MTPL Private Limited" and x["contact_email"] == "shivam.ag9005@gmail.com" and not any("version" in k for k in x) and "errow" not in json.dumps(store.POLICY) + (store.ROOT / "data" / "seed.json").read_text()


# ---- banks outside India
def bank(c, **f): return {k: x for k, x in plan(c, entity_type="company", legal_name="Acme", **f).items() if x["step"] == "bank"}
def test_reason_only_for_a_bank_in_another_country(c):
    assert "bank_country_reason" not in bank(c, country="AF", bank_country="AF") and "bank_country_reason" not in bank(c, country="AF") and bank(c, country="IN", bank_country="AF")["bank_country_reason"]["need"] == "must"
def test_bank_questions_follow_the_country(c):
    x = bank(c, country="IN", bank_country="IN"); assert x["bank_code"]["label"] == "IFSC" and "bank_name" in x and "bank_local" not in x and list(x)[0] == "bank_country"
    for k, account, local, need in (("US", "Account number", "Routing number (ABA)", "must"), ("GB", "IBAN or account number", "Sort code", "must"), ("DE", "IBAN", "Branch or local bank code", "good"), ("AU", "Account number", "BSB code", "must"), ("AF", "Account number", "Branch or local bank code", "good"), ("MX", "CLABE", "Branch or local bank code", "good")):
        x = bank(c, country=k, bank_country=k); assert (x["bank_code"]["label"], x["account_number"]["label"], x["bank_local"]["label"], x["bank_local"]["need"]) == ("SWIFT code", account, local, need) and "bank_name" not in x and x["bank_other"]["need"] == "must"
@pytest.mark.parametrize("k,v,ok", [("DE", "DE89370400440532013000", True), ("DE", "DE89370400440532013001", False), ("DE", "532013000", False), ("DE", "FR1420041010050500013M02606", False), ("GB", "GB29NWBK60161331926819", True), ("GB", "31926819", True), ("AE", "AE070331234567890123456", True), ("AE", "AE07033123456789012345", False), ("US", "000123456789", True), ("AF", "0123456789", True), ("MX", "032180000118359719", True), ("MX", "123", False), ("SG", "1", False)])
def test_account_numbers_abroad(k, v, ok): assert (rules.format_problems(form(country=k, bank_country=k, tax_id="", pan="", account_number=v)).get("account_number") is None) == ok
@pytest.mark.parametrize("k,v,ok", [("US", "021000021", True), ("US", "021000022", False), ("US", "2100", False), ("GB", "60-16-13", True), ("GB", "6016", False), ("AU", "062-000", True), ("AF", "0012", True)])
def test_local_bank_codes(k, v, ok): assert (rules.format_problems(form(country=k, bank_country=k, tax_id="", pan="", account_number="0012345678", bank_local=v)).get("bank_local") is None) == ok
def test_every_iban_country_is_known(): from app import abroad; assert set(abroad.IBAN) | set(abroad.LOCAL) <= set(I.BANK_COUNTRIES)


# ---- a document the vendor adds
@pytest.mark.parametrize("name,data", [("note.pdf", b"%PDF-1.4 broken"), ("old.pdf", None)])
def test_supporting_document_never_changes_the_result(c, name, data):
    f, d = api.pack("01_clean"); data = data or (api.SAMPLES / "a_iso_lapsed" / "support.pdf").read_bytes() if hasattr(api, "SAMPLES") else data or (store.SAMPLES / "a_iso_lapsed" / "support.pdf").read_bytes()
    r = send(c, f, d | {"support": (name, data)}); assert r["status"] == "approved" and any(x["id"] == "support" and x["status"] == "info" for s in r["stages"] for x in s["checks"])


# ---- the two vendors shown live
@pytest.mark.parametrize("key,state,lead", [("normal", "approved", None), ("edge", "review", "bank_real_name")])
def test_vendors_shown_live(c, key, state, lead):
    d = store.ROOT / "tests" / "live" / key; f = json.loads((d / "form.json").read_text()); r = send(c, f, {p.stem: (p.name, p.read_bytes()) for p in d.glob("*.pdf")})
    assert r["vendor_sees"] == state and (r["decision"]["lead"] or None) == lead and f["legal_name"] not in json.dumps([api.pack(k)[0].get("legal_name") for k in api.CASES]) + (store.ROOT / "data" / "seed.json").read_text()


# ---------------------------------------------------------------- email, the vendor list and test results
@pytest.mark.parametrize("typed,meant", [("a@gmial.com", "a@gmail.com"), ("a@gmail.co", "a@gmail.com"), ("a@yaho.com", "a@yahoo.com"), ("a@gmail.com", None), ("a@brindle.in", None), ("a@yahoo.co.in", None)])
def test_mistyped_mail_domains(typed, meant): assert mail.meant(typed) == meant
def test_mail_domain_lookup(monkeypatch):
    class R:
        def __init__(self, j): self.j = j
        def raise_for_status(self): pass
        def json(self): return self.j
    says = {"good.in": {"Status": 0, "Answer": [{"type": 15, "data": "10 mx.good.in."}]}, "none.in": {"Status": 3}, "never.in": {"Status": 0, "Answer": [{"type": 15, "data": "0 ."}]}, "quiet.in": {"Status": 0}}
    monkeypatch.setattr(mail.httpx, "get", lambda u, params, timeout: R(says[params["name"]])); mail._known.clear()
    assert [mail.receives("a@" + d) for d in ("good.in", "none.in", "never.in", "quiet.in", "x.example")] == [True, False, False, None, None]
    def down(*a, **k): raise mail.httpx.ConnectError("no")
    monkeypatch.setattr(mail.httpx, "get", down); mail._known.clear(); assert mail.receives("a@good.in") is None  # nobody is stopped because a lookup failed
def test_applicants_are_on_the_vendor_page(c):
    go(c, "01_clean"); go(c, "05_wrong_document"); x = c.get("/api/team/vendors").json()
    assert len(x["vendors"]) == 4 and [a["status"] for a in x["applied"]] == ["pending"] and "vendor_id" not in x["applied"][0]
def test_a_changed_test_vendor_is_not_a_test():
    f, files = api.pack("01_clean"); assert api.untouched("01_clean", f, files) and not api.untouched("01_clean", f | {"legal_name": "Somebody Else Pvt Ltd"}, files) and not api.untouched("01_clean", f, {})
def test_there_are_a_hundred(): assert len(CASES) == 100
def test_hints_follow_the_country():
    assert set(Q.HINT) | set(Q.NO_GST) <= set(Q.FIELDS); f = form()
    assert "GST" in Q.hint("address", f) and "GST" not in Q.hint("address", form(country="DE")) and all(x in Q.hint("address", f, False) for x in ("GST", "of your country"))
    assert "GST" not in Q.hint("pan", form(no_tax_id="yes")) and "IFSC" in Q.hint("bank_code", f) and "IFSC" not in Q.hint("bank_code", form(country="DE", bank_country="DE"))
    assert not any(w in t for v in Q.HINT.values() for t in v for w in ("Checked", "Matched", "We check"))


def test_an_older_copy_is_brought_up_to_date(monkeypatch):
    """A copy opened before the rules changed shows today's results, and keeps its links and whatever a person did."""
    monkeypatch.setenv("SEED", "on"); ws = "7" * 32; store.ensure_workspace(ws); find = lambda k: next(r for r in store.list_runs(ws) if r["sample"] == k)
    old = find("d_north_south"); store.save_run(old | {"first": {"status": "pending", "waiting": "us", "lead": "near_name"}, "decision": old["decision"] | {"waiting_on": "us"}})
    touched = find("v_foreign"); store.save_run(touched | {"review": {"action": "approve", "reason": "Called them", "confirmed": True, "by": "Asha", "at": 1}, "status": "approved"})
    v = find("a_other_bank"); store.db.delete("vendor", ws, v["vendor_id"]); store.db.put("vendor", ws, "V-120", {"vendor_id": "V-120", "status": "approved", "run_id": v["id"], "history": [], "legal_name": "x"}); store.save_run(v | {"vendor_id": "V-120"})
    changed = find("05_wrong_document"); store.save_run(changed | {"id": "f" * 12, "token": "t9", "sample": "a_llp", "first": {"status": "pending", "waiting": "us", "lead": "holder"}})
    store.db.put("workspace", ws, ws, {"at": 1, "invite": "keepme"}); before = len(store.list_runs(ws)); store.ensure_workspace(ws)
    now = find("d_north_south"); assert (now["id"], now["token"], round(now["created"])) == (old["id"], old["token"], round(old["created"])) and now["decision"]["waiting_on"] == "vendor" and now["first"]["waiting"] == "vendor"
    assert find("v_foreign")["review"]["by"] == "Asha" and store.get_vendor(ws, "V-120")["legal_name"] == v["form"]["legal_name"] and "V-120" in find("a_other_bank")["log"][-1]["text"]
    assert store.get_run(ws, "f" * 12)["sample"] is None and len(store.list_runs(ws)) == before and store.db.get("workspace", ws, ws)["invite"] == "keepme"
    assert all(c["last"]["ok"] for c in api.handle(ws, "GET", "tests", side="team")["cases"] if c["last"])


def test_open_applications_are_linked():
    ws = "8" * 32; store.ensure_workspace(ws); send = lambda f, d: store.get_run(ws, api.start(ws, f, d)["id"])
    a, af = api.pack("d_north_south"); one, two = send(a, af), send(a, af)
    assert one["decision"]["waiting_on"] == "vendor" and (two["status"], two["decision"]["lead"]) == ("rejected", "duplicate") and one["id"][:6].upper() in two["decision"]["message"]["body"]; assert send(a | {"email": "someone@else.example"}, af)["decision"]["lead"] == "twin"  # applying again does not restart the one chance to correct a name
    b, bf = api.pack("01_clean"); assert send(b | {k: a[k] for k in ("bank_name", "account_number", "bank_code")}, bf)["decision"]["lead"] == "shared_account"
    assert send(b, bf)["decision"]["lead"] == "twin"  # the business of the application just before it
def test_two_reviews_cannot_create_the_same_vendor_twice(c):
    f, d = api.pack("v_not_connected"); ws = "9" * 32; store.ensure_workspace(ws); one, two = (store.get_run(ws, api.start(ws, f, d)["id"]) for _ in range(2))
    pipeline.review(one, "approve", "Confirmed by phone", True)
    with pytest.raises(ValueError, match="already an approved vendor"): pipeline.review(two, "approve", "Confirmed by phone", True)


# ---------------------------------------------------------------- when the vendor is right and a document is out of date
def explain(ws, key, e, sub="reply1"):
    f, d = api.pack(key); r = store.get_run(ws, api.start(ws, f, d)["id"]); _, p = api.pack(key, sub); api.handle(ws, "POST", "track/" + r["token"], {"form": {"explain": e}}, p if e["why"] == "renamed" else {}, side="portal"); return store.get_run(ws, r["id"])
def test_a_proved_change_of_name_changes_how_documents_are_read():
    store.ensure_workspace("a1" * 16); r = explain("a1" * 16, "d_renamed", {"why": "renamed", "old": "Harkness Autoparts Private Limited", "text": ""}); d = r["decision"]
    assert r["status"] == "approved" and "Harkness" in d["reason"]
    assert next(m for m in r["matrix"] if m["label"] == "Legal name")["cells"]["pan"]["was"]
def test_a_certificate_alone_never_approves_a_change_of_name(monkeypatch):
    t = api.pack("d_renamed")[0]["tax_id"]
    for ws, rec in (("a5" * 16, None), ("b5" * 16, {"state": "found", "legal_name": "Eastlyn Motors Pvt Ltd"})):
        store.ensure_workspace(ws); monkeypatch.setitem(external.DEMO, t, {k: v for k, v in external.DEMO[t].items() if k != "pan"} | ({"pan": rec} if rec else {})); r = explain(ws, "d_renamed", {"why": "renamed", "old": "Harkness Autoparts Pvt Ltd", "text": ""}); d = r["decision"]; assert (r["status"], d["waiting_on"], d["lead"], d["owner"]) == ("pending", "us", "renamed", "Compliance")
        with pytest.raises(ValueError, match="separately"): pipeline.review(r, "approve", "Looks fine", False)
        pipeline.review(r, "reject", "done", True)
def test_proof_is_asked_for_once_and_can_still_settle_it():
    ws = "a6" * 16; store.ensure_workspace(ws); r = explain(ws, "d_renamed", {"why": "renamed", "old": "Some Other Name Pvt Ltd", "text": ""}); assert r["decision"]["lead"] == "name_proof" and [a["docs"] for a in r["decision"]["asks"]] == [["extra"]]
    _, bad = api.pack("d_renamed_no_proof", "reply1"); api.handle(ws, "POST", "track/" + r["token"], {"form": {}}, bad, side="portal"); r = store.get_run(ws, r["id"]); assert r["decision"]["waiting_on"] == "us"
    ws = "a7" * 16; store.ensure_workspace(ws); r = explain(ws, "d_renamed_no_proof", {"why": "renamed", "old": "Harkness Autoparts Pvt Ltd", "text": ""}); assert r["decision"]["waiting_on"] == "vendor"
def test_another_name_is_asked_about_once():
    ws = "a8" * 16; store.ensure_workspace(ws); f, d = api.pack("d_similar"); r = store.get_run(ws, api.start(ws, f, d)["id"]); assert r["decision"]["waiting_on"] == "vendor"
    api.handle(ws, "POST", "track/" + r["token"], {"form": {}}, {"bank": d["bank"]}, side="portal"); d = store.get_run(ws, r["id"])["decision"]; assert (d["waiting_on"], d["lead"], d["owner"]) == ("us", "holder", "Compliance")
def test_a_third_name_is_still_a_problem():
    store.ensure_workspace("a2" * 16); r = explain("a2" * 16, "d_renamed", {"why": "renamed", "old": "Some Other Name Pvt Ltd", "text": ""}); assert r["decision"]["lead"] == "name_proof" and r["decision"]["waiting_on"] == "vendor" and not any(c["was"] for m in r["matrix"] for c in m["cells"].values())
def test_what_an_explanation_needs():
    store.ensure_workspace("a3" * 16); f, d = api.pack("d_renamed"); t = api.start("a3" * 16, f, d)["token"]; send = lambda e, files={}: api.handle("a3" * 16, "POST", "track/" + t, {"form": {"explain": e}}, files, side="portal")
    assert api.handle("a3" * 16, "GET", "track/" + t, {}, {}, side="portal")["explain"]
    for e, say in (({"why": "zzz"}, "Select"), ({"why": "renamed"}, "earlier name"), ({"why": "renamed", "old": "X Y"}, "Attach"), ({"why": "other", "text": "ok"}, "explain")):
        with pytest.raises(api.Refused, match=say): send(e)
def test_a_mistake_cannot_be_explained_away():
    store.ensure_workspace("a4" * 16); f, d = api.pack("10_expired_licence"); t = api.start("a4" * 16, f, d)["token"]
    assert api.handle("a4" * 16, "GET", "track/" + t, {}, {}, side="portal")["explain"] is None
    with pytest.raises(api.Refused): api.handle("a4" * 16, "POST", "track/" + t, {"form": {"explain": {"why": "other", "text": "It is fine, please approve it"}}}, {}, side="portal")
@pytest.mark.parametrize("a,b,how", [("Rao International Pvt Ltd", "RAO INTL PVT LTD", "near"), ("Lakshmi Engineering Works Pvt Ltd", "LAKSHMI ENGG WORKS PVT LTD", "near"), ("Shree Balaji International Packaging Solutions Pvt Ltd", "SHREE BALAJI INTERNATIONAL PACKAGING SOL", "near"), ("Bluestone Labs Pvt Ltd", "KESAR TECHNOLOGIES PVT LTD", "no"), ("Orchid Foods Pvt Ltd", "ORCHID FOODS LLP", "kind")])
def test_shortened_names(a, b, how): assert names.same_name(a, b) == how
def test_both_names_on_a_document():
    ok = names.both_names; assert ok("changed from ORCHID FOODS PRIVATE LIMITED to NEW ORCHID FOODS PRIVATE LIMITED on 1 May", "Orchid Foods Pvt Ltd", "New Orchid Foods Pvt Ltd")
    assert not ok("NEW ORCHID FOODS PRIVATE LIMITED", "Orchid Foods Pvt Ltd", "New Orchid Foods Pvt Ltd") and not ok("ORCHID FOODS PRIVATE LIMITED", "Orchid Foods Pvt Ltd", "Orchid Foods Private Limited") and not ok("", "A B", "C D")
