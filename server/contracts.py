"""Protocol v1. Only relative durations go on the wire."""
import io
import math
import re
import struct
import uuid
from dataclasses import dataclass, field, asdict, replace

from PIL import Image

VERSION = 1
STAGES = ("S1", "S2", "S3")
MAX_IMAGE = 16 << 20
MAX_BATCH = 32 << 20
MAX_PIXELS = 24_000_000
MAX_FACES = 16
MAX_HOPS = 24
MAX_META = 1 << 20
KEY = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}")


def check(value, why="bad_contract"):
    if not value:
        raise ValueError(why)


def ident(value):
    check(isinstance(value, str) and KEY.fullmatch(value), "bad_id")
    return value


def uid():
    return uuid.uuid4().hex


def number(x, limit=1e12):
    return type(x) in (int, float) and math.isfinite(x) and 0 <= x <= limit


@dataclass(frozen=True)
class Profile:
    detector_id: str
    model_id: str
    exif_policy: str = "encoded_axes"
    align_ver: str = "square-nearest-112-v1"
    mask_policy: str = "none"
    denoise: bool = False
    color_order: str = "RGB"
    collection_ver: str = "mock-v1"
    top_k: int = 5

    @staticmethod
    def for_mode(mode):
        if mode == "Simulation":
            return Profile("sim-grid-v1", "sim-ramp-v1")
        check(mode == "Reference", "unsupported_mode")
        return Profile("tile-logistic-v1", "rgb-pool-mlp-v1")


@dataclass
class Config:
    node: str
    experiment_id: str
    role: str = "server"
    manager: str = ""
    source: bool = False
    assist: bool = False
    policy: str = "B2"
    mode: str = "Simulation"
    work_ms: tuple = (55, 38, 15)
    capacity: int = 64
    budget: int = 128 << 20
    batch: int = 8
    mandatory_limit: int = 5
    protect_ms: int = 3000
    ttl_ms: int = 4500
    worker_timeout_ms: int = 10000
    threshold: float = 5
    snapshot_ttl_ms: int = 1500
    period_ms: int = 100
    retry_ms: int = 350
    retries: int = 5
    terminal_limit: int = 100000
    sim_faces: int = 1
    bw_bpms: float = 2500
    rtt_ms: float = 5
    verify_ms: float = 2
    locked: bool = True

    def __post_init__(self):
        ident(self.node)
        ident(self.experiment_id)
        check(self.role in ("server", "phone") and self.policy in ("B0", "B1", "B2"))
        check(self.role == "server" or (ident(self.manager) and self.manager != self.node))
        check(len(self.work_ms) == 3 and all(number(i, 60000) for i in self.work_ms))
        check(0 <= self.sim_faces <= MAX_FACES and 0 < self.batch <= 32)
        check(0 < self.mandatory_limit <= 32 and self.capacity > 0 and self.budget > 0)
        check(min(self.period_ms, self.ttl_ms, self.worker_timeout_ms, self.bw_bpms, self.retry_ms) > 0)
        check(number(self.threshold) and number(self.protect_ms))
        Profile.for_mode(self.mode)

    @property
    def profile(self):
        return asdict(Profile.for_mode(self.mode))


@dataclass(frozen=True)
class FaceMetadata:
    face_id: str
    face_index: int
    bbox: list
    det_score: float
    landmarks: list
    error: str | None = None

    def validate(self, prefix, index, w, h):
        check(self.face_id == f"{prefix}#f{index}" and self.face_index == index)
        x, y, r, b = self.bbox
        check(0 <= x < r <= w and 0 <= y < b <= h and number(self.det_score, 1))
        check(len(self.landmarks) in (0, 5))
        for u, v in self.landmarks:
            check(number(u, w) and number(v, h))
        if self.error is not None:
            ident(self.error)


def read_image(data, crop=False):
    check(isinstance(data, bytes) and 0 < len(data) <= MAX_IMAGE)
    with Image.open(io.BytesIO(data), formats=["PNG"] if crop else ["PNG", "JPEG"]) as image:
        check(image.width * image.height <= MAX_PIXELS and not getattr(image, "is_animated", False))
        check(not crop or (image.size == (112, 112) and (image.mode == "RGB" or
              (image.mode == "RGBA" and image.getchannel("A").getextrema() == (255,255)))))
        return image.convert("RGB")


