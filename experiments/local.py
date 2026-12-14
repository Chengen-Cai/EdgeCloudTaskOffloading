"""In-process transport. Real processor threads and serialized data, never a network measurement."""
import json
import time
from collections import deque
from dataclasses import asdict
from server.runtime import Runtime, mono
from server.wire import dumps
from server.contracts import Config, uid, check


class Local(Runtime):
    def send(self,peer,msg):
        self.bus.append(("ws",self.cfg.node,peer,json.loads(dumps(msg))))

    def upload(self,g,encoded):
        self.bus.append(("post",g.source,g.receiver,(g,encoded)))

    def fetch(self,g):
        self.bus.append(("get",g.source,g.receiver,(g,None)))

    def ingest(self,peer,g,encoded,elapsed):
        # In-memory handoff has no directional throughput sample. Keep calibrated seed.
        from server.wire import unpack
        parsed,rows=unpack(*encoded,limit=g.max_bytes)
        check(parsed==g)
        return self.node.transfers.on_batch(peer,g,rows)


class Cluster:
    def __init__(self,configs,edges,directory=None):
        self.bus=deque()
        self.ports={c.node:Local(c,directory) for c in configs}
        self.nodes={k:p.node for k,p in self.ports.items()}
        self.drop=lambda *args:False
        for p in self.ports.values():
            p.bus=self.bus
        for left,right in edges:
            conn=uid()
            a,b=self.nodes[left],self.nodes[right]
            a.connect(right,b.hello(conn),conn)
            b.connect(left,a.hello(conn),conn)

    def pump(self):
        while self.bus:
            typ,src,dst,payload=self.bus.popleft()
            if self.drop(typ,src,dst,payload):
                continue
            a,b=self.nodes[src],self.nodes[dst]
            if typ=="ws":
                b.receive(src,payload,b.state.sessions[src]["ws_conn_id"])
            else:
                g,encoded=payload
                if typ=="get":
                    encoded=a.transfers.download(dst,b.state.epoch,g.grant_key)
                receipt=self.ports[dst].ingest(src,g,encoded,0)
                if typ=="post" and not self.drop("http_receipt",dst,src,receipt):
                    a.transfers.on_receipt(dst,receipt)

    def step(self):
        for p in self.ports.values():
            p.pulse()
        self.pump()

    def drain(self,timeout_ms=12000):
        end=mono()+timeout_ms
        while mono()<end:
            self.step()
            if not any(n.busy() for n in self.nodes.values()):
                return True
            time.sleep(.002)
        return False

    def close(self):
        for p in self.ports.values():
            p.close()

    def __enter__(self):
        return self

    def __exit__(self,*a):
        self.close()


def topology(run,policy="B2",servers=2,mode="Simulation",helper=False,chain=False,period=20):
    flags=dict(experiment_id=run,policy=policy,period_ms=period,mode=mode)
    configs=[Config("P",role="phone",manager="A",source=True,work_ms=(85,47,1),**flags)]
    configs.extend(Config(x,**flags) for x in "ABC"[:servers])
    edges=[("P","A")]
    if servers>1:
        edges.append(("A","B"))
    if servers>2:
        edges.append(("B" if chain else "A","C"))
    if helper:
        configs.append(Config("H",role="phone",manager="A",assist=True,**flags))
        edges.append(("H","A"))
    return configs,edges
