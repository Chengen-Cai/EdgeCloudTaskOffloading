"""Combine a phone export with read-only server logs. Never extract zip paths."""
import argparse
import json
import os
import zipfile
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from .analyze import analyze,dump
from server.contracts import check,ident


def read_bundle(file):
    with zipfile.ZipFile(file) as z:
        def take(name):
            item=z.getinfo(name)
            check(item.file_size<=128<<20)
            return z.read(item)
        cfg=json.loads(take("config.json"))
        node=ident(cfg["node"])
        body={node+".jsonl":take(node+".jsonl")}
        if cfg["source"]:
            for f in ("workload.csv","window.json"):body[f]=take(f)
        return cfg,body


def collect(phone,urls,folder,helper=None,local=None,bandwidth=None):
    config,files=read_bundle(phone)
    run=ident(config["experiment_id"])
    origin=ident(config["node"])
    out=Path(folder)/run
    out.mkdir(parents=True,exist_ok=False)
    nodes=out/"nodes"
    nodes.mkdir()
    check(config["source"])
    if helper:
        h,extra=read_bundle(helper)
        check(h["experiment_id"]==run and h["node"]!=origin and h["profile"]==config["profile"])
        files.update(extra)
    for name,payload in files.items():
        ((nodes if name.endswith(".jsonl") else out)/name).write_bytes(payload)
    invalid=[]
    servers={}
    for i,url in enumerate(urls):
        node="ABC"[i]
        if local:
            data=(Path(local)/(node+".jsonl")).read_bytes()
        else:
            parts=urlsplit(url)
            check(parts.scheme in ("http","https") and parts.hostname and not parts.username and not parts.path)
            req=Request(url+"/api/export/events",headers={"Authorization":"Bearer "+os.environ["M0_TOKEN"]})
            with urlopen(req,timeout=10) as r:data=r.read()
        check(not (nodes/(node+".jsonl")).exists())
        (nodes/(node+".jsonl")).write_bytes(data)
        head=json.loads(data.splitlines()[0])
        server=head["config"]
        if (server["experiment_id"]!=run or server["mode"]!=config["mode"] or
            not server["locked"] or server["node"]!=node):
            invalid.append("server_config_mismatch")
        servers[node]=server
    if bandwidth:
        b=json.loads(Path(bandwidth).read_text("utf8"))
        if not b.get("verified") or b.get("experiment_id")!=run:invalid.append("unverified_shaping")
        dump(out/"bandwidth.json",b)
    config.update(nodes=[p.stem for p in nodes.glob("*.jsonl")],servers=servers,
                  origin=origin,policy=servers["A"]["policy"],invalid=invalid,transport="android_ws_http")
    dump(out/"config.json",config)
    return analyze(out)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("phone")
    cli.add_argument("--helper")
    cli.add_argument("--servers",type=int,choices=(1,2,3),default=1)
    cli.add_argument("--host",default="127.0.0.1",help="published address for A")
    cli.add_argument("--logs",help="read saved A.jsonl, B.jsonl, ... instead of HTTP")
    cli.add_argument("--root",default="collected")
    cli.add_argument("--bandwidth")
    a=cli.parse_args()
    urls=[f"http://{a.host if i==0 else '127.0.0.1'}:{8011+i}" for i in range(a.servers)]
    summary=collect(a.phone,urls,a.root,a.helper,a.logs,a.bandwidth)
    print({k:v for k,v in summary.items() if k!="nodes"})
