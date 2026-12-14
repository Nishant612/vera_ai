"""Run with the extracted challenge folder containing judge_simulator.py and expanded/."""
import json
import logging
import sys
import os
from unittest.mock import patch
os.environ["VERA_OFFLINE"] = "1"
import composer
from pathlib import Path
from threading import Thread
from werkzeug.serving import make_server
from bot import app
from submission import build, load

root = Path(sys.argv[1]).resolve()
sys.path.append(str(root))
import judge_simulator as judge

logging.getLogger("werkzeug").setLevel(logging.ERROR)
server = make_server("127.0.0.1", 0, app, threaded=True)
Thread(target=server.serve_forever, daemon=True).start()
client = judge.BotClient(f"http://127.0.0.1:{server.server_port}")
times = []


def check(response):
    obj, err, latency = response
    assert not err and latency < 30000, response
    times.append(latency)
    return obj


def tick(ids, now="2026-04-26T10:00:00Z"):
    return check(client._request("POST", "/v1/tick", body_dict={"now":now,"available_triggers":ids}))["actions"]


def verify_model():
    local = app.test_client()
    def push(scope, ident, obj, version=1):
        with app.test_client() as http:
            assert http.post("/v1/context", json=dict(scope=scope,context_id=ident,
                             version=version,payload=obj)).status_code == 200
    def run():
        return local.post("/v1/tick",json=dict(now="2026-04-26T10:00:00Z",
                          available_triggers=["test"])).get_json()["actions"]
    def seed():
        local.post("/v1/teardown")
        push("category","salons",{"slug":"salons"})
        push("merchant","m",dict(category_slug="salons",identity={"name":"Demo"},
                                 performance={"calls":7,"window_days":30}))
        push("trigger","test",dict(kind="renewal_due",merchant_id="m",
                                  payload={"days_remaining":5,"plan":"Pro"}))
    with patch.object(composer, "ENABLED", True):
        composer.reset()
        a, b = {"body":"A"}, {"body":"B"}
        base = dict(support=[""], cta=["Yes", "Ask"])
        ra, rb = dict(base,opening="One"), dict(base,opening="Two")
        with patch.object(composer,"request_choices",side_effect=[[[0,1],None],[[0,0]]]) as choices:
            paths = composer.refine([(a,ra),(b,rb)])
            assert choices.call_args_list[1].args[0] == [rb]
            assert a["body"]=="One Ask" and b["body"]=="Two Yes"
            assert paths == {id(a):"model",id(b):"model"}
        seed()
        with patch.object(composer,"request_choices",return_value=[[1,1]]):
            msg = run()[0]
            assert "7 calls" in msg["body"] and "Reply YES for" in msg["body"]
            assert ", ".join(msg["template_params"]) == msg["body"]
        for value in ([[99,0]], [["Free ₹999",1]], None, TimeoutError(), OSError()):
            seed()
            with patch.object(composer,"request_choices",side_effect=[value,value]):
                msg = run()[0]
                assert "Want a performance recap" in msg["body"] and "999" not in msg["body"]
                assert composer.stats["fallback"] == 1
        seed()
        with patch.object(composer,"request_choices",side_effect=[TimeoutError(),[[1,1]]]):
            assert "7 calls" in run()[0]["body"]
            assert composer.stats == {"accepted":1,"fallback":0}
        seed()
        def update(rows):
            push("merchant","m",dict(category_slug="salons",identity={"name":"Updated"}),2)
            return [[0,0]]
        with patch.object(composer,"request_choices",side_effect=update):
            assert run() == []
        with patch.object(composer,"request_choices",return_value=[[0,0]]):
            assert "Updated" in run()[0]["body"]
    local.post("/v1/teardown")
    print("PASS | model assembly, rejected output, timeout, connection error, mid-request update")


