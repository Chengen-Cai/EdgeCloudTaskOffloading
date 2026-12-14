"""In-process FastAPI requests and WS frames, explicitly no network sockets."""
import asyncio
import json
import time
import unittest
import httpx
from dataclasses import replace,asdict
from server.network import Network,create_app
from server.wire import headers,envelope,pack,dumps
from server.contracts import Config, uid
from tests.test_core import setup,link,put,PIC


class NoSockets(asyncio.SelectorEventLoop):
    # An in-process ASGI harness for hosts where even socketpair is unavailable.
    def _make_self_pipe(self): pass
    def _close_self_pipe(self): pass
    def _write_to_self(self): pass
    def _process_events(self,events): pass

    class Poll:
        def select(self,timeout):
            if timeout:
                time.sleep(min(.001,timeout))
            return []
        def close(self):pass

    def __init__(self):
        super().__init__(self.Poll())


class ASGI(unittest.TestCase):
    def test_http_and_ws(self):
        with asyncio.Runner(loop_factory=NoSockets) as runner:
            runner.run(self.scenario())

    async def scenario(self):
        token="fixture-local-only-13"
        rt=Network(Config("A","run",locked=False),{},["P","H"],token)
        p,_,_=setup()
        a=rt.node
        app=create_app(rt)
        self.assertNotIn("/dashboard",[r.path for r in create_app(rt,False).routes])
        conn=uid()
        incoming,outgoing=asyncio.Queue(),asyncio.Queue()
        path="/ws/node/P"
        ws=asyncio.create_task(app({"type":"websocket","scheme":"ws","path":path,
            "query_string":b"","headers":[(b"authorization",("Bearer "+token).encode())],
            "client":("in-process",1),"server":("in-process",2),"root_path":"","subprotocols":[]},
            incoming.get,outgoing.put))
        def send(msg):
            incoming.put_nowait({"type":"websocket.receive","text":dumps(msg)})
        async def recv():
            frame=await asyncio.wait_for(outgoing.get(),1)
            return json.loads(frame["text"])
        await incoming.put({"type":"websocket.connect"})
        self.assertEqual((await asyncio.wait_for(outgoing.get(),1))["type"],"websocket.accept")
        send(envelope(p.cfg,p.state.epoch,"hello",p.hello(conn)))
        reply=await recv()
        p.connect("A",reply["body"],conn)
        send(envelope(p.cfg,p.state.epoch,"probe",{"key":"ping"}))
        self.assertEqual((await recv())["type"],"probe_ack")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://in-process") as client:
            self.assertEqual((await client.get("/api/monitor/local")).status_code,401)
            client.headers["Authorization"]="Bearer "+token
            url="/api/control/config"
            self.assertEqual((await client.post(url,json={"policy":"B1"})).status_code,200)
            self.assertEqual((await client.post(url,json={"locked":True})).status_code,200)
            self.assertEqual((await client.post(url,json={"threshold":11})).status_code,409)
            t=put(p)
            g=a.transfers.reserve("P","S1",2,"pull",PIC.size,lambda k:5)
            self.assertEqual((await recv())["type"],"grant")
            p.transfers.on_grant("A",g)
            mime,raw=p.port.batches[-1][1]
            h=dict(headers(g,"run"),**{"Content-Type":mime})
            path="/api/offload/batch"
            bad=await client.post(path,headers={**h,"X-Epoch":"stale"},content=raw)
            self.assertEqual(bad.status_code,409)
            self.assertIn(g.grant_key,a.state.book)
            self.assertEqual((await client.post(path,headers=h,content=b"bad")).status_code,400)
            self.assertIn(g.grant_key,a.state.store.reserved)
            response=await client.post(path,headers=h,content=raw)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json(),(await recv())["body"])
            # Drop both responses and issue a query without acknowledging the first transfer.
            send(envelope(p.cfg,p.state.epoch,"query",{"grant_key":g.grant_key}))
            self.assertEqual((await recv())["body"],response.json())
            self.assertEqual((await client.post(path,headers=h,content=raw)).json(),response.json())
            self.assertEqual(len(a.inbound),1)
            data=(await client.get("/api/monitor/global")).json()[0]
            self.assertEqual(data["stages"]["S1"]["running"],1)
            self.assertEqual(data["memory"]["active_worker"],PIC.size)
            self.assertEqual(data["memory"]["inflight"],0)
            self.assertEqual(a.state.link("P").samples,1)
            self.assertEqual((await client.post(url,json={"emergency":True})).status_code,200)
            self.assertIn("emergency",a.state.invalid)
        await incoming.put({"type":"websocket.disconnect","code":1000})
        await asyncio.wait_for(ws,1)
        rt.close()

    def test_fixed_assist_GET(self):
        async def test():
            rt=Network(Config("A","run"),{},["H"],"a"*16)
            h,_,_=setup()
            h.cfg.node="H"
            h.cfg.assist=True
            a=rt.node
            link(a,h)
            put(a)
            g=h.transfers.reserve("A","S1",1,"assist",PIC.size,lambda k:3)
            a.transfers.on_grant("H",g,True)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(rt)),base_url="http://unit") as c:
                c.headers["Authorization"]="Bearer "+rt.token
                url="/api/offload/batch/"+g.grant_key
                hd=headers(g,"run",True)
                r=await c.get(url,headers=hd)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.content,(await c.get(url,headers=hd)).content)
                self.assertEqual((await c.get(url,headers={**hd,"X-Epoch":"old"})).status_code,404)
                self.assertEqual(len(a.transfers.sent),1)
            rt.close()
        with asyncio.Runner(loop_factory=NoSockets) as runner:
            runner.run(test())
