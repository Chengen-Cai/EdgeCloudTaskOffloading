"""Create only a fresh m0_smoke_ collection. Verify again after restart. No drop."""
import argparse
import re
from pymilvus import Collection, CollectionSchema, FieldSchema, DataType, connections, utility


def smoke(node,tag,verify):
    name="m0_smoke_"+node.lower()+"_"+tag
    alias="m0_"+node
    connections.connect(alias=alias,host="127.0.0.1",port=str(19531+"ABC".index(node)),timeout=10)
    try:
        exists=utility.has_collection(name,using=alias,timeout=10)
        if verify:
            if not exists:raise RuntimeError("volume_data_missing")
            col=Collection(name,using=alias)
        else:
            if exists:raise RuntimeError("already_exists_use_verify")
            schema=CollectionSchema([FieldSchema("id",DataType.INT64,is_primary=True),
                                     FieldSchema("vector",DataType.FLOAT_VECTOR,dim=512)])
            col=Collection(name,schema,using=alias)
            col.create_index("vector",{"metric_type":"COSINE","index_type":"HNSW",
                             "params":{"M":16,"efConstruction":200}},timeout=60)
            col.insert([[13,14],[[1.,0.]+[0.]*510,[0.,1.]+[0.]*510]],timeout=10)
            col.flush(timeout=30)
        col.load(timeout=60)
        matches=col.search([[1.,0.]+[0.]*510],"vector",{"metric_type":"COSINE","params":{"ef":64}},
                           limit=1,timeout=15)
        assert matches[0][0].id==13
        print(node,name,"restart-verify" if verify else "create","top1=13 PASS")
    finally:
        connections.disconnect(alias)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("tag",type=str)
    p.add_argument("--servers",type=int,default=2,choices=[1,2,3])
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if not re.fullmatch("[a-z0-9_]{1,32}",a.tag):p.error("invalid smoke tag")
    for node in "ABC"[:a.servers]:smoke(node,a.tag,a.verify)
