"""Run only in the disposable --shape Compose topology. Uses real IP traffic."""
import argparse,json,subprocess,time
from pathlib import Path
from server.contracts import ident
import os


def execute(node,*cmd,detach=False):
    args=["docker","compose","-f",os.getenv("M0_COMPOSE","deploy/compose.generated.json"),"exec","-T"]
    if detach:args.append("-d")
    return subprocess.check_output([*args,"node-"+node,*cmd],text=True,timeout=35)


def run(level):
    data={"experiment_id":ident(os.environ["M0_RUN"]),"requested":level,"rates_mbps":{},"tc":{}}
    for node in "ab":data["tc"][node]=execute(node,"sh","/m0/shape.sh",level)
    for a,b in (("a","b"),("b","a")):
        execute(b,"iperf3","-s","-1",detach=True)
        time.sleep(.6) # allow server startup, not used to emulate link bandwidth
        raw=json.loads(execute(a,"iperf3","-c","node-"+b,"-t","6","-O","1","-J"))
        data[a+b]=raw
        data["rates_mbps"][a+b]=raw["end"]["sum_received"]["bits_per_second"]/1e6
    target={"normal":None,"medium":20,"strict":4}[level]
    data["verified"]=all((v>25 if not target else .65*target<=v<=1.15*target)
                         for v in data["rates_mbps"].values())
    folder=Path("measurements")/ident(os.environ["M0_RUN"])
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/(level+"-"+str(time.time_ns())+".json")
    path.write_text(json.dumps(data,indent=2),"utf8")
    print(path,data["rates_mbps"],"verified",data["verified"])
    if not data["verified"]:raise SystemExit("invalid bandwidth")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("level",choices=["normal","medium","strict"])
    run(p.parse_args().level)
