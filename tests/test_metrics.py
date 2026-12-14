import unittest
from experiments.analyze import summarize


def fixture():
    work=[dict(task_id=str(i)) for i in range(12)]
    events=[]
    for i,status in enumerate(["SUCCESS"]*6+["PARTIAL","FAILED","REJECTED","UNKNOWN",None]):
        e=dict(node="P",origin="P",task_id=str(i))
        events.append(dict(e,type="TASK_SUBMIT",mono_ms=100))
        if status:
            events.append(dict(e,type="TASK_COMPLETE",mono_ms=100+10*(i+1),status=status))
    events.append(dict(e,type="TASK_COMPLETE",mono_ms=4100,status="SUCCESS"))
    events.append(dict(e,node="A",type="TASK_COMPLETE",mono_ms=110,status="SUCCESS"))
    return summarize(work,events,0,1500,4000)[0]


class Metrics(unittest.TestCase):
    def test_AT06_fixture(self):
        data=fixture()
        expected=dict(planned=12,success=6,partial=1,failed=1,rejected=1,unfinished=2,not_submitted=1,
                      success_rate=.5,throughput_s=1.5,mean_ms=35,p50_ms=35,p95_ms=57.5,truncated=True)
        for k,v in expected.items():self.assertEqual(data[k],v)
        self.assertIsNone(summarize([{"task_id":"T"}],[],0,1,2)[0]["p95_ms"])
