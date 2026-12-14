"""PC-side isolated dry-run management. No actions outside the given new project."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from .compose import build,BASE
from .shape import run as measure
from experiments.run import CASES
from experiments.analyze import dump,analyze
from server.contracts import ident


def pc():
    cli=argparse.ArgumentParser()
    cli.add_argument("case",choices=list(CASES))
    cli.add_argument("--run",required=True)
    cli.add_argument("--action",choices=["up","down","trial"],default="up")
    cli.add_argument("--db",action="store_true")
    cli.add_argument("--dataset",type=Path)
    opts=cli.parse_args()
    run=ident(opts.run)
    if not run.isalnum() or not run.islower() or not run.isascii():
        cli.error("new run ID must be lowercase letters/digits and include a letter")
    if len(os.environ.get("M0_TOKEN",""))<16:cli.error("set M0_TOKEN")
    policy,n,load,level=CASES[opts.case]
    os.environ.update(M0_POLICY=policy,M0_RUN=run,M0_LOCK="1",M0_PHONES="P",M0_MODE="Simulation",
                      COMPOSE_PROJECT_NAME="group13-m0-"+run)
    path=BASE/("compose."+run+".json")
    os.environ["M0_COMPOSE"]=str(path)
    def dc(*args):
        subprocess.run(["docker","compose","-f",str(path),*args],check=True)
    if opts.action=="down":
        if not path.exists():raise FileNotFoundError(path)
        dc("down")
        return
    if path.exists():raise FileExistsError("Use a fresh run ID")
    doc=build(n,db=opts.db,shape=level!="normal")
    doc["name"]=os.environ["COMPOSE_PROJECT_NAME"]
    dump(path,doc)
    dc("config","--quiet")
    dc("up","--build","-d","--wait","--wait-timeout","240")
    if level!="normal":measure(level)
    if opts.action=="up":
        print("Ready for phone",run,opts.case,load)
        return
    argv=[sys.executable,"-m","experiments.live","--run",run,"--servers",str(n),"--count","24",
          "--policy",policy,"--load",load]
    if opts.dataset:argv+=["--dataset",str(opts.dataset),"--workload",str(opts.dataset/(load+".csv"))]
    subprocess.run(argv,check=True)
    folder=Path("collected")/run
    cfg=json.loads((folder/"config.json").read_text("utf8"))
    cfg.update(case=opts.case,requested_bandwidth=level,load=load)
    if level!="normal":
        evidence=next((Path("measurements")/run).glob(level+"-*.json"))
        data=json.loads(evidence.read_text("utf8"))
        dump(folder/"bandwidth.json",data)
        if not data["verified"]:cfg["invalid"].append("unverified_shaping")
    dump(folder/"config.json",cfg)
    result=analyze(folder)
    print("Trial",run,"valid",result["valid"],"shutdown with the same case and --action down")


if __name__=="__main__":pc()
