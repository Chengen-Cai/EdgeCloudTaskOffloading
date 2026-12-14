import json
import struct
import unittest
from dataclasses import replace, asdict
from experiments.local import Cluster, topology
from server.contracts import *
from server.controller import NodeController
from server.policy import PullPlanner, StageSnapshot, PhonePolicy
from server.state import StageQueue
from server.process import ASSETS,Processor
from server.wire import pack,unpack
from server.teammate import TeamDetector

RAW=(ASSETS/"tiles.png").read_bytes()
PIC=Payload.original(RAW)


class Port:
    def __init__(self):
        self.time=0
        self.messages=[]
        self.batches=[]
        self.workers=[]
        self.events=[]
    def now(self): return self.time
    def work(self,a,d): self.workers.append((a,d))
    def emit(self,k,**kw): self.events.append((k,kw))
    def send(self,p,m): self.messages.append(m)
    def upload(self,g,encoded): self.batches.append((g,encoded))
    def fetch(self,g): self.get=g


def link(a,b):
    conn=uid()
    a.connect(b.cfg.node,b.hello(conn),conn)
    b.connect(a.cfg.node,a.hello(conn),conn)


def setup():
    nodes=[NodeController(c,Port()) for c in topology("run")[0]]
    p,a,b=nodes
    link(p,a)
    link(a,b)
    return nodes


def put(node,i="T"):
    c=node.cfg
    t=Task(c.experiment_id,c.node,i,"S1",c.profile,node.now,(c.node,),path=(c.node,))
    node.state.submitted[t.key]=0
    node.enqueue(t,PIC,False)
    return t


def move(src,dst,stage="S1",count=1):
    g=dst.transfers.reserve(src.cfg.node,stage,count,"pull",20000,lambda k:1)
    src.transfers.on_grant(dst.cfg.node,g)
    _,data=src.port.batches[-1]
    parsed,batch=unpack(*data)
    receipt=dst.transfers.on_batch(src.cfg.node,parsed,batch)
    src.transfers.on_receipt(dst.cfg.node,receipt)
    return receipt.accepted_items[0]["transfer_key"]


def finish(n,s):
    a=n.state.queues[s].running
    out=Processor(replace(n.cfg,work_ms=(0,0,0))).process(a.task,n.state.store.get(a.task))
    n.on_work_done(s,a.attempt_id,out,elapsed=7)


