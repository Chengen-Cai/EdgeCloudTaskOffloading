"""All public methods execute synchronously on the node's single writer."""
from dataclasses import dataclass, asdict
from .contracts import (Grant, Receipt, Task, MAX_BATCH, MAX_HOPS, check, uid, ident,
                        outcome, MAX_FACES)
from .state import Reservation
from .policy import PhonePolicy
from .wire import pack


@dataclass
class Outbound:
    task: Task
    grant: Grant
    state: str = "sending"


class TransferService:
    def __init__(self, node):
        self.n, self.s = node, node.state
        self.claimed = {}   # grant -> (bound grant, tuple of transfer keys)
        self.fixed = {}     # immutable download bytes until confirmed
        self.sent = {}      # x -> original parent
        self.terminal = {}  # x -> (state, peer, epoch, task.key)
        self.receipts = {}  # g -> (grant, Receipt)
        self.checks = {}

    def reserve(self, peer, stage, count, mode, size, delay):
        n, s, cfg = self.n, self.s, self.n.cfg
        if (s.stopped or not s.supports(stage) or s.book.outstanding(peer,stage)
                or peer not in s.sessions):
            return None
        size = max(1, int(size))
        k = min(count, s.free(stage), min(MAX_BATCH,s.store.available_bytes) // size)
        if k <= 0:
            return None
        g = Grant(uid(),peer,cfg.node,s.sessions[peer]["epoch"],s.epoch,stage,mode,k,
                  k*size,cfg.ttl_ms,cfg.profile)
        now = n.now
        s.store.reserve_budget(g.grant_key, g.max_bytes)
        s.book[g.grant_key] = Reservation(g, now + g.ttl_ms, now + delay(k))
        n.event("GRANT",stage,peer=peer,grant=g.grant_key,count=k,mode=mode,max_bytes=g.max_bytes)
        if mode != "assist":
            n.send(peer,"grant",asdict(g))
        return g

    def expire(self, key):
        r = self.s.book.pop(key,None)
        if r:
            self.s.store.reserved.pop(key,None)
            self.receipts[key] = (r.grant,Receipt(key,verdict="expired"))
            self.n.event("GRANT_EXPIRED",r.grant.stage,grant=key)

    def on_grant(self, peer, g, assist_allowed=False):
        n, s = self.n, self.s
        check((g.source,g.source_epoch,g.receiver,g.receiver_epoch,g.profile) ==
              (n.cfg.node,s.epoch,peer,s.sessions[peer]["epoch"],n.cfg.profile), "binding")
        key = g.grant_key
        if key in self.claimed:
            check(self.claimed[key][0] == g)
            if key in self.fixed:
                n.send(peer,"batch_ready",asdict(g))
            return
        if n.cfg.role == "phone":
            check(PhonePolicy.can_offload(n.cfg,peer,g.stage,g.mode))
        else:
            check(n.cfg.policy != "B0" and ((g.mode == "pull" and s.sessions[peer]["role"] == "server")
                  or (g.mode == "assist" and assist_allowed and g.stage != "S3")))
        now = n.now
        tasks = s.queues[g.stage].claim_for(peer, g.count, now, n.cfg.protect_ms,
                    g.mode == "mandatory",size=lambda t:s.store.get(t).size,budget=g.max_bytes)
        batch = []
        for task in tasks:
            x = uid()
            self.sent[x] = Outbound(task,g)
            p = s.store.get(task)
            batch.append((x,task.manifest(now),p))
            n.event("TRANSFER_START",g.stage,task,transfer=x,grant=key,peer=peer,
                    mode=g.mode,payload_bytes=p.size)
        self.claimed[key] = (g,tuple(row[0] for row in batch))
        if batch:
            self.checks[key] = (now + n.cfg.retry_ms,0)
        encoded = pack(g,batch)
        if g.mode == "assist":
            self.fixed[key] = encoded
            self.checks.setdefault(key,(now+n.cfg.retry_ms,0))
            n.send(peer,"batch_ready",asdict(g))
        else:
            n.port.upload(g,encoded)
        n.drain(g.stage)

    def download(self, peer, epoch, key):
        g = self.claimed[key][0]
        check((peer,epoch) == (g.receiver,g.receiver_epoch) and g.mode == "assist")
        return self.fixed[key]

    def on_batch(self, peer, g, batch):
        n,s,key = self.n,self.s,g.grant_key
        check((peer,s.sessions[peer]["epoch"],n.cfg.node,s.epoch,n.cfg.profile) ==
              (g.source,g.source_epoch,g.receiver,g.receiver_epoch,g.profile), "binding")
        if key in self.receipts:
            prev,receipt = self.receipts[key]
            check(prev == g)
            n.send(peer,"receipt",asdict(receipt))
            return receipt
        r = s.book.get(key)
        check(r and r.grant == g,"no_matching_grant")
        if n.now >= r.expires:
            self.expire(key)
            return self.on_batch(peer,g,batch)
        check(len(batch) <= g.count and sum(p.size for _,_,p in batch) <= g.max_bytes)
        receipt = Receipt(key)
        staged, seen, transfers = [], set(), set()
        for x,data,p in batch:
            ident(x)
            check(x not in transfers and x not in n.inbound, "duplicate_transfer")
            transfers.add(x)
            identity = {k:ident(data[k]) for k in ("origin","task_id","experiment_id")}
            identity["transfer_key"] = x
            try:
                t = Task.receive(data,peer,g.source_epoch,n.cfg.node,x,n.now)
                check(t.key[0] == n.cfg.experiment_id and t.profile == g.profile and
                      t.stage == g.stage == p.stage and s.supports(t.stage))
                check((t.key,t.stage) not in n.admitted and t.key not in seen)
                p.validate(t.prefix)
            except (KeyError, TypeError, ValueError, OSError, OverflowError, IndexError,
                    SyntaxError, RuntimeError):
                receipt.rejected_items.append(dict(identity,reason="invalid_or_duplicate"))
                continue
            seen.add(t.key)
            staged.append((t,p,x))
            receipt.accepted_items.append(identity)
            receipt.accepted_bytes += p.size
        # No await or worker dispatch between validation and commit.
        del s.book[key]
        s.store.reserved.pop(key,None)
        s.store.inflight.pop(key,None)
        self.receipts[key] = (g,receipt)
        for task,p,x in staged:
            n.inbound.add(x)
            n.enqueue(task,p,drain=False)
            n.event("TRANSFER_END",g.stage,task,peer=peer,grant=key,transfer=x,payload_bytes=p.size)
        n.send(peer,"receipt",asdict(receipt))
        n.drain(g.stage)
        return receipt

    def close(self, x, state):
        item = self.sent.pop(x)
        g = item.grant
        self.terminal[x] = (state,g.receiver,g.receiver_epoch,item.task.key)
        if state != "rejected":
            self.s.store.release(item.task)
        self._settle(g.grant_key)
        return item.task

    def _settle(self, key):
        if not any(x in self.sent and self.sent[x].state == "sending" for x in self.claimed[key][1]):
            self.fixed.pop(key,None)
            self.checks.pop(key,None)

    def on_receipt(self, peer, receipt):
        key = receipt.grant_key
        if key not in self.claimed:
            return
        g, xs = self.claimed[key]
        check((g.receiver,g.receiver_epoch) == (peer,self.s.sessions[peer]["epoch"]))
        accepts = {i["transfer_key"]:i for i in receipt.accepted_items}
        rejects = {i["transfer_key"]:i for i in receipt.rejected_items}
        check(not accepts.keys() & rejects.keys() and (accepts.keys() | rejects.keys()) <= set(xs))
        for x in xs:
            row = self.sent.get(x)
            if not row or row.state != "sending":
                continue
            task = row.task
            item = accepts.get(x, rejects.get(x))
            if item:
                check(tuple(item[k] for k in ("experiment_id","origin","task_id")) == task.key)
            if x in accepts:
                row.state = "accepted"
                self.s.store.release(task)
            elif x in rejects or receipt.verdict == "expired":
                self.close(x,"rejected")
                if self.s.free(g.stage) > 0:
                    self.s.queues[g.stage].put(task,self.n.now)
                    self.n.event("ENQUEUE",g.stage,task,reason="confirmed_rejection")
                    self.n.drain(g.stage)
                else:
                    self.s.store.release(task)
                    self.n.fail(task,"restore_capacity")
            else:
                continue
            self.n.event("RECEIPT",g.stage,task,grant=key,transfer=x,
                         verdict="accepted" if x in accepts else "rejected")
        self._settle(key)

    def query(self, peer, key):
        if key in self.receipts:
            g,r = self.receipts[key]
            if (g.source,g.source_epoch) == (peer,self.s.sessions[peer]["epoch"]):
                self.n.send(peer,"receipt",asdict(r))

    def maintain(self):
        n = self.n
        for key,r in list(self.s.book.items()):
            if n.now >= r.expires:
                self.expire(key)
        for key,(when,count) in list(self.checks.items()):
            if n.now < when:
                continue
            g,xs = self.claimed[key]
            if count >= n.cfg.retries and n.now >= when + g.ttl_ms:
                for x in xs:
                    if x in self.sent and self.sent[x].state == "sending":
                        t = self.close(x,"unknown")
                        n.event("TRANSFER_FAIL",g.stage,t,transfer=x,grant=key,reason="unknown")
                        n.fail(t,"no_confirmation","UNKNOWN")
                self._settle(key)
            elif count < n.cfg.retries:
                if self.s.sessions.get(g.receiver,{}).get("epoch") == g.receiver_epoch:
                    n.send(g.receiver,"query",{"grant_key":key})
                    n.event("QUERY",g.stage,grant=key,peer=g.receiver)
                self.checks[key] = (n.now + (g.ttl_ms if count == n.cfg.retries-2 else n.cfg.retry_ms),count+1)


class ResultRouter:
    def __init__(self, node):
        self.n = node
        self.pending = {}

    def forward(self, task, result):
        n,s = self.n,self.n.state
        if task.parent is None:
            check(task.origin == n.cfg.node)
            if task.key not in s.committed:
                s.committed[task.key] = result
                if result["status"] == "SUCCESS":
                    s.last_latency = n.now - s.submitted[task.key]
                n.event("TASK_COMPLETE",task.stage,task,status=result["status"],
                        latency_ms=n.now - s.submitted[task.key], path=result["execution_summary"]["path"],
                        error=result.get("error"))
            return
        peer,epoch,x = task.parent
        self.pending[x] = (peer,epoch,dict(result,transfer_key=x),0,0)
        self.retry(x)

    def retry(self, x):
        peer,epoch,result,due,count = self.pending[x]
        n = self.n
        if n.now < due:
            return
        if count > n.cfg.retries:
            n.event("RETURN_UNCONFIRMED",transfer=x,peer=peer)
            del self.pending[x]
            return
        if n.state.sessions.get(peer,{}).get("epoch") == epoch:
            n.send(peer,"result",result)
            n.event("RETURN_SEND",transfer=x,peer=peer,task_id=result["task_id"],origin=result["origin"])
        self.pending[x] = (peer,epoch,result,n.now+n.cfg.retry_ms,count+1)

    def on_result(self, peer, result):
        n = self.n
        tr = n.transfers
        x = result["transfer_key"]
        key = tuple(result[k] for k in ("experiment_id","origin","task_id"))
        epoch = n.state.sessions[peer]["epoch"]
        redelivery = tr.terminal.get(x) == ("returned",peer,epoch,key)
        if not redelivery:
            row = tr.sent.get(x)
            check(row and (row.grant.receiver,row.grant.receiver_epoch,row.task.key) == (peer,epoch,key))
            check(result["processing_mode"] == n.cfg.mode and len(result["faces"]) <= MAX_FACES)
            check(result["status"] in ("FAILED","UNKNOWN") or result["status"] == outcome(result["faces"]))
            summary = result["execution_summary"]
            check(0 < len(summary["path"]) <= MAX_HOPS and all(ident(i) for i in summary["path"]))
            for i,face in enumerate(result["faces"]):
                check(face["face_id"] == f"{key[1]}:{key[2]}#f{i}" and len(face["hits"]) <= n.cfg.profile["top_k"])
        n.send(peer,"result_ack",{"transfer_key":x})
        if not redelivery:
            task = tr.close(x,"returned")
            n.event("RESULT_RECEIVED",task.stage,task,transfer=x,peer=peer)
            self.forward(task,result)

    def on_ack(self, peer, x):
        if x in self.pending and self.pending[x][:2] == (peer,self.n.state.sessions[peer]["epoch"]):
            del self.pending[x]
            self.n.event("RESULT_ACK",transfer=x,peer=peer)
