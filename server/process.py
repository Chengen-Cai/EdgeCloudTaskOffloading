"""Toy inference on synthetic tiles only. No identity model or gallery."""
import io
import json
import math
import struct
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Protocol

from .contracts import FaceMetadata, Payload, check, read_image, MAX_FACES

ASSETS = Path(__file__).resolve().parents[1] / "contracts"


def png(img):
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def linear(row,r,g,b):
    return row[0]*r + row[1]*g + row[2]*b + row[3]


def crop(im, box):
    x,y,right,bottom = box
    w,h = right-x,bottom-y
    # Integer indexing is deliberate so Java and Python select identical pixels.
    pixels = im.load()
    from PIL import Image
    out = Image.new("RGB",(112,112))
    out.putdata([pixels[x+i*w//112,y+j*h//112] for j in range(112) for i in range(112)])
    return out


class S1Process:
    def __init__(self, cfg, model):
        self.cfg,self.model = cfg,model

    def process(self,t,p):
        im = read_image(p.parts[0])
        w,h = im.size
        faces,parts = [],[]
        if self.model:
            boxes = [(x*w//2,y*h//2,(x+1)*w//2,(y+1)*h//2)
                     for y in range(2) for x in range(2)]
        else:
            boxes = [(0,0,w,h)]*self.cfg.sim_faces
        for box in boxes:
            x,y,r,b = box
            if x == r or y == b:
                continue
            score = 1.0
            if self.model:
                rgb = [v/255 for v in im.getpixel(((x+r)//2,(y+b)//2))]
                score = 1/(1+math.exp(-linear(self.model["detector"],*rgb)))
                if score < .5:
                    continue
            i = len(faces)
            face = FaceMetadata(f"{t.prefix}#f{i}",i,list(box),score,[])
            try:
                parts.append(png(crop(im,box)))
            except Exception:
                face = replace(face,error="align")
                parts.append(b"")
            faces.append(face)
        return Payload("S2",w,h,tuple(faces),tuple(parts))


class S2Process:
    def __init__(self, model):
        self.model = model

    def embed(self,im):
        if not self.model:
            return struct.pack("<512f",*(i/512 for i in range(512)))
        values = []
        for y in range(0,112,14):
            for x in range(0,112,14):
                block = im.crop((x,y,x+14,y+14))
                rgb = [sum(c.getdata())/(196*255) for c in block.split()]
                values.extend(max(0,linear(row,*rgb)) for row in self.model["projection"])
        norm = math.sqrt(sum(x*x for x in values))
        return struct.pack("<512f",*(v/norm for v in values))

    def process(self,t,p):
        faces,parts = [],[]
        for f,data in zip(p.faces,p.parts):
            try:
                parts.append(self.embed(read_image(data,True)) if not f.error else b"")
            except Exception:
                f = replace(f,error="embedding")
                parts.append(b"")
            faces.append(f)
        return Payload("S3",p.width,p.height,tuple(faces),tuple(parts))


class VectorSearch(Protocol):
    def search(self, embeddings: dict[str,bytes], top_k: int) -> dict[str,list]: ...


class MockVectorSearch:
    def search(self, embeddings, top_k):
        return {k:[{"id":f"mock-{i}","score":round(.95-i*.04,3)} for i in range(top_k)]
                for k in embeddings}


def unmatched(f):
    return dict(asdict(f),hits=[])


class S3Process:
    def __init__(self, search:VectorSearch):
        self.search = search

    def process(self,t,p):
        inputs = {f.face_id:v for f,v in zip(p.faces,p.parts) if not f.error}
        k = t.profile["top_k"]
        rows = self.search.search(inputs,k) if inputs else {}
        result = []
        for f in p.faces:
            row = unmatched(f)
            if not f.error:
                if f.face_id not in rows:
                    row["error"] = "search"
                else:
                    row["hits"] = rows[f.face_id][:k]
            result.append(row)
        return result


class Processor:
    def __init__(self,cfg,search=None,overrides=None):
        self.cfg = cfg
        model = None
        if cfg.mode == "Reference":
            model = json.loads((ASSETS/"toy.json").read_text("utf8"))
            check(all(model[k] == cfg.profile[k] for k in ("detector_id","model_id")))
            check(len(model["projection"]) == 8 and len(model["detector"]) == 4)
        self.stages = {"S1":S1Process(cfg,model),"S2":S2Process(model),"S3":S3Process(search or MockVectorSearch())}
        self.stages.update(overrides or {})

    def process(self,t,p):
        check(p.stage == t.stage and t.profile == self.cfg.profile)
        if self.cfg.mode == "Simulation":
            time.sleep(self.cfg.work_ms[int(t.stage[1])-1]/1000)
        out = self.stages[t.stage].process(t,p)
        if t.stage == "S3":
            check([f["face_id"] for f in out] == [f.face_id for f in p.faces])
            return out
        check(out.stage == ("S2" if t.stage == "S1" else "S3") and len(out.faces)<=MAX_FACES)
        if not out.faces:
            check(t.stage=="S1")
            return []
        if all(f.error for f in out.faces):
            return [unmatched(f) for f in out.faces]
        out.validate(t.prefix)
        return out