class Planner(unittest.TestCase):
    def choose(self,policy="B2",qs=8,qr=0,rr=0,cap=4,theta=5,wr=0,rate=1,eligible=8,remaining=0,age=0):
        src=StageSnapshot(qs,eligible,0,40,remaining,10,0)
        dst=StageSnapshot(qr,0,rr,40,0,10,wr)
        return PullPlanner.choose(policy,src,dst,cap,theta,lambda k:5+rate*k,source_age=age)

    def test_AT02_B0_B1_six(self):
        self.assertEqual(self.choose("B0").count,0)
        for qs,qr,rr,cap,k in [(10,2,0,10,4),(10,2,2,10,3),(10,2,0,2,2),
                               (3,2,0,3,0),(2,5,0,2,0),(10,0,0,0,0)]:
            self.assertEqual(self.choose("B1",qs,qr,rr,cap).count,k)

    def test_AT02_B2_six_and_age(self):
        p=self.choose()
        self.assertEqual(p.costs,(80,70,60,50,49))
        self.assertEqual([r["Tr"] for r in p.candidates],[0,16,27,38,49])
        self.assertEqual([p.count,self.choose(theta=31).count,self.choose(wr=140).count,
            self.choose(rate=100).count,self.choose(cap=2).count,self.choose(eligible=0).count],[4,0,0,0,2,0])
        self.assertEqual(p.costs,self.choose(remaining=13,age=20).costs)
        self.assertEqual(self.choose(qs=3,rate=0,remaining=5,cap=2,theta=0).count,1)

    def test_N10_protect_visited_fifo(self):
        p,a,_=setup()
        for i in "1234": put(p,i)
        q=p.state.queues["S1"]
        self.assertEqual(q.eligible("P",0,90),[])
        self.assertEqual(q.eligible("A",90,90),[])
        x=q.claim_for("A",3,50,90)
        self.assertEqual([t.task_id for t in x],["4","3","2"])
        self.assertEqual(q.claim_for("B",3,50,90)[0].task_id,"1")
        self.assertIsNone(q.start(0,5))
        for i in "ba":put(p,i)
        self.assertEqual(q.start(0,10).task.task_id,"b")
        self.assertIsNone(q.start(1,10))

    def test_N11_mandatory_rotation_before_B0_and_free(self):
        p,a,b=setup()
        h=NodeController(replace(p.cfg,node="H"),Port())
        link(a,h)
        a.cfg.policy="B0"
        a.cfg.mandatory_limit=2
        a.state.queues["S3"].capacity=2
        for node in [p,h]:
            snap=node.state.snapshot("A",0)
            for stage in ("S1","S3"):
                snap["stages"][stage].update(waiting=8,eligible=8,oldest=100)
            a.status(node.cfg.node,snap)
        for expect in ["H","P","H"]:
            a.tick()
            self.assertEqual(len(a.state.book),1)
            g=next(iter(a.state.book.values())).grant
            self.assertEqual((g.stage,g.source,g.count),("S3",expect,2))
            a.transfers.expire(g.grant_key)
        self.assertEqual(a.state.store.available_bytes,a.cfg.budget)

    def test_ETA_reservations_and_budget(self):
        p,a,b=setup()
        a.state.store.budget=550
        q=a.state.queues["S1"]
        q.initial=10
        a.transfers.reserve("P","S1",3,"pull",100,lambda k:60)
        a.transfers.reserve("B","S1",4,"pull",100,lambda k:10)
        self.assertEqual(a.state.book.workload("S1",q,0),90)
        self.assertEqual(a.state.store.available_bytes,50)
        self.assertIsNone(a.transfers.reserve("P","S2",1,"pull",60,lambda k:1))
        a.state.check()


