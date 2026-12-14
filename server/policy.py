"""Ported from Group13 offloading/policy.py and model.py. Units are bytes and ms."""
from dataclasses import dataclass
from math import ceil, floor


@dataclass
class Link:
    rtt_ms: float
    bw_bpms: float
    verify_ms: float
    samples: int = 0

    def delay(self, size, k):
        return self.rtt_ms + ceil(k * size / self.bw_bpms) + self.verify_ms

    def observe(self, size, receive_ms, verify_ms):
        if size and receive_ms > 0:
            rate = size / receive_ms
            self.bw_bpms = rate if not self.samples else (3 * self.bw_bpms + rate) / 4
            self.verify_ms = verify_ms
            self.samples += 1


@dataclass(frozen=True)
class StageSnapshot:
    waiting: int
    eligible: int
    reserved: int
    capacity: int
    remaining: float
    service: float
    workload: float
    oldest: float | None = None
    avg_bytes: int = 1
    running: int = 0
    max_bytes: int = 1

    @property
    def free(self):
        return max(0, self.capacity - self.waiting - self.reserved)


@dataclass(frozen=True)
class Plan:
    count: int
    score: float = 0
    costs: tuple = ()
    reason: str = ""
    candidates: tuple = ()


class PullPlanner:
    @staticmethod
    def choose(policy, source, receiver, limit, threshold, delay, *, source_age=0):
        cap = min(receiver.free, source.eligible, limit)
        if policy == "B0" or cap <= 0:
            return Plan(0, reason="mandatory_only" if policy == "B0" else "limit")
        if policy == "B1":
            d = source.waiting - receiver.waiting - receiver.reserved
            k = min(cap, max(0, floor(d / 2)))
            return Plan(k, d if k else 0, reason="difference", candidates=({"D": d, "cap": cap},))
        if policy != "B2":
            raise ValueError("unknown policy")
        left = max(0, source.remaining - source_age)
        rows = []
        for k in range(cap + 1):
            ts = left + (source.waiting - k) * source.service
            m = delay(k) if k else 0
            tr = max(receiver.workload, m) + k * receiver.service if k else receiver.workload
            rows.append(dict(k=k, Ts=ts, Tr=tr, M=m, J=max(ts, tr)))
        costs = tuple(r["J"] for r in rows)
        best = costs.index(min(costs))
        gain = costs[0] - costs[best]
        take = gain > threshold
        return Plan(best if take else 0, gain if take else 0, costs,
                    "gain" if take else "threshold", tuple(rows))


class PhonePolicy:
    @staticmethod
    def can_offload(cfg, manager, stage, mode):
        return cfg.role == "phone" and manager == cfg.manager and (
            (stage == "S3" and mode == "mandatory") or (stage in ("S1", "S2") and mode == "pull"))

    @staticmethod
    def choose_assist(cfg, peer, offer, free, outstanding):
        if (cfg.role != "phone" or not cfg.assist or peer != cfg.manager or peer != offer.server_id
                or offer.stage not in ("S1", "S2") or offer.profile != cfg.profile or outstanding):
            return 0
        return max(0, min(offer.proposed_count, offer.available_count, free, cfg.batch))
