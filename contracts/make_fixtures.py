"""Synthetic, deterministic codec/inference test patterns. Run as a module."""
import json
from dataclasses import asdict
from PIL import Image
from server.process import ASSETS, Processor, png
from server.contracts import Config, Payload, Task, Grant
from server.wire import pack


def sample(size=224,tiles=2):
    im = Image.new("RGB",(size,size),(20,80,175))
    for i in range(tiles):
        x,y = (i%2)*(size//2), (i//2)*(size//2)
        for j in range(size//2):
            for k in range(size//2):
                im.putpixel((x+j,y+k),(210+j%46,40+k%85,30+i*20))
    return png(im)


def generate():
    cfg = Config("P","fixture",mode="Reference")
    t = Task("fixture","P","test","S1",cfg.profile,0,("P",),path=("P",))
    proc = Processor(cfg)
    raw = sample()
    (ASSETS/"tiles.png").write_bytes(raw)
    (ASSETS/"zero.png").write_bytes(sample(224,0))
    payload = Payload.original(raw)
    doc = {"profile":cfg.profile,"version":1,"stages":{}}
    for i,stage in enumerate(("S1","S2","S3")):
        t = t.advance(stage,"P",0)
        if stage=="S2":
            (ASSETS/"crop.png").write_bytes(payload.parts[0])
            (ASSETS/"crop.rgb").write_bytes(Image.open(ASSETS/"crop.png").tobytes())
        if stage=="S3":
            (ASSETS/"vector.f32le").write_bytes(payload.parts[0])
        grant = Grant("g"+stage,"P","A","ep","ea",stage,"mandatory" if i==2 else "pull",1,
                      payload.size,4500,cfg.profile)
        mime,data = pack(grant,[("x"+stage,t.manifest(12),payload)])
        (ASSETS/(stage+".multipart")).write_bytes(data)
        doc["stages"][stage] = {"mime":mime,"grant":asdict(grant),"task":t.manifest(12)}
        payload = proc.process(t,payload)
        from dataclasses import replace
        t = replace(t,steps=t.steps+({"stage":stage,"node":"P","ms":1},))
    doc["faces"] = payload
    (ASSETS/"fixture.json").write_text(json.dumps(doc,indent=2),"utf8")


if __name__=="__main__":
    generate()
