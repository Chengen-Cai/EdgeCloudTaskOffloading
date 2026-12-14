"""Replay emitted logs into a temporary folder. Reject altered or incomplete evidence."""
import csv,json,shutil,tempfile
from pathlib import Path
from experiments.analyze import analyze
from tests.test_metrics import fixture

root=Path("verification")
with tempfile.TemporaryDirectory() as temp:
    for src in sorted(root.glob("*/*/summary.json")):
        original=json.loads(src.read_text("utf8"))
        out=Path(temp)/src.parent.name
        shutil.copytree(src.parent,out)
        actual=analyze(out)
        assert actual==original
        assert (src.parent/"tasks.csv").read_bytes()==(out/"tasks.csv").read_bytes()
        assert actual["planned"]==actual["success"]
        if src.parents[1].name=="dry":
            assert actual["valid"]==(src.parent.name[:4] not in ("DR08","DR09"))
        for f in (out/"nodes").glob("*.jsonl"):
            data=f.read_text("utf8")
            assert all(k not in data for k in ['"token":','"aligned_b64":','"embedding":','"blobs":'])
            events=list(map(json.loads,data.splitlines()))
            assert events[-1]["type"]=="NODE_STOP" and not events[-1]["busy"]
        print(src.parent.name,actual["success"],"PASS replay",actual["invalid"])
assert fixture()==json.loads((root/"statistics.json").read_text("utf8"))
print("AT06 PASS",fixture())
