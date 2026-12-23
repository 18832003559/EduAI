"""M0 synthetic skill and OpenAI-compatible gateway contract."""
import json
from decimal import Decimal

MATERIAL = {"attempt-7/item-15": {"pointId": "motion.avg_speed", "score": 0, "max": 3,
                                 "observation": "把分段速度直接平均"}}
KNOWLEDGE = {"motion.avg_speed": "全程平均速度等于总路程除以总时间"}
VERSIONS = {"reportType": "entrance", "skillVersion": "demo-1", "knowledgeVersion": "kb-1"}


def validate(report, evidence, knowledge):
    if any(report.get(k) != v for k, v in VERSIONS.items()) or not report.get("findings"):
        raise ValueError("report version or structure")
    for finding in report["findings"]:
        point = finding["pointId"]
        refs = finding["evidence"]
        if point not in knowledge or not refs or len(set(refs)) != finding["sampleCount"]:
            raise ValueError("insufficient evidence")
        for ref in refs:
            item = evidence.get(ref)
            if not item or item["pointId"] != point or not 0 <= item["score"] <= item["max"]:
                raise ValueError("invalid evidence")
    return report


def meter(receipts, reply, prices=None):
    usage = reply["usage"]
    counts = usage["prompt_tokens"], usage["completion_tokens"]
    if any(type(n) is not int or n < 0 for n in counts):
        raise ValueError("invalid usage")
    key = reply["id"]
    if key in receipts:
        if counts != receipts[key]["counts"]:
            raise ValueError("conflicting receipt")
        return
    cost = None if prices is None else sum(Decimal(p)*n for p, n in zip(prices, counts))/1_000_000
    receipts[key] = dict(counts=counts, cost=cost)


def diagnose(client, receipts):
    snapshot = dict(**VERSIONS, evidence=MATERIAL, knowledge=KNOWLEDGE)
    response = client.post("/v1/chat/completions", json={
        "model": "demo", "messages": [{"role": "user", "content": json.dumps(snapshot)}]})
    response.raise_for_status()
    reply = response.json()
    meter(receipts, reply)
    return validate(json.loads(reply["choices"][0]["message"]["content"]), MATERIAL, KNOWLEDGE)

