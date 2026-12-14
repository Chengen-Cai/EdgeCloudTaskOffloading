"""Optional adapter for 手機人臉辨識POC_src. Never loaded by Simulation/Reference.
Use with the team's complete src package on PYTHONPATH, outside the M0 experiment.
"""
from dataclasses import replace
from .contracts import FaceMetadata, Payload, MAX_FACES, check
from .process import S2Process


class TeamDetector:
    def __init__(self, load_image_bgr, detector, align_crop, encode_png):
        self.load, self.detector = load_image_bgr, detector
        self.align, self.encode = align_crop, encode_png

    def process(self,t,p):
        image = self.load(p.parts[0])
        h,w = image.shape[:2]
        dets = self.detector.detect(image,score_thresh=.4,iou_thresh=.4)
        check(len(dets)<=MAX_FACES, "too_many_faces")
        meta,images = [],[]
        for i,d in enumerate(dets):
            clamp = lambda v,limit: max(0.,min(float(limit),float(v)))
            box = [clamp(x,limit) for x,limit in zip(d.box,[w,h,w,h])]
            landmarks = [[clamp(a,w),clamp(b,h)] for a,b in d.landmarks]
            f = FaceMetadata(f"{t.prefix}#f{i}",i,box,float(d.score),landmarks)
            f.validate(t.prefix,i,w,h)
            try:
                images.append(self.encode(self.align(image,d.landmarks,denoise_background=t.profile["denoise"])))
            except Exception:
                f = replace(f,error="align")
                images.append(b"")
            meta.append(f)
        return Payload("S2",w,h,tuple(meta),tuple(images))


class TeamRecognizer(S2Process):
    def __init__(self,recognizer):
        self.recognizer=recognizer

    def embed(self,im):
        import numpy as np
        bgr=np.asarray(im)[:,:,::-1].copy()
        vec,_ms=self.recognizer.extract(bgr)
        check(vec.shape==(512,) and np.isfinite(vec).all())
        return vec.astype("<f4").tobytes()


def load_team_stages(model_id="arcface_r50"):
    import cv2
    from src.config import DETECTOR_MODEL_PATH
    from src.core.image_utils import load_image_bgr
    from src.core.detector import ScrfdDetector
    from src.core.aligner import align_crop
    from src.core.recognizer import FaceRecognizer
    detector=ScrfdDetector()
    check(detector.model_path==DETECTOR_MODEL_PATH,"unexpected_detector_fallback")
    recognizer=FaceRecognizer(model_id)
    def encode_png(bgr):
        check(bgr.shape==(112,112,3))
        ok,buf=cv2.imencode(".png",bgr)
        check(ok)
        return buf.tobytes()
    profile=dict(detector_id=detector.model_path.stem,model_id=model_id,exif_policy="transpose",
        color_order="RGB" if recognizer.cfg["swap_rb"] else "BGR",align_ver="team-umeyama112",
        denoise=True,mask_policy="team-background",top_k=5,collection_ver=recognizer.cfg["collection_name"])
    return profile,{"S1":TeamDetector(load_image_bgr,detector,align_crop,encode_png),
                    "S2":TeamRecognizer(recognizer)}


class TeamSearch:
    """Opt-in Real integration only. Never creates or recreates a collection."""
    def __init__(self,manager,model_id):
        self.manager,self.model_id=manager,model_id

    def search(self,embeddings,top_k):
        import numpy as np
        return {face:[{"id":str(row["id"]),"score":float(row["score"])}
                      for row in self.manager.search(model_id=self.model_id,
                          embedding=np.frombuffer(data,dtype="<f4"),top_k=top_k)]
                for face,data in embeddings.items()}