@dataclass(frozen=True)
class Payload:
    stage: str
    width: int
    height: int
    faces: tuple[FaceMetadata, ...]
    parts: tuple[bytes, ...]  # S1 original, S2 PNG or S3 LE32. b"" only on a failed face.

    @property
    def size(self):
        return sum(map(len, self.parts))

    @classmethod
    def original(cls, raw):
        im = read_image(raw)
        return cls("S1", im.width, im.height, (), (raw,))

    def validate(self, prefix):
        check(self.stage in STAGES and type(self.width) is type(self.height) is int)
        check(min(self.width, self.height) > 0 and self.width * self.height <= MAX_PIXELS)
        if self.stage == "S1":
            check(not self.faces and len(self.parts) == 1)
            check(read_image(self.parts[0]).size == (self.width, self.height))
            return
        check(0 < len(self.faces) == len(self.parts) <= MAX_FACES and self.size > 0)
        for i, (face, raw) in enumerate(zip(self.faces, self.parts)):
            face.validate(prefix, i, self.width, self.height)
            if face.error is not None:
                check(raw == b"")
            elif self.stage == "S2":
                read_image(raw, True)
            else:
                check(len(raw) == 2048 and all(map(math.isfinite, struct.unpack("<512f", raw))))


@dataclass(frozen=True)
class Task:
    experiment_id: str
    origin: str
    task_id: str
    stage: str
    profile: dict
    entered: float
    visited: tuple
    parent: tuple | None = None  # previous peer, epoch, transfer_key
    waited_ms: float = 0
    path: tuple = ()
    steps: tuple = ()

    @property
    def key(self):
        return self.experiment_id, self.origin, self.task_id

    @property
    def prefix(self):
        return f"{self.origin}:{self.task_id}"

    @property
    def payload_key(self):
        return "/".join((*self.key, self.stage, "v1"))

    def age(self, now):
        return self.waited_ms + max(0, now - self.entered)

    def advance(self, stage, node, now):
        return replace(self, stage=stage, entered=now, visited=(node,), waited_ms=0)

    def manifest(self, now):
        return dict(zip(("experiment_id", "origin", "task_id"), self.key),
                    stage=self.stage, profile=self.profile, visited=list(self.visited),
                    waited_ms=self.age(now), path=list(self.path), steps=list(self.steps),
                    payload_key=self.payload_key)

    @classmethod
    def receive(cls, data, peer, epoch, node, transfer, now):
        task = cls(ident(data["experiment_id"]), ident(data["origin"]), ident(data["task_id"]),
                   data["stage"], data["profile"], now, tuple(map(ident, data["visited"])),
                   (peer, epoch, ident(transfer)), data["waited_ms"],
                   tuple(map(ident, data["path"])), tuple(data["steps"]))
        check(number(task.waited_ms) and task.stage in STAGES and data["payload_key"] == task.payload_key)
        check(0 < len(task.path) < MAX_HOPS and task.path[-1] == peer and task.path[0] == task.origin)
        check(task.visited and task.visited[-1] == peer and len(set(task.visited)) == len(task.visited))
        check(task.path[-len(task.visited):] == task.visited and node not in task.visited)
        check(len(task.steps) == STAGES.index(task.stage))
        for i, s in enumerate(task.steps):
            check(set(s) == {"stage","node","ms"} and s["stage"] == STAGES[i] and ident(s["node"]) and number(s["ms"]))
        return replace(task, visited=task.visited + (node,), path=task.path + (node,))


@dataclass(frozen=True)
class Grant:
    grant_key: str
    source: str
    receiver: str
    source_epoch: str
    receiver_epoch: str
    stage: str
    mode: str
    count: int
    max_bytes: int
    ttl_ms: int
    profile: dict

    def __post_init__(self):
        for name in (self.grant_key, self.source, self.receiver, self.source_epoch, self.receiver_epoch):
            ident(name)
        check(self.stage in STAGES and self.mode in ("mandatory", "pull", "assist"))
        check(all(type(x) is int for x in (self.count, self.max_bytes, self.ttl_ms)))
        check(0 < self.count <= 32 and 0 < self.max_bytes <= MAX_BATCH and 0 < self.ttl_ms <= 120000)


@dataclass(frozen=True)
class Offer:
    offer_id: str
    server_id: str
    stage: str
    available_count: int
    proposed_count: int
    profile: dict
    estimated_workload: float
    estimated_bytes: int


@dataclass
class Receipt:
    grant_key: str
    accepted_items: list = field(default_factory=list)
    rejected_items: list = field(default_factory=list)
    accepted_bytes: int = 0
    verdict: str = "closed"


def outcome(faces):
    bad = sum(bool(f["error"]) for f in faces)
    return "SUCCESS" if not bad else "FAILED" if bad == len(faces) else "PARTIAL"
