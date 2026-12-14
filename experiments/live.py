"""Python phone client for a deployed cluster. WS + HTTP, no phone listener."""
import argparse
import asyncio
import csv
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path

from server.contracts import Payload, ident, check
from server.runtime import mono
from server.network import Network,secret
from server.process import ASSETS
from .local import topology
from .run import schedule
from .analyze import table,dump,analyze


async def wait_for(test,seconds):
    deadline=mono()+seconds*1000
    while not test():
        if mono()>deadline:
            raise TimeoutError("connection_or_drain")
        await asyncio.sleep(.02)


async def main(args):
    token=secret()
    run=ident(args.run)
    folder=Path(args.root)/run
    folder.mkdir(parents=True,exist_ok=True)
    nodes=folder/"nodes"
    configs,edges=topology(run,args.policy,args.servers,args.mode,args.helper,args.chain,args.period)
    phone_cfg=configs[0]
    phone=Network(phone_cfg,{"A":args.url},[],token,nodes)
    helper=Network(configs[-1],{"A":args.url},[],token,nodes) if args.helper else None
    if args.workload:
        with Path(args.workload).open(encoding="utf-8-sig") as f:
            work=list(csv.DictReader(f))
        for w in work:w["submit_at_ms"]=int(w["submit_at_ms"])
    else:
        work=schedule(args.count,args.load,[args.image])
    check(work and all(w["submit_at_ms"]>=0 and ident(w["task_id"])!="warmup" for w in work))
    check(len(work)==len({w["task_id"] for w in work}) and work==sorted(work,key=lambda w:w["submit_at_ms"]))
    dataset=Path(args.dataset).resolve()
    images={}
    for name in set(w["image_id"] for w in work):
        source=(dataset/ident(name)).resolve()
        check(source.is_relative_to(dataset))
        images[name]=Payload.original(source.read_bytes())
    table(folder/"workload.csv",work)
    config=dict(experiment_id=run,mode=args.mode,policy=args.policy,nodes=[c.node for c in configs],
        edges=edges,origin="P",transport="ws_http",source=asdict(phone_cfg),invalid=[],
        images={n:hashlib.sha256(p.parts[0]).hexdigest() for n,p in images.items()})
    dump(folder/"config.json",config)
    await phone.start()
    if helper:await helper.start()
    try:
        await wait_for(lambda:"A" in phone.channels and (not helper or "A" in helper.channels),20)
        async with phone.client.get(args.url+"/api/monitor/global") as response:
            response.raise_for_status()
            remote=await response.json()
        config["servers"]={r["node"]:r["config"] for r in remote if not r.get("offline")}
        check(set(config["servers"])==set("ABC"[:args.servers]),"wrong_topology")
        check(all(c["experiment_id"]==run and c["locked"] and c["mode"]==args.mode and
                  c["policy"]==args.policy for c in config["servers"].values()),"wrong_config")
        p=phone.node
        p.submit("warmup",next(iter(images.values())))
        await wait_for(lambda:not p.busy() and (not helper or not helper.node.busy()),30)
        check(next(iter(p.state.committed.values()))["status"]=="SUCCESS","warmup")
        t0=mono()
        phone.emit("RUN_START",planned=len(work))
        for w in work:
            await asyncio.sleep(max(0,t0+w["submit_at_ms"]-mono())/1000)
            p.submit(w["task_id"],images[w["image_id"]],w["submit_at_ms"])
        t1=mono()
        phone.emit("STOP_INPUT")
        try:
            await wait_for(lambda:not p.busy() and (not helper or not helper.node.busy()),args.drain)
        except TimeoutError:
            phone.emit("DRAIN_CUTOFF")
        t2=mono()
        phone.emit("RUN_END",t0=t0,t1=t1,t2=t2)
        await asyncio.sleep(.6)
        for k in "ABC"[:args.servers]:
            server=args.url if k=="A" else f"http://127.0.0.1:{8011+ord(k)-65}"
            async with phone.client.get(server+"/api/export/events",allow_redirects=False) as r:
                r.raise_for_status()
                log=nodes/(k+".jsonl")
                if not log.exists():
                    log.write_bytes(await r.read())
            async with phone.client.get(server+"/api/monitor/local",allow_redirects=False) as r:
                r.raise_for_status()
                snap=await r.json()
                config["invalid"].extend(snap["invalid"])
        dump(folder/"window.json",dict(t0=t0,t1=t1,t2=t2,log_loss=phone.events.lost))
        dump(folder/"config.json",config)
    finally:
        await phone.stop()
        if helper:await helper.stop()
    result=analyze(folder)
    print(json.dumps({k:v for k,v in result.items() if k!="nodes"},ensure_ascii=False))
    print("Evidence:",folder)
    return result


def parser():
    p=argparse.ArgumentParser()
    p.add_argument("--run",default=os.getenv("M0_RUN","demo"))
    p.add_argument("--url",default="http://127.0.0.1:8011")
    p.add_argument("--root",default="collected")
    p.add_argument("--mode",default=os.getenv("M0_MODE","Simulation"))
    p.add_argument("--policy",default=os.getenv("M0_POLICY","B2"))
    p.add_argument("--period",type=int,default=50)
    p.add_argument("--servers",type=int,choices=[1,2,3],default=1)
    p.add_argument("--count",type=int,default=1)
    p.add_argument("--drain",type=float,default=30)
    p.add_argument("--load",choices=["low","high","burst"],default="high")
    p.add_argument("--dataset",default=str(ASSETS))
    p.add_argument("--image",default="tiles.png")
    p.add_argument("--workload")
    p.add_argument("--helper",action="store_true")
    p.add_argument("--chain",action="store_true")
    return p


if __name__=="__main__":
    asyncio.run(main(parser().parse_args()))
