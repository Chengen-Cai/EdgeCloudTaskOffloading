"""Emit a standalone Compose document (JSON is valid YAML). No secrets are written."""
import argparse
import json
from pathlib import Path
from experiments.local import topology

BASE=Path(__file__).resolve().parent


def build(n=2,chain=False,db=False,shape=False):
    if n not in (1,2,3) or (chain and n!=3) or (shape and n!=2):
        raise ValueError("topology")
    doc={"name":"group13-m0","services":{},"volumes":{}}
    services=doc["services"]
    _,edges=topology("lab",servers=n,chain=chain)
    urls={k:f"http://node-{k.lower()}:8011" for k in "ABC"[:n]}
    for i,k in enumerate(urls):
        name=k.lower()
        peers={p:u for p,u in urls.items() if (k,p) in edges or (p,k) in edges}
        env={"M0_NODE":k,"M0_TOKEN":"${M0_TOKEN:?set M0_TOKEN}","M0_RUN":"${M0_RUN:?use new run ID}",
             "M0_LOCK":"${M0_LOCK:-1}","M0_POLICY":"${M0_POLICY:-B2}","M0_MODE":"${M0_MODE:-Simulation}",
             "M0_WORK":"${M0_WORK:-55,38,15}","M0_PERIOD":"${M0_PERIOD:-50}",
             "M0_PEERS":json.dumps(peers),"M0_OBSERVERS":json.dumps(urls),
             "M0_PHONES":"${M0_PHONES:-P}" if i==0 else ""}
        host="${M0_BIND:-127.0.0.1}" if i==0 else "127.0.0.1"
        service={"build":{"context":"..","dockerfile":"deploy/Dockerfile"},"image":"group13-m0:local",
              "environment":env,"cpus":1.0,"mem_limit":"768m","ports":[f"{host}:{8011+i}:8011"],
              "volumes":[f"results-{name}:/results"],"healthcheck":{"test":["CMD","python","-c",
                  "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8011/health',timeout=2)"],
                  "interval":"10s","timeout":"3s","retries":6}}
        doc["volumes"]["results-"+name]={}
        if shape:service["cap_add"]=["NET_ADMIN"]
        services["node-"+name]=service
        if not db:continue
        etcd,minio,dbid=["m0-"+x+"-"+name for x in ("etcd","minio","milvus")]
        for v in (etcd,minio,dbid):doc["volumes"][v]={}
        services[etcd]={"image":"quay.io/coreos/etcd:v3.5.5","command":["etcd","--data-dir=/etcd",
            "--listen-client-urls=http://0.0.0.0:2379",f"--advertise-client-urls=http://{etcd}:2379"],
            "volumes":[etcd+":/etcd"],"healthcheck":{"test":["CMD","etcdctl","endpoint","health"],
            "interval":"10s","timeout":"5s","retries":12}}
        key="${M0_DB_KEY:?choose isolated lab key}"
        services[minio]={"image":"milvusdb/minio:RELEASE.2024-12-18T13-15-44Z",
            "command":["server","/data"],"volumes":[minio+":/data"],
            "environment":{"MINIO_ROOT_USER":"m0localuser","MINIO_ROOT_PASSWORD":key}}
        services[dbid]={"image":"milvusdb/milvus:v2.4.15","command":["milvus","run","standalone"],
            "depends_on":{etcd:{"condition":"service_healthy"}, minio:{"condition":"service_started"}},
            "environment":{"ETCD_ENDPOINTS":etcd+":2379","MINIO_ADDRESS":minio+":9000",
                          "MINIO_ACCESS_KEY_ID":"m0localuser","MINIO_SECRET_ACCESS_KEY":key},
            "volumes":[dbid+":/var/lib/milvus"],"ports":[f"127.0.0.1:{19531+i}:19530"],
            "healthcheck":{"test":["CMD","curl","-f","http://localhost:9091/healthz"],
                    "interval":"15s","timeout":"10s","start_period":"90s","retries":12}}
    return doc


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--servers",type=int,choices=[1,2,3],default=2)
    p.add_argument("--chain",action="store_true")
    p.add_argument("--db",action="store_true")
    p.add_argument("--shape",action="store_true")
    a=p.parse_args()
    doc=build(a.servers,a.chain,a.db,a.shape)
    out=BASE/"compose.generated.json"
    out.write_text(json.dumps(doc,indent=2),"utf8")
    print(out.name,"services",", ".join(doc["services"]))