def verify():
    verify_model()
    judge.DATASET_DIR = root/"dataset"
    class Offline:
        def name(self):
            return "offline scenario tests"
    simulator = judge.JudgeSimulator(Offline())
    simulator.client = client
    assert simulator.run("all")
    check(client._request("POST", "/v1/teardown", body_dict={"test":True}))
    assert not any(check(client.healthz())["contexts_loaded"].values())
    db = load(root/"expanded")
    metadata = check(client.metadata())
    assert metadata["team_members"] and metadata["version"] == "3.2.0"
    assert app.test_client().get("/").json["status"] == "ok"
    assert check(client.healthz())["status"] == "ok"
    for name, scope in zip(db, ["category","merchant","customer","trigger"]):
        for i, obj in db[name].items():
            assert check(client.push_context(scope,i,1,obj))["accepted"]
        if scope == "customer":
            assert sum(check(client.healthz())["contexts_loaded"].values()) == 255
    assert sum(check(client.healthz())["contexts_loaded"].values()) == 355
    triggers = db["triggers"]
    ids = list(triggers)
    assert not tick(ids,"2027-01-01T00:00:00Z")
    first = tick(ids[:3])
    assert len(first) == 3 and not tick(ids[:3])
    assert any("JIDA" in a["body"] for a in first)
    assert any(a["send_as"]=="merchant_on_behalf" for a in first)
    recall = next(a for a in first if a["customer_id"])
    def customer_reply(msg, turn):
        return check(client._request("POST","/v1/reply",body_dict=dict(
            conversation_id=recall["conversation_id"], merchant_id=recall["merchant_id"],
            customer_id=recall["customer_id"], from_role="customer", message=msg, turn_number=turn)))
    assert "06 Nov" in customer_reply("other time?",2)["body"]
    assert "06 Nov" in customer_reply("yes",3)["body"]
    mid = triggers[ids[0]]["merchant_id"]
    merchant = db["merchants"][mid]
    updated = dict(merchant, performance={"calls":321,"window_days":7})
    ack = check(client.push_context("merchant",mid,2,updated))
    assert check(client.push_context("merchant",mid,2,merchant)) == ack
    local = app.test_client()
    assert local.post("/v1/context",json=dict(scope="merchant",context_id=mid,version=1,payload=merchant)).status_code == 409
    for path in ("context","tick","reply"):
        assert local.post("/v1/"+path,json={}).status_code == 400
    assert check(client.push_context("trigger","new",1,dict(kind="perf_dip",payload=dict(merchant_id=mid,metric="calls",delta_pct=-.1))))["accepted"]
    assert "321" in tick(["new"])[0]["body"]
    actions = first[:]
    for step in range(12):
        batch = tick(ids)
        assert len(batch) <= 20
        if not step:
            assert len(batch) == 20
        actions.extend(batch)
    assert len(actions)==len({a["conversation_id"] for a in actions})
    assert not any(a["trigger_id"].startswith("trg_081") for a in actions)
    assert all(a["body"] == ", ".join(a["template_params"]) for a in actions)
    conv = next(a["conversation_id"] for a in first if a["trigger_id"]==ids[0])
    assert "38%" in check(client.reply(conv,mid,"Yes send abstract",2))["body"]
    for i,(msg,expected) in enumerate([("Thank you for contacting us! Our team will respond shortly.","end"),
        ("Ok lets do it. Whats next?","send"),("busy","wait"),("Stop messaging me. This is useless spam.","end")]):
        assert check(client.reply("test"+str(i),mid,msg,2))["action"]==expected
    assert check(client.push_context("trigger","blocked",1,dict(kind="curious_ask_due",merchant_id=mid)))["accepted"]
    assert not tick(["blocked"])
    drafts = list(build(root/"expanded"))
    assert drafts == [json.loads(line) for line in Path("submission.jsonl").read_text(encoding="utf8").splitlines()]
    from bot import compose
    # Verify unseen inputs, independent of canonical pair IDs and seed values.
    shop = dict(category_slug="salons",identity={"owner_first_name":"Dev","locality":"North Market"},
                performance={"calls":19,"window_days":14}, offers=[{"title":"Haircut ₹320","status":"active"},
                {"title":"Old ₹99","status":"expired"}])
    event = dict(kind="festival_upcoming",payload={"festival":"Holi","date":"2027-03-22"})
    post = compose({},shop,event)["body"]
    assert all(token in post for token in ("Dev","North Market","19 calls","14 days","₹320","Holi","2027-03-22"))
    assert "₹99" not in post
    shop["performance"]["calls"] = 41
    assert "41 calls" in compose({},shop,event)["body"]
    event = dict(kind="appointment_tomorrow",payload={"appointment_time":"11:15 AM"})
    reminder = compose({},shop,event,dict(identity={"name":"Sam"},relationship={"last_visit":"2026-03-01"}))
    assert "11:15 AM" in reminder["body"] and "Draft only" in reminder["rationale"]
    sparse = compose({},shop,dict(kind="appointment_tomorrow",payload={"placeholder":True}),
                     dict(identity={"name":"Sam"},relationship={"last_visit":"2026-03-01"}))
    assert "tomorrow" in sparse["body"] and "2026-03-01" not in sparse["body"]
    from bot import ordered_slots
    times_available = [{"iso":"2026-11-05T09:00:00+05:30"},{"iso":"2026-11-05T18:00:00+05:30"}]
    customer = dict(identity={"name":"Sam"},preferences={"preferred_slots":"weekday_evening"})
    payload = dict(due_date="2026-11-10",available_slots=times_available)
    assert ordered_slots(customer,payload)[0] == times_available[1]
    assert "06:00 PM" in compose({},shop,dict(kind="recall_due",payload=payload),customer)["body"]
    scores = [judge.LLMScorer(None,None)._fallback_score(a).total for a in actions]
    assert min(scores)>0
    print(f"PASS | {len(times)} HTTP calls | max {max(times):.0f} ms | {len(actions)} actions | 30 drafts | simulator fallback only {sum(scores)/len(scores):.1f}/50")


try:
    verify()
finally:
    server.shutdown()