class Ownership(unittest.TestCase):
    def test_N06_revisit_reverse_hops_ACK(self):
        p,a,b=setup()
        t=put(p)
        # Hold the FIFO workers so that only the test task is waiting.
        for node in (a,b):
            put(node,"hold")
            node.drain("S1")
        x1=move(p,a)
        x2=move(a,b)
        self.assertEqual(a.state.store.usage()["used"],0)
        self.assertFalse(b.state.queues["S1"].eligible("A",0,100))
        for node in (b,a):
            n=node.state.queues["S1"].running
            node.on_work_done("S1",n.attempt_id,error="test_blocker")
        # Park S2 so B can advance and A can claim the new stage.
        aux=Task("run","B","delay","S2",b.cfg.profile,0,("B",),path=("B",))
        b.state.submitted[aux.key]=0
        b.enqueue(aux,Processor(replace(p.cfg,work_ms=(0,0,0))).process(t,PIC))
        finish(b,"S1")
        x3=move(b,a,"S2")
        b.on_work_done("S2",b.state.queues["S2"].running.attempt_id,error="test_blocker")
        finish(a,"S2")
        finish(a,"S3")
        self.assertEqual(len({x1,x2,x3}),3)
        for src,dst,x in [(a,b,x3),(b,a,x2),(a,p,x1)]:
            res=src.router.pending[x][2]
            self.assertEqual(res["transfer_key"],x)
            dst.router.on_result(src.cfg.node,res)
            dst.router.on_result(src.cfg.node,res)
            self.assertEqual(sum(m["type"]=="result_ack" and m["body"]["transfer_key"]==x
                                 for m in dst.port.messages),2)
            src.router.on_ack(dst.cfg.node,x)
        self.assertEqual(p.state.committed[t.key]["execution_summary"]["path"],["P","A","B","A"])
        for node in (p,a,b):
            self.assertFalse(node.busy())
            self.assertEqual(node.state.store.available_bytes,node.cfg.budget)

    def test_N12_partial_batch_replay_wrong_epoch_then_verified(self):
        p,a,_=setup()
        for i in "ab":put(p,i)
        g=a.transfers.reserve("P","S1",4,"pull",PIC.size,lambda k:5)
        p.transfers.on_grant("A",g)
        p.transfers.on_grant("A",g)
        self.assertEqual(len(p.port.batches),1)
        _,rows=unpack(*p.port.batches[0][1])
        with self.assertRaises(ValueError):
            a.transfers.on_batch("P",replace(g,source_epoch="wrong"),rows)
        self.assertIn(g.grant_key,a.state.book)
        rows[1][1]["profile"]={}
        r=a.transfers.on_batch("P",g,rows)
        self.assertEqual((len(r.accepted_items),len(r.rejected_items)),(1,1))
        self.assertIs(r,a.transfers.on_batch("P",g,rows))
        self.assertEqual(len(a.port.workers),1)
        self.assertFalse(a.state.book)
        self.assertFalse(a.state.store.reserved)
        p.transfers.on_receipt("A",r)
        self.assertEqual(len(p.port.workers),1)

    def test_AT08_lost_receipts_query_result_before_receipt(self):
        p,a,_=setup()
        t=put(p)
        g=a.transfers.reserve("P","S1",1,"pull",PIC.size,lambda k:1)
        p.transfers.on_grant("A",g)
        r=a.transfers.on_batch("P",g,unpack(*p.port.batches[0][1])[1])
        p.port.time=500
        p.maintain()
        self.assertEqual(p.port.messages[-1]["type"],"query")
        a.transfers.query("P",g.grant_key)
        self.assertEqual(a.port.messages[-1]["body"],asdict(r))
        x=r.accepted_items[0]["transfer_key"]
        a.on_work_done("S1",a.state.queues["S1"].running.attempt_id,[])
        result=a.router.pending[x][2]
        p.router.on_result("A",result)
        p.transfers.on_receipt("A",r)
        p.router.on_result("A",result)
        self.assertEqual(p.transfers.terminal[x][0],"returned")
        self.assertEqual(len(p.state.committed),1)
        self.assertFalse(p.state.store.data)
        a.router.on_ack("P",x)
        self.assertFalse(a.busy())

    def test_AT08_expired_unknown_no_rerun(self):
        p,a,_=setup()
        t=put(p)
        g=a.transfers.reserve("P","S1",2,"pull",PIC.size,lambda k:1)
        p.transfers.on_grant("A",g)
        a.port.time=g.ttl_ms
        a.maintain()
        self.assertEqual(a.transfers.on_batch("P",g,unpack(*p.port.batches[0][1])[1]).verdict,"expired")
        self.assertFalse(a.state.store.reserved)
        for i in range(8):
            p.port.time+=15000
            p.maintain()
        self.assertEqual(p.state.committed[t.key]["status"],"UNKNOWN")
        self.assertFalse(p.busy())
        self.assertFalse(p.port.workers)

    def test_AT08_physical_timeout_and_stale_callbacks(self):
        p,_,_=setup()
        p.submit("t1",RAW)
        p.submit("t2",RAW)
        q=p.state.queues["S1"]
        running=q.running
        p.port.time=running.deadline
        p.maintain()
        self.assertIs(q.running,running)
        self.assertEqual(len(p.port.workers),1)
        self.assertEqual(p.state.store.usage()["active_worker"],PIC.size)
        p.on_work_done("S1",running.attempt_id,[])
        self.assertEqual(q.running.task.task_id,"t2")
        p.on_work_done("S1",running.attempt_id,[])
        self.assertEqual(len(q.samples),0)
        p.on_work_done("S1",q.running.attempt_id,[])
        self.assertFalse(p.busy())
        self.assertFalse(p.state.store.data)

    def test_AT08_full_next_and_epoch(self):
        p,a,_=setup()
        p.submit("t1",RAW)
        p.state.queues["S2"].capacity=0
        finish(p,"S1")
        self.assertEqual(next(iter(p.state.committed.values()))["error"],"next_stage_capacity")
        self.assertFalse(p.state.store.data)
        old=a.state.sessions["P"]["ws_conn_id"]
        link(p,a)
        a.disconnect("P",old)
        self.assertTrue(a.state.sessions["P"]["connected"])
        a.status("P",p.state.snapshot("A",0))
        prev=p.state.snapshot("A",0)
        prev["sequence"]=0
        a.status("P",prev)
        self.assertEqual(a.state.neighbors["P"][0]["sequence"],1)

    def test_N07_fixed_GET_and_offer_binding(self):
        p,a,b=setup()
        p.cfg.assist=True
        for i in "0123":put(a,i)
        a.offer_help("P",p.state.snapshot("A",0),0)
        offer=Offer(**a.port.messages[-1]["body"])
        self.assertEqual(PhonePolicy.choose_assist(p.cfg,"B",offer,40,False),0)
        p.on_offer("A",offer)
        reply=p.port.messages[-1]
        g=Grant(**reply["body"]["grant"])
        conn=a.state.sessions["P"]["ws_conn_id"]
        a.receive("P",dict(reply,body=dict(reply["body"],offer_id="old")),conn)
        self.assertIn(("P","S1"),a.offers)
        a.receive("P",reply,conn)
        self.assertNotIn(("P","S1"),a.offers)
        key=g.grant_key
        getter=lambda:a.transfers.download("P",p.state.epoch,key)
        self.assertEqual(getter(),getter())
        r=p.transfers.on_batch("A",*unpack(*getter()))
        p.transfers.query("A",key)
        self.assertEqual(p.port.messages[-1]["body"],asdict(r))
        a.transfers.on_receipt("P",r)
        self.assertFalse(a.transfers.fixed)


