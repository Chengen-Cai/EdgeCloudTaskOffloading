"""Run T01–T03 / star / assist on free loopback ports 8011–8013. Only stop children we started."""
import asyncio
import csv
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from experiments.live import main,parser
from experiments.local import topology


def trial(label,n,chain=False,helper=False):
    run=label+"-"+secrets.token_hex(5)
    policy="B0" if n==1 and not helper else "B1"
    args=parser().parse_args(["--run",run,"--policy",policy,"--count",str(1 if policy=="B0" else 56),
                              "--period","30","--servers",str(n)])
    args.chain,args.helper=chain,helper
    configs,edges=topology(run,policy,n,helper=helper,chain=chain)
    urls={k:"http://127.0.0.1:"+str(8011+i) for i,k in enumerate("ABC"[:n])}
    children=[]
    for i in range(n):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",8011+i))
    try:
        for k,url in reversed(list(urls.items())):
            peers={p:u for p,u in urls.items() if (k,p) in edges or (p,k) in edges}
            env=dict(os.environ,M0_NODE=k,M0_PORT=url.rsplit(":",1)[1],M0_HOST="127.0.0.1",M0_RUN=run,
                M0_POLICY=policy,M0_MODE="Simulation",M0_LOCK="1",M0_PERIOD="30",
                M0_PEERS=json.dumps(peers),M0_OBSERVERS=json.dumps(urls),M0_OUTPUT="network-logs",
                M0_WORK="120,80,25",M0_PHONES="P,H" if k=="A" else "")
            children.append(subprocess.Popen([sys.executable,"-m","server.network"],env=env))
        time.sleep(4)
        assert all(p.poll() is None for p in children)
        result=asyncio.run(main(args))
        assert result["valid"] and result["success"]==args.count
        with (Path(args.root)/run/"tasks.csv").open() as f:
            paths=[r["path"] for r in csv.DictReader(f)]
        if helper:assert any("H>A" in path for path in paths)
        elif n==1:assert paths==["P>A"]
        elif n==2:assert any("A>B" in path for path in paths)
        elif chain:assert any("A>B>C" in path for path in paths)
        else:assert any("A>C" in path for path in paths)
        print(label,"PASS",run)
    finally:
        for p in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=10)


if __name__=="__main__":
    os.environ["M0_TOKEN"]=secrets.token_hex(24)
    for args in [("T01",1),("T02",2),("T03",3,True),("star",3),("assist",1,False,True)]:
        trial(*args)
