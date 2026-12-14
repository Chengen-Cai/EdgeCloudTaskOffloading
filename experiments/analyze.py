"""Rebuild primary metrics from source-local monotonic events only."""
import csv
import json
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path


CATEGORIES = ["success","partial","failed","rejected","unfinished","not_submitted"]


def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n","utf8")


def table(path,rows):
    with path.open("w",newline="",encoding="utf8") as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def percentile(samples,p):
    if not samples:
        return None
    values=sorted(samples)
    pos=(len(values)-1)*p
    lo=int(pos)
    return values[lo]+(pos-lo)*(values[min(lo+1,len(values)-1)]-values[lo])


def summarize(workload,events,t0,t1,t2,origin="P"):
    if not t0<=t1<=t2 or t2<=t0:
        raise ValueError("invalid_window")
    submitted,terminal={},{}
    for e in events:
        if e["node"]!=origin or not t0<=e["mono_ms"]<=t2 or e.get("origin",origin)!=origin:
            continue
        if e["type"]=="TASK_SUBMIT":
            submitted.setdefault(e["task_id"],e["mono_ms"])
        elif e["type"]=="TASK_COMPLETE" and e["task_id"] in submitted:
            terminal.setdefault(e["task_id"],e)
    counts=dict.fromkeys(CATEGORIES,0)
    rows,delays,ends=[],[],[]
    if len(set(r["task_id"] for r in workload))!=len(workload):
        raise ValueError("duplicate_schedule")
    for w in workload:
        k=w["task_id"]
        start=submitted.get(k)
        r=terminal.get(k)
        status="not_submitted" if start is None else "unfinished"
        latency=finish=None
        if r and r["status"]!="UNKNOWN":
            status=r["status"].lower()
            finish=r["mono_ms"]
            if finish<start: raise ValueError("terminal_before_submit")
            ends.append(finish)
            if status=="success":
                latency=finish-start
                delays.append(latency)
        counts[status]+=1
        rows.append(dict(w,status=status,actual_ms=None if start is None else start-t0,
             result_ms=None if finish is None else finish-t0,latency_ms=latency,
             path=">".join(r.get("path",[])) if r else "",error=r.get("error","") if r else ""))
    planned=len(workload)
    assert sum(counts.values())==planned
    truncated=bool(counts["unfinished"] or counts["not_submitted"])
    return dict(planned=planned,**counts,window_ms=t2-t0,drain_ms=t2-t1,
                success_rate=counts["success"]/planned if planned else None,
                throughput_s=1000*counts["success"]/(t2-t0),
                mean_ms=st.fmean(delays) if delays else None,p50_ms=percentile(delays,.5),
                p95_ms=percentile(delays,.95),makespan_ms=(t2 if truncated else max(ends,default=t0))-t0,
                truncated=truncated),rows


def analyze(folder):
    folder=Path(folder)
    cfg=json.loads((folder/"config.json").read_text("utf8"))
    window=json.loads((folder/"window.json").read_text("utf8"))
    with (folder/"workload.csv").open(encoding="utf-8-sig") as f:
        work=list(csv.DictReader(f))
    invalid=set(cfg.get("invalid",[]))
    if window.get("log_loss"):invalid.add("source_log_loss")
    records=[]
    nodes={}
    for path in sorted((folder/"nodes").glob("*.jsonl")):
        seq=0
        epochs=set()
        counts=Counter()
        busy,waiting=defaultdict(float),defaultdict(list)
        transfers,links=[],{}
        attempts={}
        for line in path.read_text("utf8").splitlines():
            try:
                e=json.loads(line)
                if e["experiment_id"]!=cfg["experiment_id"] or e["node"]!=path.stem:
                    invalid.add("identity_mismatch");continue
                if e["event_id"]!=seq+1:invalid.add("log_gap")
                seq=e["event_id"]
                epochs.add(e["epoch"])
                kind=e["type"]
                if kind=="NODE_START":
                    for key in ("mode","policy"):
                        if key in cfg and e["config"][key]!=cfg[key]:invalid.add("config_mix")
                if kind=="NODE_STOP":invalid.update(e["invalid"])
                if kind in ("EMERGENCY","RUNTIME_ERROR","CORE_ERROR","CONTROL_OVERFLOW"):invalid.add(kind)
                if kind=="WORK_START":
                    if e["stage"] in attempts:invalid.add("overlap")
                    attempts[e["stage"]]=e["attempt"]
                if kind in ("WORK_END","WORK_FAIL"):
                    if attempts.pop(e["stage"],None)!=e["attempt"]:invalid.add("physical_mismatch")
                    busy[e["stage"]]+=e["ms"]
                if kind=="DEQUEUE":waiting[e["stage"]].append(e["wait_ms"])
                if kind=="TRANSFER_START":transfers.append(e["payload_bytes"])
                if kind=="LINK":links[e["peer"]]={k:e[k] for k in ("rtt_ms","bw_bpms","verify_ms","samples")}
                counts[kind]+=1
                if kind in ("TASK_SUBMIT","TASK_COMPLETE"):records.append(e)
            except (ValueError,KeyError,TypeError):
                invalid.add("corrupt_event")
        if len(epochs)!=1:invalid.add("missing_or_mixed_epoch")
        nodes[path.stem]=dict(counts=dict(counts),busy_ms=dict(busy),
             mean_stage_wait_ms={k:st.fmean(v) for k,v in waiting.items()},
             transfers=len(transfers),payload_bytes=sum(transfers),incoming=links)
    if not set(cfg.get("nodes",[cfg.get("origin","P")]))<=nodes.keys():invalid.add("missing_node")
    data,rows=summarize(work,records,window["t0"],window["t1"],window["t2"],cfg.get("origin","P"))
    data.update(experiment_id=cfg["experiment_id"],transport=cfg.get("transport","unspecified"),
                nodes=nodes,invalid=sorted(invalid),valid=not invalid)
    table(folder/"tasks.csv",rows)
    dump(folder/"summary.json",data)
    return data


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument("folders",nargs="+")
    results=[analyze(f) for f in cli.parse_args().folders]
    for r in results:
        print(r["experiment_id"],r["success"],r["planned"],r["p95_ms"],r["invalid"])
    if len(results)>1:
        for k in ("p95_ms","success_rate","throughput_s"):
            v=[r[k] for r in results if r["valid"] and r[k] is not None]
            print(k,v,"mean",st.fmean(v) if v else None,"sd",st.stdev(v) if len(v)>1 else None)