class Process(unittest.TestCase):
    def test_P01_to_P09_and_contract_rejections(self):
        data=json.loads((ASSETS/"fixture.json").read_text())
        for s,d in data["stages"].items():
            g,batch=unpack(d["mime"],(ASSETS/(s+".multipart")).read_bytes())
            x,m,p=batch[0]
            task=Task.receive(m,"P","ep","A",x,8000)
            self.assertEqual(task.age(8003),15)
            self.assertNotIn("entered",m)
            p.validate(task.prefix)
            with self.assertRaises(Exception):replace(p,parts=(b"bad",)).validate(task.prefix)
            if s=="S3":
                bad=struct.pack("<512f",*([float("nan")]*512))
                with self.assertRaises(ValueError):replace(p,parts=(bad,bad)).validate(task.prefix)
                self.assertEqual(p.parts[0],(ASSETS/"vector.f32le").read_bytes())
        for mode in ("Simulation","Reference"):
            c=Config("P","run",mode=mode,work_ms=(0,0,0),sim_faces=2)
            t=Task("run","P","test","S1",c.profile,0,("P",))
            proc=Processor(c)
            crops=proc.process(t,PIC)
            self.assertEqual(len(crops.faces),2)
            emb=proc.process(t.advance("S2","P",1),crops)
            self.assertTrue(all(len(p)==2048 for p in emb.parts))
            hits=proc.process(t.advance("S3","A",2),emb)
            self.assertEqual([f["face_id"] for f in hits],["P:test#f0","P:test#f1"])
            self.assertEqual(len(hits[0]["hits"]),5)
            if mode=="Reference":
                self.assertNotEqual(*emb.parts)
                self.assertEqual(emb.parts[0],(ASSETS/"vector.f32le").read_bytes())
                self.assertEqual(proc.process(t,Payload.original((ASSETS/"zero.png").read_bytes())),[])
        with self.assertRaises(ValueError): Config("P","run",mode="Real")
        with self.assertRaises(ValueError): proc.process(replace(t,profile={}),PIC)

    def test_P10_replace_process_and_search_partial(self):
        c=Config("P","run",work_ms=(0,0,0),sim_faces=2)
        t=Task("run","P","t","S1",c.profile,0,("P",))
        class Replace:
            def process(self,t,p):return Payload("S2",p.width,p.height,(),())
        class Search:
            def search(self,embeddings,top_k):return {"P:t#f0":[dict(id="swap",score=1)]}
        self.assertEqual(Processor(c,overrides={"S1":Replace()}).process(t,PIC),[])
        proc=Processor(c,Search())
        p=proc.process(t,PIC)
        p=proc.process(t.advance("S2","P",0),p)
        rows=proc.process(t.advance("S3","A",0),p)
        self.assertEqual(outcome(rows),"PARTIAL")
        self.assertEqual(rows[0]["hits"][0]["id"],"swap")
        self.assertEqual(outcome([rows[1]]),"FAILED")
        self.assertEqual(outcome([]),"SUCCESS")

    def test_team_adapter_signature_and_BGR(self):
        from types import SimpleNamespace as NS
        rec=[]
        class Det:
            def detect(self,im,score_thresh,iou_thresh):
                rec.append((score_thresh,iou_thresh))
                return [NS(box=[0,0,100,100],landmarks=[[45,50]]*5,score=.9)]
        def align(img,lm,denoise_background):
            rec.append(denoise_background)
            return "BGR"
        det=TeamDetector(lambda _:NS(shape=(120,150,3)),Det(),align,lambda _: (ASSETS/"crop.png").read_bytes())
        t=Task("run","P","team","S1",{"denoise":True},0,("P",))
        out=det.process(t,PIC)
        out.validate(t.prefix)
        self.assertEqual(rec,[(.4,.4),True])

    def test_N01_N02_N03_N04_N05_N07_N08_N09_threaded(self):
        for policy in ("B0","B1","B2"):
            with Cluster(*topology("e2e",policy,2,helper=True)) as c:
                p=c.nodes["P"]
                for i in range(20):
                    self.assertTrue(p.submit(str(i),PIC))
                self.assertTrue(c.drain())
                self.assertEqual(len(p.state.committed),20)
                paths=[r["execution_summary"]["path"] for r in p.state.committed.values()]
                self.assertTrue(all(r["status"]=="SUCCESS" for r in p.state.committed.values()))
                if policy=="B0":
                    self.assertTrue(all(path==["P","A"] for path in paths))
                else:
                    self.assertTrue(any("B" in path for path in paths))
                    self.assertTrue(any("H" in path for path in paths))
                for rt in c.ports.values():
                    self.assertFalse(rt.node.busy())
                    self.assertEqual(sum(rt.node.state.store.usage().values()),0)
                    occupied=set()
                    for e in rt.events.recent:
                        if e["type"]=="WORK_START":
                            self.assertNotIn(e["stage"],occupied)
                            occupied.add(e["stage"])
                            if rt.cfg.role=="phone":
                                self.assertNotEqual(e["stage"],"S3")
                        elif e["type"]=="WORK_END":
                            occupied.remove(e["stage"])
                    self.assertFalse(occupied)
        with Cluster(*topology("zero","B0",1,"Reference")) as c:
            n=c.nodes["P"]
            n.submit("none",(ASSETS/"zero.png").read_bytes())
            self.assertTrue(c.drain())
            result=next(iter(n.state.committed.values()))
            self.assertEqual((result["status"],result["faces"]),("SUCCESS",[]))
            self.assertEqual(len(result["execution_summary"]["steps"]),1)
