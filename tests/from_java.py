from pathlib import Path
from server.wire import unpack
from server.process import ASSETS,read_image

folder=Path("android/build/jvm")
sizes=[]
for s in ("S1","S2","S3"):
    g,batch=unpack((folder/(s+".mime")).read_text(),(folder/(s+".fromJava")).read_bytes())
    x,m,p=batch[0]
    p.validate("P:test")
    if s=="S2":assert read_image(p.parts[0],True).tobytes()==(ASSETS/"crop.rgb").read_bytes()
    if s=="S3":assert p.parts[0]==(ASSETS/"vector.f32le").read_bytes()
    sizes.append(p.size)
print("PASS JVM -> Python multipart S1/S2/S3 sizes",sizes)
