"""One owner per node. No global queue or remote clock access."""
from dataclasses import asdict, replace
from .contracts import (STAGES, Task, Payload, Offer, Grant, Receipt, MAX_BATCH,
                        check, ident, number, uid, outcome)
from .state import NodeState
from .policy import PhonePolicy, PullPlanner, StageSnapshot, Link
from .transfers import TransferService, ResultRouter
from .wire import envelope


class NodeController:
    def __init__(self, cfg, port):
        self.cfg, self.port = cfg, port
        self.state = NodeState(cfg)
        self.transfers = TransferService(self)
        self.router = ResultRouter(self)
        self.inbound, self.admitted = set(), set()
        self.last_required = ""
        self.offers = {}
        self.probes = {}
        self.retired = set()

    @property
    def now(self):
        return self.port.now()

    def event(self, kind, stage=None, task=None, **fields):
        s = self.state
        if task:
            fields.update(task_id=task.task_id,origin=task.origin)
        if stage:
            q = s.queues[stage]
            fields.update(waiting=len(q.waiting),reserved=s.book.count(stage),physical=int(q.running is not None))
        self.port.emit(kind, stage=stage, **fields)

    def hello(self, conn):
        c = self.cfg
        return dict(node_id=c.node, epoch=self.state.epoch, ws_conn_id=conn, protocol_version=1,
                    role=c.role, capabilities={"source":c.source,"assist":c.assist},
                    profile=c.profile,processing_mode=c.mode,experiment_id=c.experiment_id)

    def connect(self, peer, h, conn):
        s,c = self.state,self.cfg
        check(ident(peer) == h["node_id"] and ident(h["epoch"]) and peer != c.node)
        check(h["ws_conn_id"] == conn and h["protocol_version"] == 1 and h["role"] in ("phone","server"))
        check(h["profile"] == c.profile and h["processing_mode"] == c.mode and h["experiment_id"] == c.experiment_id)
        check((peer,h["epoch"]) not in self.retired)
        check(c.role == "server" or (c.manager == peer and h["role"] == "server"))
        old = s.sessions.get(peer)
        if old and old["epoch"] != h["epoch"]:
            self.retired.add((peer,old["epoch"]))
            s.neighbors.pop(peer,None)
            s.links.pop(peer,None)
            for k,r in list(s.book.items()):
                if r.grant.source == peer:
                    self.transfers.expire(k)
        s.sessions[peer] = dict(h,connected=True)
        self.event("CONNECTED",peer=peer)

    def disconnect(self, peer, conn):
        h = self.state.sessions.get(peer)
        if h and h["ws_conn_id"] == conn:
            h["connected"] = False
            self.event("DISCONNECTED",peer=peer)

    def send(self, peer, kind, body):
        if self.state.sessions.get(peer,{}).get("connected"):
            self.port.send(peer,envelope(self.cfg,self.state.epoch,kind,body))

    def submit(self, task_id, raw, scheduled_ms=0):
        s,c = self.state,self.cfg
        t = Task(c.experiment_id,c.node,ident(task_id),"S1",c.profile,self.now,(c.node,),path=(c.node,))
        if t.key in s.submitted:
            return False
        check(c.source and c.role == "phone" and not s.stopped, "source_off")
        s.submitted[t.key] = self.now
        self.event("TASK_SUBMIT","S1",t,scheduled_ms=scheduled_ms)
        try:
            p = raw if isinstance(raw,Payload) else Payload.original(raw)
            check(p.stage == "S1" and s.free("S1") > 0 and s.store.available_bytes >= p.size)
        except Exception:
            self.event("TASK_REJECT","S1",t)
            self.fail(t,"invalid_image_or_capacity","REJECTED")
            return False
        self.enqueue(t,p)
        return True

    def enqueue(self, task, payload, drain=True):
        s = self.state
        check(s.free(task.stage) > 0 and (task.key,task.stage) not in self.admitted)
        s.store.put(task,payload)
        s.queues[task.stage].put(task,self.now)
        self.admitted.add((task.key,task.stage))
        self.event("ENQUEUE",task.stage,task,payload_bytes=payload.size)
        if drain:
            self.drain(task.stage)

    def drain(self, stage):
        s = self.state
        if not s.supports(stage):
            return
        a = s.queues[stage].start(self.now,self.cfg.worker_timeout_ms)
        if a:
            t = a.task
            data = s.store.get(t)
            s.store.active[t.payload_key] = data.size
            self.event("DEQUEUE",stage,t,attempt=a.attempt_id,wait_ms=t.age(self.now))
            self.event("WORK_START",stage,t,attempt=a.attempt_id)
            self.port.work(a,data)

    def result(self,t,faces,status,error=None):
        self.router.forward(t,dict(task_id=t.task_id,origin=t.origin,experiment_id=t.experiment_id,
            transfer_key=None,status=status,faces=faces,error=error,processing_mode=self.cfg.mode,
            execution_summary={"steps":list(t.steps),"path":list(t.path)}))

    def fail(self,t,error,status="FAILED"):
        self.result(t,[],status,error)

    def timeout(self,a):
        if not a.expired:
            a.expired = True
            self.event("TIMEOUT",a.task.stage,a.task,attempt=a.attempt_id)
            self.fail(a.task,"worker_timeout")

    def on_work_done(self,stage,attempt,output=None,error=None,elapsed=None):
        s = self.state
        q = s.queues[stage]
        a = q.running
        if not a or a.attempt_id != attempt:
            return
        if self.now >= a.deadline:
            self.timeout(a)
        t = a.task
        ms = self.now-a.started if elapsed is None else elapsed
        q.running = None
        s.store.release(t)
        if a.expired or error:
            self.event("WORK_FAIL",stage,t,attempt=attempt,ms=ms,reason="late_exit" if a.expired else error)
            if not a.expired:
                self.fail(t,"worker_failure")
        else:
            t = replace(t, steps=t.steps+({"stage":stage,"node":self.cfg.node,"ms":ms},))
            q.samples.append(ms)
            self.event("WORK_END",stage,t,attempt=attempt,ms=ms)
            if isinstance(output,list):
                self.result(t,output,outcome(output))
            elif (not isinstance(output,Payload) or stage == "S3" or
                  output.stage != STAGES[STAGES.index(stage)+1]):
                self.fail(t,"processor_contract")
            elif s.free(output.stage) < 1 or output.size > s.store.available_bytes:
                self.fail(t,"next_stage_capacity")
            else:
                self.enqueue(t.advance(output.stage,self.cfg.node,self.now),output)
        self.drain(stage)

    def publish(self,probe=False):
        s = self.state
        for p,h in list(s.sessions.items()):
            if h["connected"]:
                self.send(p,"status",s.snapshot(p,self.now))
                if probe:
                    key = uid()
                    self.probes[p] = (key,self.now)
                    self.send(p,"probe",{"key":key})

    def status(self,p,b):
        s = self.state
        check(b["node_id"] == p and b["epoch"] == s.sessions[p]["epoch"] and b["profile"] == self.cfg.profile)
        prev = s.neighbors.get(p)
        check(type(b["sequence"]) is int and number(b["age_ms"]) and number(b["available_bytes"]))
        if prev and prev[0]["sequence"] >= b["sequence"]:
            return
        for stage in STAGES:
            q = StageSnapshot(**b["stages"][stage])
            check(all(type(x) is int and 0 <= x <= 1<<32 for x in
                  [q.waiting,q.eligible,q.reserved,q.capacity,q.running,q.avg_bytes,q.max_bytes]))
            check(q.eligible <= q.waiting and q.waiting + q.reserved <= q.capacity and q.running <= 1)
            check(all(number(x) for x in [q.remaining,q.service,q.workload,q.oldest or 0]))
        link = Link(**b["incoming"])
        check(number(link.bw_bpms) and link.bw_bpms > 0 and number(link.rtt_ms) and number(link.verify_ms))
        s.neighbors[p] = (b,self.now)

    def receive(self,peer,m,conn):
        s = self.state
        h = s.sessions[peer]
        check(h["connected"] and conn == h["ws_conn_id"] and m["sender"] == peer and
              m["sender_epoch"] == h["epoch"] and m["experiment_id"] == self.cfg.experiment_id and
              m["version"] == 1 and ident(m["message_id"]))
        kind,b = m["type"],m["body"]
        tr = self.transfers
        if kind == "status":
            self.status(peer,b)
        elif kind == "grant":
            tr.on_grant(peer,Grant(**b))
        elif kind == "receipt":
            tr.on_receipt(peer,Receipt(**b))
        elif kind == "query":
            tr.query(peer,b["grant_key"])
        elif kind == "result":
            self.router.on_result(peer,b)
        elif kind == "result_ack":
            self.router.on_ack(peer,b["transfer_key"])
        elif kind == "probe":
            self.send(peer,"probe_ack",{"key":ident(b["key"])})
        elif kind == "probe_ack":
            probe = self.probes.get(peer)
            if probe and probe[0] == b["key"]:
                s.link(peer).rtt_ms = self.now - self.probes.pop(peer)[1]
        elif kind == "offer":
            self.on_offer(peer,Offer(**b))
        elif kind == "offer_reply":
            pair = (peer,b["stage"])
            offer = self.offers.get(pair)
            if offer and offer[0] == b["offer_id"] and self.now < offer[1]:
                if b["grant"]:
                    g = Grant(**b["grant"])
                    check(g.stage == pair[1] and g.count <= offer[2] and g.mode=="assist")
                    tr.on_grant(peer,g,True)
                del self.offers[pair]
        elif kind == "batch_ready":
            g = Grant(**b)
            check(g.mode == "assist" and g.source == peer)
            if g.grant_key in tr.receipts:
                tr.query(peer,g.grant_key)
            elif g.grant_key in s.book and s.book[g.grant_key].grant == g:
                self.port.fetch(g)
        else:
            raise ValueError("unknown_message")

    def plan(self, source, receiver, age, link, budget):
        c = self.cfg
        delay = lambda k:link.delay(source.avg_bytes,k)
        cap = min(c.batch, min(budget,MAX_BATCH)//max(1,source.max_bytes))
        while cap and delay(cap) >= c.ttl_ms:
            cap -= 1
        return PullPlanner.choose(c.policy,source,receiver,cap,c.threshold,delay,source_age=age),delay

    def decision(self,stage,peer,plan,src,dst,age,link,mode):
        self.event("DECISION",stage,peer=peer,mode=mode,policy=self.cfg.policy,age_ms=age,
                   source=asdict(src),receiver=asdict(dst),link=asdict(link),
                   threshold=self.cfg.threshold,**asdict(plan))

    def tick(self):
        s,c,now = self.state,self.cfg,self.now
        if c.role != "server" or s.stopped:
            return
        peers = {p:(b,now-at+b["age_ms"]) for p,(b,at) in s.neighbors.items()
                 if s.sessions[p]["connected"] and now-at+b["age_ms"] <= c.snapshot_ttl_ms}
        required = []
        for p,(b,age) in peers.items():
            q = StageSnapshot(**b["stages"]["S3"])
            if s.sessions[p]["role"] == "phone" and q.eligible:
                required.append((-((q.oldest or 0)+age),p <= self.last_required,p,q))
        for _,_,p,q in sorted(required):
            count = min(q.eligible,c.mandatory_limit)
            if self.transfers.reserve(p,"S3",count,"mandatory",q.max_bytes,
                                      lambda k:s.link(p).delay(q.avg_bytes,k)):
                self.last_required = p
        if c.policy == "B0":
            return
        for stage in STAGES:
            choices = {p:StageSnapshot(**b["stages"][stage]) for p,(b,_) in peers.items()
                       if b["stages"][stage]["eligible"] and not s.book.outstanding(p,stage)
                       and (stage != "S3" or s.sessions[p]["role"] == "server")}
            while choices:
                dst = s.stage(stage,"",now)
                ranked = []
                for p,src in choices.items():
                    plan,delay = self.plan(src,dst,peers[p][1],s.link(p),s.store.available_bytes)
                    ranked.append((-plan.score,plan.count,p,plan,delay))
                _,k,p,plan,delay = min(ranked)
                src = choices.pop(p)
                self.decision(stage,p,plan,src,dst,peers[p][1],s.link(p),"pull")
                if not k:
                    break
                self.transfers.reserve(p,stage,k,"pull",src.max_bytes,delay)
        for p,(b,age) in peers.items():
            if s.sessions[p]["role"] == "phone" and s.sessions[p]["capabilities"]["assist"]:
                self.offer_help(p,b,age)

    def offer_help(self,p,b,age):
        for stage in STAGES[:2]:
            if self.offers.get((p,stage),(None,0))[1] > self.now:
                continue
            src = self.state.stage(stage,p,self.now)
            if not src.eligible:
                continue
            remote = StageSnapshot(**b["stages"][stage])
            remote = replace(remote,workload=max(0,remote.workload-min(age,remote.remaining)))
            link = Link(**b["incoming"])
            plan,_ = self.plan(src,remote,0,link,b["available_bytes"])
            self.decision(stage,p,plan,src,remote,age,link,"offer")
            if plan.count:
                offer = Offer(uid(),self.cfg.node,stage,src.eligible,plan.count,self.cfg.profile,
                              src.workload,src.max_bytes)
                self.offers[p,stage] = (offer.offer_id,self.now+self.cfg.ttl_ms,plan.count)
                self.send(p,"offer",asdict(offer))

    def on_offer(self,p,o):
        s = self.state
        check(o.stage in STAGES and ident(o.offer_id))
        k = PhonePolicy.choose_assist(self.cfg,p,o,s.free(o.stage),s.book.outstanding(p,o.stage))
        g = self.transfers.reserve(p,o.stage,k,"assist",o.estimated_bytes,
            lambda count:s.link(p).delay(o.estimated_bytes,count)) if k else None
        self.event("OFFER_RECEIVED",o.stage,peer=p,count=g.count if g else 0)
        self.send(p,"offer_reply",dict(stage=o.stage,offer_id=o.offer_id,grant=asdict(g) if g else None))

    def maintain(self):
        s,tr = self.state,self.transfers
        for q in s.queues.values():
            if q.running and self.now >= q.running.deadline:
                self.timeout(q.running)
        tr.maintain()
        for x in list(self.router.pending):
            self.router.retry(x)
        if max(len(tr.claimed),len(tr.receipts),len(tr.terminal),len(self.admitted)) >= self.cfg.terminal_limit:
            s.invalid.add("replay_limit")
            s.stopped = True
        s.check()

    def busy(self):
        s = self.state
        return bool(s.book or self.transfers.sent or self.router.pending or self.transfers.fixed
                    or s.store.inflight or any(q.waiting or q.running for q in s.queues.values()))
