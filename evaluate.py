"""Run the supplied LLMScorer on the 30 expanded test pairs, without fallback scores."""
import json
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from dataclasses import asdict
from pathlib import Path
import composer
from submission import load

FIELDS = ("decision_quality", "specificity", "category_fit", "merchant_fit", "engagement_compulsion")


def evaluate(root, baseline=None):
    if not composer.ENABLED:
        raise SystemExit("Set GROQ_API_KEY or OPENAI_API_KEY in .env or enable VERA_MODEL=1 with an environment key.")
    sys.path.append(str(root))
    import judge_simulator as judge

    class StrictJudge(judge.LLMScorer):
        def _fallback_score(self, action):
            raise RuntimeError("Judge did not return a score. Check API access and quota.")

        def _parse_response(self, response, action):
            obj = json.loads(response[response.index("{"):response.rindex("}")+1])
            if "trigger_relevance" in obj:
                obj.setdefault("decision_quality", obj["trigger_relevance"])
            if not all(type(obj.get(f)) is int and 0 <= obj[f] <= 10 for f in FIELDS):
                raise ValueError("Incomplete judge score")
            return super()._parse_response(json.dumps(obj), action)

    expanded = root/"expanded"
    db = load(expanded)
    pairs = json.loads((expanded/"test_pairs.json").read_text(encoding="utf8"))["pairs"]
    class GroqJudge:
        def complete(self, prompt, system):
            payload = dict(model=composer.MODEL, temperature=0, reasoning_effort="low",
                           max_completion_tokens=2400, response_format={"type":"json_object"},
                           messages=[{"role":"system","content":system},{"role":"user","content":prompt}])
            req = Request(composer.URL, data=json.dumps(payload).encode(), headers={
                "Authorization":"Bearer "+composer.KEY, "Content-Type":"application/json",
                "User-Agent":"VeraChallenge/3.0"})
            for attempt in range(4):
                try:
                    with urlopen(req, timeout=30) as result:
                        return json.load(result)["choices"][0]["message"]["content"]
                except HTTPError as exc:
                    if exc.code != 429 or attempt == 3:
                        raise
                    time.sleep(min(65, max(8, float(exc.headers.get("Retry-After", 30)))))

    provider = GroqJudge() if composer.GROQ else judge.OpenAIProvider(composer.KEY, model="gpt-4o-mini")
    scorer = StrictJudge(provider, None)
    from bot import draft_message
    drafts = []
    saved = {}
    if baseline:
        old = json.loads(baseline.read_text(encoding="utf8"))
        saved = {r["draft"]["test_id"]:r["draft"] for r in old["results"]}
    for pair in pairs:
        if baseline:
            drafts.append((saved[pair["test_id"]],None))
            continue
        m = db["merchants"][pair["merchant_id"]]
        cat = db["categories"][m["category_slug"]]
        t = db["triggers"][pair["trigger_id"]]
        c = db["customers"].get(pair.get("customer_id"))
        draft = dict(test_id=pair["test_id"], **draft_message(cat,m,t,c))
        drafts.append((draft, composer.plan(cat,m,t,draft)))
    paths = {}
    for i in range(0,len(drafts),10):
        paths.update(composer.refine(drafts[i:i+10], evaluation=True))
    print("Composition", composer.stats)
    if composer.stats["fallback"]:
        raise SystemExit([(d["test_id"],paths[id(d)]) for d,_ in drafts if paths.get(id(d),"").startswith("fallback")])
    rows = []
    for pair, (draft, _) in zip(pairs, drafts, strict=True):
        m = db["merchants"][pair["merchant_id"]]
        c = db["customers"].get(pair.get("customer_id"))
        t = db["triggers"][pair["trigger_id"]]
        score = scorer.score(draft, db["categories"][m["category_slug"]], m, t, c)
        print(pair["test_id"], score.total, "/50")
        rows.append(dict(draft=draft, composition="saved_baseline" if baseline else paths.get(id(draft),"local_by_design"),
                         score=asdict(score), total=score.total))
    report = dict(model=composer.MODEL, judge=composer.MODEL if composer.GROQ else "gpt-4o-mini",
                  model_choices=composer.stats["accepted"], offline_choices=composer.stats["fallback"],
                  averages={f:round(sum(r["score"][f] for r in rows)/len(rows),2) for f in FIELDS},
                  mean_total=round(sum(r["total"] for r in rows)/len(rows),2), results=rows)
    if baseline:
        report["model"] = old["model"]
    Path("baseline.json" if baseline else "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(report["averages"], report["mean_total"], "/50")


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]).resolve(),Path(sys.argv[2]) if len(sys.argv)>2 else None)
