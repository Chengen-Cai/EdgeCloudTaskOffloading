"""Reproducible synthetic load sizes and paired schedules. Never reads personal photos."""
import argparse
import hashlib
import random
from pathlib import Path
from PIL import Image
from server.process import png
from .analyze import table,dump
from .run import schedule


def generate(out,size,n,seed,count):
    if not (32<=size<=2048 and 1<=n<=12):raise ValueError("dataset_limits")
    if (size*size*3+8192)*n>64*1024*1024:raise ValueError("Android dataset budget")
    out.mkdir(parents=True,exist_ok=False)
    rng=random.Random(seed)
    images={}
    for i in range(n):
        im=Image.frombytes("RGB",(size,size),rng.randbytes(size*size*3))
        for j in range(4):
            im.putpixel(((2*(j%2)+1)*size//4,(2*(j//2)+1)*size//4),
                        (240,55,40) if j<=i%4 else (25,60,190))
        data=png(im)
        name=f"sample-{i:02}.png"
        (out/name).write_bytes(data)
        images[name]=dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
    dump(out/"dataset.json",dict(seed=seed,size=size,images=images))
    for load in ("low","high","burst"):
        table(out/(load+".csv"),schedule(count,load,list(images)))


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--size",type=int,default=512)
    cli.add_argument("--images",type=int,default=4)
    cli.add_argument("--count",type=int,default=24)
    cli.add_argument("--seed",type=int,default=13)
    a=cli.parse_args()
    generate(a.out,a.size,a.images,a.seed,a.count)
