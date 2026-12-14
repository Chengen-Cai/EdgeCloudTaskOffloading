"""Compare the supplied public POC with the M0 port. The ZIP is never modified."""
from pathlib import Path
import hashlib, random, sys, zipfile, tempfile, ast
from server.policy import PullPlanner, StageSnapshot
from server.state import StageQueue
from server.contracts import Task


def compare(path):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    print(path.name,digest)
    assert digest=="ece776389da616f6e211ab14d552c7d08125b884794c0e4656b2d345eea016d8", "review new snapshot first"
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path) as archive:
        pkg=Path(folder)/"public_poc"
        pkg.mkdir()
        for name in ("__init__","policy","model","controller","transfers"):
            src=archive.read("edge-task-offloading-public-main/"+name+".py")
            (pkg/(name+".py")).write_bytes(src)
            for obj in ast.walk(ast.parse(src)):
                if isinstance(obj,ast.FunctionDef) and obj.name in (
                    "choose","tick","eligible","claim_for","finish","reserve","on_batch","forward","on_offer"):
                    print(name,obj.name,obj.lineno)
        sys.path.insert(0,folder)
        from public_poc import policy as old, model
        sys.path.pop(0)
        rng=random.Random(13)
        for i in range(3000):
            w=rng.randrange(31)
            src=StageSnapshot(w,rng.randrange(w+1),rng.randrange(4),40,rng.random()*40,rng.random()*100,0)
            dst=StageSnapshot(rng.randrange(15),0,rng.randrange(6),20,4,rng.random()*50,rng.random()*125)
            args=(("B0","B1","B2")[i%3],src,dst,rng.randrange(13),rng.randrange(40),lambda k:5+7*k)
            age=rng.random()*20
            ref=old.PullPlanner.choose(*args,source_age=age)
            got=PullPlanner.choose(*args,source_age=age)
            assert (ref.count,ref.score,ref.costs)==(got.count,got.score,got.costs)
        print("PASS 3000 seeded plans (1000 per policy), counts / scores / J(k)")
        for j in range(200):
            q1,q2=model.StageQueue(32,10),StageQueue(32,10)
            for i in range(20):
                instant=rng.randrange(60)
                seen=("P","A") if rng.randrange(2) else ("P",)
                q1.put(model.Task(str(i),"P","S1",instant,seen),instant)
                q2.put(Task("compare","P",str(i),"S1",{},instant,seen),instant)
            args=("A",rng.randrange(20),80,rng.randrange(100),bool(j%2))
            assert [t.task_id for t in q1.claim_for(*args)]==[t.task_id for t in q2.claim_for(*args)]
        print("PASS 200 seeded claim orders, visits and protection")


if __name__=="__main__":
    compare(Path(sys.argv[1]) if len(sys.argv)>1 else Path("../給AI的指令/edge-task-offloading-public-main.zip"))
