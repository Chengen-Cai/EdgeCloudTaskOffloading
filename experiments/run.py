"""Local dry runs. DR08/09 require real shaping and cannot obtain a PASS here."""
import argparse
import random
import time
import csv
import hashlib
from pathlib import Path
from dataclasses import asdict
from .local import Cluster,topology
from .analyze import dump,table,analyze
from server.runtime import mono
from server.contracts import Payload,uid
from server.process import ASSETS

CASES={
    "DR01":("B0",2,"high","normal"),"DR02":("B1",2,"high","normal"),
    "DR03":("B2",2,"high","normal"),"DR04":("B2",2,"low","normal"),
    "DR05":("B2",2,"burst","normal"),"DR06":("B2",1,"high","normal"),
    "DR07":("B2",3,"high","normal"),"DR08":("B2",2,"high","medium"),
    "DR09":("B2",2,"high","strict")}


def schedule(n,load,names):
    if not 1<=n<=50000:raise ValueError("bad_count")
    return [dict(task_id=f"T{i:05}",image_id=names[i%len(names)],submit_at_ms=
        i*145 if load=="low" else i*9 if load=="high" else (i//12)*450+(i%12)*2) for i in range(n)]


def trial(case,root,mode,n,image,chain=False,helper=False,drain_ms=15000):
    policy,servers,load,network=CASES[case]
    run=case+"-"+uid()[:12]
    folder=root/run
    folder.mkdir(parents=True)
    configs,edges=topology(run,policy,servers,mode,helper,chain)
    raw=image.read_bytes()
    payload=Payload.original(raw)
    work=schedule(n,load,[image.name])
    invalid=[] if network=="normal" else ["bandwidth_not_applied"]
    cfg=dict(experiment_id=run,case=case,policy=policy,mode=mode,origin="P",load=load,
             requested_bandwidth=network,transport="in_process",applied_bandwidth=None,
             invalid=invalid,edges=edges,nodes=[c.node for c in configs],seed=13,
             image_sha256=hashlib.sha256(raw).hexdigest(),node_config=[asdict(c) for c in configs],
             warmup="one source task drained before t0",monitor="jsonl only",drain_limit_ms=drain_ms)
    dump(folder/"config.json",cfg)
    table(folder/"workload.csv",work)
    with Cluster(configs,edges,folder/"nodes") as c:
        p=c.nodes["P"]
        p.submit("warmup",payload)
        if not c.drain():raise RuntimeError("warmup_failed")
        t0=mono()
        c.ports["P"].emit("RUN_START",planned=len(work))
        i=0
        while i<len(work):
            now=mono()
            while i<len(work) and work[i]["submit_at_ms"]<=now-t0:
                row=work[i]
                p.submit(row["task_id"],payload,row["submit_at_ms"])
                i+=1
            c.step()
            if i<len(work):time.sleep(.001)
        t1=mono()
        c.ports["P"].emit("STOP_INPUT")
        drained=c.drain(drain_ms)
        t2=mono()
        c.ports["P"].emit("RUN_END",drained=drained)
        for rt in c.ports.values():
            cfg["invalid"].extend(sorted(rt.node.state.invalid))
    dump(folder/"window.json",dict(t0=t0,t1=t1,t2=t2,log_loss=any(p.events.lost for p in c.ports.values())))
    dump(folder/"config.json",cfg)
    data=analyze(folder)
    return dict(case=case,run=run,planned=n,success=data["success"],p95_ms=data["p95_ms"],
                moves=sum(v["transfers"] for v in data["nodes"].values()),
                servers=",".join(k for k,v in data["nodes"].items() if k!="P" and v["counts"].get("WORK_END")),
                status="PASS_LOCAL" if data["valid"] else "BLOCKED" if network!="normal" else "INVALID",
                invalid=",".join(data["invalid"]))


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--case",choices=[*CASES,"all"],default="DR03")
    cli.add_argument("--mode",choices=["Reference","Simulation"],default="Simulation")
    cli.add_argument("--count",type=int,default=24)
    cli.add_argument("--root",type=Path,default=Path("runs"))
    cli.add_argument("--image",type=Path,default=ASSETS/"tiles.png")
    cli.add_argument("--chain",action="store_true")
    cli.add_argument("--helper",action="store_true")
    a=cli.parse_args()
    selected=[a.case] if a.case!="all" else list(CASES)
    if a.case=="all":
        if a.helper or a.chain:cli.error("matrix uses fixed topology, assistance off")
        random.Random(13).shuffle(selected)
    results=[]
    for case in selected:
        row=trial(case,a.root,a.mode,a.count,a.image,a.chain,a.helper)
        print(row,flush=True)
        results.append(row)
    if len(results)>1:
        table(a.root/("matrix-"+uid()[:8]+".csv"),sorted(results,key=lambda r:r["case"]))
