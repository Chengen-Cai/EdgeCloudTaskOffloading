"""Shared execution and monitoring boundary. Only the writer handles completions."""
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from queue import SimpleQueue, Queue, Full
from threading import Thread
from .controller import NodeController
from .contracts import check, ident
from .process import Processor
from .wire import dumps, unpack


def mono():
    return time.monotonic_ns()/1e6


class EventSink:
    def __init__(self,file=None):
        self.recent = deque(maxlen=800)
        self.seq = 0
        self.lost = False
        self.file = file
        if file:
            file.parent.mkdir(parents=True,exist_ok=True)
            self.output = file.open("x",encoding="utf8",buffering=1)
            self.lines = Queue(maxsize=8192)
            self.writer = Thread(target=self.flush,daemon=True)
            self.writer.start()

    def flush(self):
        with self.output as f:
            while True:
                item = self.lines.get()
                if item is None:
                    break
                try:
                    f.write(dumps(item)+"\n")
                except Exception:
                    self.lost = True

    def emit(self,event):
        self.seq += 1
        event.update(event_id=self.seq,timestamp_ms=time.time_ns()//1000000)
        self.recent.append(event)
        if self.file:
            try:
                self.lines.put_nowait(event)
            except Full:
                self.lost = True

    def close(self):
        if self.file:
            self.lines.put(None)
            self.writer.join()


def execute(processor,attempt,data):
    start = mono()
    try:
        result = processor.process(attempt.task,data)
        error = None
    except Exception as exc:
        result,error = None,type(exc).__name__
    return attempt.task.stage,attempt.attempt_id,result,error,mono()-start


class Runtime:
    now = staticmethod(mono)

    def __init__(self,cfg,directory=None):
        self.cfg = cfg
        self.node = NodeController(cfg,self)
        self.processor = Processor(cfg)
        self.pool = ThreadPoolExecutor(3,thread_name_prefix=cfg.node)
        self.done = SimpleQueue()
        self.events = EventSink(directory/(cfg.node+".jsonl") if directory else None)
        self.next_tick = self.next_probe = self.next_resource = 0
        self.resources = {}
        self.emit("NODE_START",config=asdict(cfg))

    def emit(self,kind,**fields):
        self.events.emit(dict(type=kind,node=self.cfg.node,epoch=self.node.state.epoch,
            experiment_id=self.cfg.experiment_id,mono_ms=self.now(),**fields))

    def work(self,a,p):
        self.pool.submit(execute,self.processor,a,p).add_done_callback(lambda f:self.done.put(f.result()))

    def pulse(self):
        n = self.node
        while not self.done.empty():
            n.on_work_done(*self.done.get())
        n.maintain()
        now = self.now()
        if now >= self.next_tick:
            n.publish(now >= self.next_probe)
            n.tick()
            self.next_tick = now+self.cfg.period_ms
            if now >= self.next_probe:
                self.next_probe = now+1000
        if self.events.lost:
            n.state.invalid.add("log_loss")
        if now>=self.next_resource:
            self.next_resource=now+2000
            try:
                import psutil
                if not hasattr(self,"proc"):
                    self.proc=psutil.Process()
                self.resources=dict(cpu_pct=self.proc.cpu_percent(),rss_bytes=self.proc.memory_info().rss)
                self.emit("RESOURCE",**self.resources)
            except Exception:
                self.resources={}

    def ingest(self,peer,g,encoded,elapsed):
        start = self.now()
        parsed,batch = unpack(*encoded,limit=g.max_bytes)
        check(g==parsed and peer==g.source)
        tr,s = self.node.transfers,self.node.state
        replay = g.grant_key in tr.receipts
        receipt = tr.on_batch(peer,g,batch)
        if not replay and receipt.accepted_bytes:
            link=s.link(peer)
            link.observe(receipt.accepted_bytes, max(.001,elapsed),self.now()-start)
            self.emit("LINK",peer=peer,receive_ms=elapsed,**asdict(link))
        return receipt

    def monitor(self):
        n,s=self.node,self.node.state
        return dict(node=self.cfg.node,epoch=s.epoch,run=self.cfg.experiment_id,
                    observed_ms=time.time_ns()//1000000,config=asdict(self.cfg),profile=self.cfg.profile,
                    resources=self.resources,stages={k:asdict(s.stage(k,"",self.now())) for k in s.queues},
                    memory=s.store.usage(),busy=n.busy(),invalid=sorted(s.invalid),
                    pending=len(n.router.pending),outbound=len(n.transfers.sent),
                    peers={p:dict(connected=h["connected"],role=h["role"],
                        age_ms=self.now()-s.neighbors[p][1] if p in s.neighbors else None,
                        status=s.neighbors[p][0] if p in s.neighbors else None)
                        for p,h in s.sessions.items()},events=list(self.events.recent))

    def configure(self,changes):
        n,s=self.node,self.node.state
        if changes == {"emergency":True}:
            s.stopped=True
            s.invalid.add("emergency")
            self.emit("EMERGENCY")
            return
        check(not self.cfg.locked and not n.busy() and not s.stopped and not n.admitted and
              not any(b["completed"] or any(q["waiting"] or q["running"] or q["reserved"]
                  for q in b["stages"].values()) for b,_ in s.neighbors.values()),"locked")
        check(changes and set(changes) <= {"policy","threshold","locked","capacity","batch"})
        from dataclasses import replace
        new = replace(self.cfg,**changes)
        check(type(new.capacity) is int and 0<new.capacity<=4096 and type(new.batch) is int and
              type(new.locked) is bool)
        for key in changes:
            setattr(self.cfg,key,getattr(new,key))
        for q in s.queues.values():
            q.capacity=new.capacity
        self.emit("CONFIG",config=asdict(self.cfg))

    def close(self):
        self.pool.shutdown(wait=True)
        self.emit("NODE_STOP",busy=self.node.busy(),invalid=sorted(self.node.state.invalid))
        self.events.close()
