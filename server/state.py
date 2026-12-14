from collections import deque
from dataclasses import dataclass, asdict
from statistics import fmean
from math import ceil
from .contracts import STAGES, Task, Grant, check, uid
from .policy import StageSnapshot, Link


@dataclass
class RunningAttempt:
    task: Task
    attempt_id: str
    started: float
    deadline: float
    expired: bool = False


class StageQueue:
    def __init__(self, capacity, initial):
        self.capacity, self.initial = capacity, initial
        self.waiting = {}
        self.running = None
        self.samples = deque(maxlen=20)

    @property
    def service(self):
        return fmean(self.samples) if self.samples else self.initial

    def remaining(self, now):
        return max(0, self.service - (now - self.running.started)) if self.running else 0

    def put(self, task, now):
        check(task.key not in self.waiting and len(self.waiting) < self.capacity, "queue_full_or_duplicate")
        self.waiting[task.key] = (task, now)

    def eligible(self, destination, now, protect_ms, mandatory=False):
        return [t for t, _ in self.waiting.values() if mandatory or
                (destination not in t.visited and t.age(now) < protect_ms)]

    def claim_for(self, destination, count, now, protect_ms, mandatory=False, *,
                  size=lambda t: 0, budget=0):
        items = self.eligible(destination, now, protect_ms, mandatory)
        if not mandatory:
            items.sort(key=lambda t: (self.waiting[t.key][1], t.task_id), reverse=True)
        chosen = []
        for task in items[:count]:
            budget -= size(task)
            if budget < 0:
                break
            del self.waiting[task.key]
            chosen.append(task)
        return chosen

    def start(self, now, timeout):
        if self.running or not self.waiting:
            return None
        task, _ = self.waiting.pop(next(iter(self.waiting)))
        self.running = RunningAttempt(task, uid(), now, now + timeout)
        return self.running


class PayloadStore:
    """An input stays charged through physical worker exit and while sending.
    Uploads move a reservation, never spend it twice.
    """
    def __init__(self, budget):
        self.budget = budget
        self.data = {}
        self.reserved = {}
        self.inflight = {}
        self.active = {}

    def usage(self):
        return dict(used=sum(p.size for k,p in self.data.items() if k not in self.active),
                    active_worker=sum(self.active.values()), reserved=sum(self.reserved.values()),
                    inflight=sum(self.inflight.values()))

    @property
    def available_bytes(self):
        return self.budget - sum(self.usage().values())

    def reserve_budget(self, key, amount):
        check(key not in self.reserved and key not in self.inflight and 0 < amount <= self.available_bytes)
        self.reserved[key] = amount

    def uploading(self, key):
        check(key in self.reserved, "busy_or_closed")
        self.inflight[key] = self.reserved.pop(key)

    def abort_upload(self, key, still_open):
        n = self.inflight.pop(key, 0)
        if still_open and n:
            self.reserved[key] = n

    def put(self, task, payload):
        check(payload.size <= self.available_bytes and task.payload_key not in self.data, "budget")
        self.data[task.payload_key] = payload

    def release(self, task):
        self.active.pop(task.payload_key, None)
        self.data.pop(task.payload_key, None)

    def get(self, task):
        return self.data[task.payload_key]


@dataclass
class Reservation:
    grant: Grant
    expires: float
    eta: float


class ReservationBook(dict):
    def entries(self, stage):
        return [r for r in self.values() if r.grant.stage == stage]

    def count(self, stage):
        return sum(r.grant.count for r in self.entries(stage))

    def outstanding(self, peer, stage):
        return any(r.grant.source == peer for r in self.entries(stage))

    def workload(self, stage, q, now):
        work = q.remaining(now) + len(q.waiting) * q.service
        for r in sorted(self.entries(stage), key=lambda e: e.eta):
            work = max(work, r.eta - now) + r.grant.count * q.service
        return work


class NodeState:
    def __init__(self, cfg):
        self.cfg = cfg
        self.epoch = uid()
        self.queues = {s: StageQueue(cfg.capacity, ms) for s,ms in zip(STAGES,cfg.work_ms)}
        self.store = PayloadStore(cfg.budget)
        self.book = ReservationBook()
        self.neighbors = {}
        self.sessions = {}
        self.links = {}
        self.committed = {}
        self.submitted = {}
        self.invalid = set()
        self.stopped = False
        self.seq = 0
        self.last_latency = None

    def supports(self, stage):
        return stage in STAGES and (self.cfg.role == "server" or stage != "S3")

    def free(self, stage):
        q = self.queues[stage]
        return q.capacity - len(q.waiting) - self.book.count(stage)

    def link(self, peer):
        c = self.cfg
        return self.links.setdefault(peer, Link(c.rtt_ms, c.bw_bpms, c.verify_ms))

    def stage(self, s, peer, now):
        q = self.queues[s]
        items = q.eligible(peer, now, self.cfg.protect_ms, not self.supports(s))
        sizes = [self.store.get(t).size for t in items]
        return StageSnapshot(len(q.waiting), len(items), self.book.count(s), q.capacity,
                             q.remaining(now), q.service, self.book.workload(s,q,now),
                             max((t.age(now) for t in items), default=None),
                             ceil(fmean(sizes)) if sizes else 1, int(q.running is not None),
                             max(sizes, default=1))

    def snapshot(self, peer, now):
        self.seq += 1
        return dict(node_id=self.cfg.node, epoch=self.epoch, sequence=self.seq,
                    profile=self.cfg.profile, age_ms=0,
                    supported_stages=[s for s in STAGES if self.supports(s)],
                    stages={s:asdict(self.stage(s,peer,now)) for s in STAGES},
                    available_bytes=self.store.available_bytes,
                    incoming=asdict(self.link(peer)), success=sum(
                        v["status"] == "SUCCESS" for v in self.committed.values()),
                    completed=len(self.committed),last_latency_ms=self.last_latency)

    def check(self):
        assert self.store.available_bytes >= 0
        for s,q in self.queues.items():
            assert self.free(s) >= 0
            assert not q.running or (self.supports(s) and q.running.task.key not in q.waiting)
            assert all(t.payload_key in self.store.data for t,_ in q.waiting.values())
