import unittest
from pathlib import Path
import tempfile
import json
from deploy.compose import build
from experiments.analyze import table,dump,analyze


class Experimental(unittest.TestCase):
    def test_topology_isolated(self):
        for n in [1,2,3]:
            cfg=build(n,db=True)
            self.assertEqual(len(cfg["services"]),4*n)
            self.assertEqual(len(cfg["volumes"]),4*n)
            for key in "ABC"[:n]:
                env=cfg["services"]["node-"+key.lower()]["environment"]
                self.assertEqual(len(json.loads(env["M0_PEERS"])),n-1 if key=="A" else 1)
                if key!="A":self.assertEqual(set(json.loads(env["M0_PEERS"])),{"A"})
        self.assertIn("C",json.loads(build(3,True)["services"]["node-b"]["environment"]["M0_PEERS"]))

    def test_AT08_corrupt_mixed_logs(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/"nodes").mkdir()
            dump(root/"config.json",dict(experiment_id="r",nodes=["P"],mode="Simulation"))
            dump(root/"window.json",dict(t0=0,t1=20,t2=25,log_loss=True))
            table(root/"workload.csv",[dict(task_id="T",image_id="a",submit_at_ms=0)])
            data=dict(experiment_id="r",epoch="e",node="P",type="NODE_START",event_id=3,config=dict(mode="Reference"))
            (root/"nodes/P.jsonl").write_text(json.dumps(data)+"\n{broken","utf8")
            result=analyze(root)
            self.assertFalse(result["valid"])
            self.assertEqual(set(result["invalid"]),{"source_log_loss","log_gap","config_mix","corrupt_event"})
