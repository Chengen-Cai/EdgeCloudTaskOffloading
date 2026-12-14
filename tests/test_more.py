from dataclasses import replace
from pathlib import Path
import json
import tempfile
from unittest import TestCase
from zipfile import ZipFile
from experiments.collect import collect
from experiments.dataset import generate
from server.contracts import *
from server.policy import Link,StageSnapshot,PullPlanner
from server.runtime import Runtime
from server.wire import pack,unpack
from tests.test_core import setup,put,PIC,finish,link,Port,NodeController


class Boundaries(TestCase):
    def test_malformed_binary_and_budget(self):
        p,a,b=setup()
        t=put(p)
        g=a.transfers.reserve("P","S1",1,"pull",PIC.size,lambda k:2)
        p.transfers.on_grant("A",g)
        typ,raw=p.port.batches[0][1]
        for broken in (raw[:-30],raw.replace(b'"size":716',b'"size":715'),raw.replace(b'name="p0"',b'name="manifest"')):
            with self.assertRaises(Exception):unpack(typ,broken)
        with self.assertRaises(ValueError):unpack(typ,raw,limit=PIC.size-1)
        a.state.store.uploading(g.grant_key)
        a.transfers.expire(g.grant_key)
        self.assertEqual(a.state.store.available_bytes,a.cfg.budget-PIC.size)
        a.state.store.abort_upload(g.grant_key,False)
        self.assertEqual(a.state.store.available_bytes,a.cfg.budget)

    def test_restart_epoch_and_hello_isolation(self):
        p,a,b=setup()
        put(p)
        g=a.transfers.reserve("P","S1",1,"pull",PIC.size,lambda k:1)
        p.transfers.on_grant("A",g)
        old=p.state.epoch
        fresh=NodeController(p.cfg,Port())
        h=fresh.hello("new")
        with self.assertRaises(ValueError):a.connect("P",dict(h,profile={}),"new")
        self.assertEqual(a.state.sessions["P"]["epoch"],old)
        self.assertIn(g.grant_key,a.state.book)
        link(fresh,a)
        new=a.transfers.reserve("P","S1",1,"pull",PIC.size,lambda k:1)
        with self.assertRaises(ValueError):a.transfers.on_batch("P",*unpack(*p.port.batches[0][1]))
        with self.assertRaises(ValueError):link(p,a)
        self.assertIn(new.grant_key,a.state.book)
        a.transfers.expire(new.grant_key)
        self.assertEqual(a.state.store.available_bytes,a.cfg.budget)

    def test_same_task_id_different_origin_and_log_isolation(self):
        p,a,b=setup()
        t=put(a,"same")
        other=replace(t,origin="P",visited=("P","A"),path=("P","A"))
        a.enqueue(other,PIC,False)
        self.assertEqual(len(a.state.queues["S1"].waiting),2)
        self.assertEqual(len(a.state.store.data),2)
        self.assertNotEqual(t.payload_key,other.payload_key)

    def test_link_direction_and_deadline(self):
        p,a,b=setup()
        a.state.link("P").observe(2048,16,1)
        self.assertEqual(a.state.link("P").bw_bpms,128)
        self.assertNotEqual(p.state.link("A").bw_bpms,128)
        self.assertEqual(a.state.link("P").delay(2048,2),38)
        s=StageSnapshot(20,20,0,20,0,30,0,avg_bytes=2048,max_bytes=2048)
        d=StageSnapshot(0,0,0,20,0,30,0)
        a.cfg.ttl_ms=38
        self.assertEqual(a.plan(s,d,0,a.state.link("P"),99999)[0].count,1)
        self.assertEqual(a.plan(s,d,0,a.state.link("P"),100)[0].count,0)

    def test_oldest_then_rotation(self):
        p,a,b=setup()
        h=NodeController(replace(p.cfg,node="H"),Port());link(h,a)
        a.cfg.policy="B0";a.state.queues["S3"].capacity=1
        for src,ms in [(p,50),(h,5)]:
            status=src.state.snapshot("A",0)
            status["stages"]["S3"].update(eligible=1,waiting=1,oldest=ms)
            a.status(src.cfg.node,status)
        a.tick()
        self.assertEqual(next(iter(a.state.book.values())).grant.source,"P")

    def test_nonblocking_shutdown_and_caps(self):
        p,a,b=setup()
        p.cfg.terminal_limit=1
        p.submit("first",PIC)
        p.maintain()
        self.assertIn("replay_limit",p.state.invalid)
        with self.assertRaises(ValueError):p.submit("new",PIC)
        p.on_work_done("S1",p.state.queues["S1"].running.attempt_id,[])
        self.assertFalse(p.busy())

    def test_dataset_and_phone_export_collector(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            generate(root/"set",64,2,13,4)
            self.assertEqual(len(list((root/"set").glob("*.png"))),2)
            cfg=dict(node="P",source=True,experiment_id="demo",mode="Simulation")
            events=[dict(node="P",epoch="one",mono_ms=2,event_id=1,type="TASK_SUBMIT",task_id="t",experiment_id="demo"),
                    dict(node="P",epoch="one",mono_ms=8,event_id=2,type="TASK_COMPLETE",task_id="t",status="SUCCESS",experiment_id="demo")]
            with ZipFile(root/"export.zip","w") as z:
                z.writestr("config.json",json.dumps(cfg))
                z.writestr("P.jsonl","\n".join(map(json.dumps,events)))
                z.writestr("workload.csv","task_id,image_id,submit_at_ms\nt,tiles.png,0\n")
                z.writestr("window.json",'{"t0":1,"t1":2,"t2":10}')
            (root/"A.jsonl").write_text(json.dumps(dict(node="A",epoch="two",event_id=1,type="NODE_START",
                experiment_id="demo",config=dict(cfg,node="A",policy="B1",locked=True))),"utf8")
            s=collect(root/"export.zip",["A"],root/"out",local=root)
            self.assertTrue(s["valid"])
            self.assertEqual(s["p95_ms"],6)
