"""One FastAPI worker. HTTP and WS handlers marshal back onto this same asyncio loop."""
import asyncio
import hmac
import json
import os
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, Response

from .contracts import Config, MAX_META, Receipt, check, ident, uid
from .runtime import Runtime, mono
from .wire import envelope, headers, dumps

CONTROL_LIMIT = 262144
BATCH_PATH = "/api/offload/batch"
ROOT = Path(__file__).resolve().parent


def secret():
    token = os.environ.get("M0_TOKEN","")
    check(len(token)>=16 and token.isascii() and not any(c.isspace() for c in token),"set M0_TOKEN (16+ ASCII)")
    return token


def auth(h,token):
    value=h.get("authorization","")
    if not value.isascii() or not hmac.compare_digest(value,"Bearer "+token):
        raise HTTPException(401,"unauthorized")


def validate_headers(h,g,run,download=False):
    check(all(h.get(k)==v for k,v in headers(g,run,download).items()),"bad_headers")


def hello_check(msg,peer,role,run):
    b = msg["body"]
    check(msg["type"]=="hello" and msg["version"]==1 and msg["sender"]==peer
          and msg["sender_epoch"]==b["epoch"] and msg["experiment_id"]==run and b["role"]==role)
    return b


async def bounded(stream,limit):
    parts = bytearray()
    async for chunk in stream:
        check(len(parts)+len(chunk)<=limit+MAX_META+131072,"too_large")
        parts.extend(chunk)
    return bytes(parts)


class Network(Runtime):
    def __init__(self,cfg,peers,phones,token,directory=None,observers=None):
        super().__init__(cfg,directory)
        check(not set(peers).intersection(phones) and cfg.node not in set(peers)|set(phones))
        for p,url in {**peers,**(observers or {})}.items():
            ident(p)
            u=urlsplit(url)
            check(u.scheme in ("http","https") and u.hostname and not u.username and not u.password
                  and not u.query and not u.fragment and not u.path)
        self.peers,self.phones,self.observers = peers,set(phones),observers or peers
        self.token=token
        self.channels={}
        self.jobs=set()
        self.stopping=False
        self.uploads=0

    def spawn(self,coro):
        job=asyncio.create_task(coro)
        self.jobs.add(job)
        def finish(f):
            self.jobs.discard(f)
            if not f.cancelled() and f.exception():
                self.emit("IO_FAIL",reason=type(f.exception()).__name__)
        job.add_done_callback(finish)
        return job

    async def start(self):
        self.client=aiohttp.ClientSession(headers={"Authorization":"Bearer "+self.token},
                timeout=aiohttp.ClientTimeout(total=10),auto_decompress=False)
        self.spawn(self.timer())
        for p in self.peers:
            if self.cfg.role=="phone" or self.cfg.node<p:
                self.spawn(self.dial(p))

    async def stop(self):
        self.stopping=True
        for j in list(self.jobs):
            j.cancel()
        await asyncio.gather(*list(self.jobs),return_exceptions=True)
        await self.client.close()
        self.close()

    async def timer(self):
        while not self.stopping:
            try:
                self.pulse()
            except Exception as exc:
                self.node.state.invalid.add("runtime")
                self.emit("RUNTIME_ERROR",reason=type(exc).__name__)
            await asyncio.sleep(.005)

    def send(self,p,msg):
        channel=self.channels.get(p)
        if channel:
            try:
                channel[1].put_nowait((mono(),msg))
            except asyncio.QueueFull:
                self.node.state.invalid.add("control_overflow")
                self.emit("CONTROL_OVERFLOW",peer=p)

    async def stream(self,p,conn,hello,write,read,close):
        n=self.node
        n.connect(p,hello,conn)
        prior=self.channels.get(p)
        queue=asyncio.Queue(256)
        self.channels[p]=(conn,queue)
        if prior:
            prior[1].put_nowait(None) if not prior[1].full() else None
        async def writer():
            while True:
                item=await queue.get()
                if item is None or self.channels.get(p,(None,))[0]!=conn:
                    break
                when,m=item
                if m["type"]=="status":
                    m["body"]["age_ms"]+=mono()-when
                await asyncio.wait_for(write(dumps(m)),5)
        async def reader():
            while self.channels.get(p,(None,))[0]==conn:
                raw=await read()
                check(len(raw)<=CONTROL_LIMIT)
                n.receive(p,json.loads(raw),conn)
        tasks=[asyncio.create_task(writer()),asyncio.create_task(reader())]
        try:
            await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            if self.channels.get(p,(None,))[0]==conn:
                del self.channels[p]
            n.disconnect(p,conn)
            with suppress(Exception):
                await close()

    def greeting(self,conn):
        return dumps(envelope(self.cfg,self.node.state.epoch,"hello",self.node.hello(conn)))

    async def dial(self,p):
        url=self.peers[p].replace("http","ws",1)+"/ws/node/"+self.cfg.node
        attempt=0
        while not self.stopping:
            try:
                async with self.client.ws_connect(url,heartbeat=10,max_msg_size=CONTROL_LIMIT) as ws:
                    conn=uid()
                    await ws.send_str(self.greeting(conn))
                    msg=await asyncio.wait_for(ws.receive_json(),5)
                    h=hello_check(msg,p,"server",self.cfg.experiment_id)
                    attempt=0
                    await self.stream(p,conn,h,ws.send_str,ws.receive_str,ws.close)
            except Exception as exc:
                self.emit("CONNECT_FAIL",peer=p,reason=type(exc).__name__)
            await asyncio.sleep((.5,1,2,5)[min(attempt,3)])
            attempt+=1

    def upload(self,g,encoded):
        self.spawn(self.post(g,encoded))

    async def post(self,g,encoded):
        mime,data=encoded
        start=mono()
        try:
            async with self.client.post(self.peers[g.receiver]+BATCH_PATH,data=data,
                    headers={**headers(g,self.cfg.experiment_id),"Content-Type":mime},allow_redirects=False) as r:
                r.raise_for_status()
                receipt=Receipt(**await r.json())
                check(g.grant_key==receipt.grant_key)
                self.node.transfers.on_receipt(g.receiver,receipt)
                self.emit("HTTP_POST",peer=g.receiver,grant=g.grant_key,elapsed_ms=mono()-start)
        except Exception as exc:
            self.emit("HTTP_UNCONFIRMED",peer=g.receiver,grant=g.grant_key,reason=type(exc).__name__)

    def fetch(self,g):
        if g.grant_key in self.node.state.store.reserved:
            self.node.state.store.uploading(g.grant_key)
            self.spawn(self.get(g))

    async def get(self,g):
        state,key=self.node.state,g.grant_key
        try:
            start=mono()
            async with self.client.get(self.peers[g.source]+BATCH_PATH+"/"+key,
                    headers=headers(g,self.cfg.experiment_id,True),allow_redirects=False) as r:
                r.raise_for_status()
                raw=await bounded(r.content.iter_chunked(65536),g.max_bytes)
                self.ingest(g.source,g,(r.headers["Content-Type"],raw),mono()-start)
        finally:
            state.store.abort_upload(key,key in state.book)

    async def global_view(self):
        async def load(p,url):
            try:
                async with self.client.get(url+"/api/monitor/local",timeout=2,allow_redirects=False) as r:
                    r.raise_for_status()
                    data=await r.json()
                    check(data["node"]==p and data["run"]==self.cfg.experiment_id)
                    return data
            except Exception:
                return dict(node=p,offline=True)
        return [self.monitor(),*await asyncio.gather(*(load(p,u) for p,u in self.observers.items()
                                                      if p!=self.cfg.node))]


def create_app(rt,ui=True):
    @asynccontextmanager
    async def life(app):
        await rt.start()
        try:
            yield
        finally:
            await rt.stop()
    app=FastAPI(lifespan=life,docs_url=None,redoc_url=None,openapi_url=None)

    @app.middleware("http")
    async def guard(req,call_next):
        if req.url.path.startswith("/api/"):
            try:
                auth(req.headers,rt.token)
            except HTTPException:
                return Response(status_code=401)
        res=await call_next(req)
        res.headers["Cache-Control"]="no-store"
        res.headers["X-Content-Type-Options"]="nosniff"
        return res

    @app.get("/health")
    async def health():
        return {"ready":not rt.stopping and not rt.node.state.stopped}

    @app.websocket("/ws/node/{peer}")
    async def control(ws:WebSocket,peer:str):
        try:
            auth(ws.headers,rt.token)
            check(peer in rt.phones or (peer in rt.peers and peer<rt.cfg.node))
            await ws.accept()
            msg=await asyncio.wait_for(ws.receive_json(),5)
            h=hello_check(msg,peer,"phone" if peer in rt.phones else "server",rt.cfg.experiment_id)
            conn=ident(h["ws_conn_id"])
            # A verified session is installed before the peer can submit HTTP data.
            check(h["profile"]==rt.cfg.profile and h["processing_mode"]==rt.cfg.mode)
            await ws.send_text(rt.greeting(conn))
            await rt.stream(peer,conn,h,ws.send_text,ws.receive_text,ws.close)
        except Exception as exc:
            rt.emit("WS_CLOSED",reason=type(exc).__name__)
            with suppress(Exception):
                await ws.close(code=1008)

    @app.post(BATCH_PATH)
    async def receive(req:Request):
        s,tr=rt.node.state,rt.node.transfers
        h=req.headers
        key=h.get("X-Grant-Key","")
        try:
            if key in tr.receipts:
                g,receipt=tr.receipts[key]
                validate_headers(h,g,rt.cfg.experiment_id)
                check(s.sessions[g.source]["epoch"]==g.source_epoch)
                tr.query(g.source,key)
                return asdict(receipt)
            g=s.book[key].grant
            validate_headers(h,g,rt.cfg.experiment_id)
            check(g.mode!="assist" and s.sessions[g.source]["epoch"]==g.source_epoch)
            check(rt.uploads<3 and not rt.stopping and not h.get("Content-Encoding"))
            check(int(h.get("content-length",0)) <= g.max_bytes+MAX_META+131072)
            s.store.uploading(key)
        except (KeyError,ValueError):
            raise HTTPException(409,"invalid_or_busy_grant")
        rt.uploads+=1
        start=mono()
        try:
            raw=await asyncio.wait_for(bounded(req.stream(),g.max_bytes),g.ttl_ms/1000)
            receipt=rt.ingest(g.source,g,(h["content-type"],raw),mono()-start)
            return asdict(receipt)
        except Exception as exc:
            rt.emit("BATCH_REJECT",grant=key,reason=type(exc).__name__)
            raise HTTPException(400,"invalid_batch")
        finally:
            rt.uploads-=1
            s.store.abort_upload(key,key in s.book)

    @app.get(BATCH_PATH+"/{key}")
    async def download(req:Request,key:str):
        tr=rt.node.transfers
        try:
            g=tr.claimed[key][0]
            validate_headers(req.headers,g,rt.cfg.experiment_id,True)
            check(rt.node.state.sessions[g.receiver]["epoch"]==g.receiver_epoch)
            mime,data=tr.download(g.receiver,g.receiver_epoch,key)
            return Response(content=data,media_type=mime)
        except (KeyError,ValueError):
            raise HTTPException(404,"no_ready_batch")

    @app.get("/api/monitor/local")
    async def monitor():
        return rt.monitor()

    @app.get("/api/monitor/global")
    async def aggregate():
        return await rt.global_view()

    @app.post("/api/control/config")
    async def apply(req:Request):
        try:
            check(int(req.headers.get("content-length",0))<=1024)
            changes=await req.json()
            check(type(changes) is dict)
            rt.configure(changes)
            return asdict(rt.cfg)
        except (TypeError,ValueError):
            raise HTTPException(409,"locked_or_invalid")

    @app.get("/api/export/events")
    async def export():
        if not rt.events.file:
            raise HTTPException(404,"no_log")
        return FileResponse(rt.events.file,media_type="application/x-ndjson")

    if ui:
        @app.get("/dashboard")
        async def dashboard():
            return FileResponse(ROOT/"dashboard.html")
    return app


def application():
    env=os.environ
    cfg=Config(node=env.get("M0_NODE","A"),experiment_id=env.get("M0_RUN","demo"),
               policy=env.get("M0_POLICY","B2"),mode=env.get("M0_MODE","Simulation"),
               locked=env.get("M0_LOCK","1")!="0",period_ms=int(env.get("M0_PERIOD","100")),
               work_ms=tuple(map(int,env.get("M0_WORK","55,38,15").split(","))))
    peers=json.loads(env.get("M0_PEERS","{}"))
    phones=env.get("M0_PHONES","P,H").split(",") if env.get("M0_PHONES","P,H") else []
    observers=json.loads(env.get("M0_OBSERVERS","{}"))
    folder=Path(env.get("M0_OUTPUT","runs"))/cfg.experiment_id/"nodes"
    return create_app(Network(cfg,peers,phones,secret(),folder,observers),env.get("M0_UI","1")=="1")


if __name__=="__main__":
    import uvicorn
    uvicorn.run(application(),host=os.getenv("M0_HOST","127.0.0.1"),port=int(os.getenv("M0_PORT","8011")),
                workers=1,ws_ping_interval=10,ws_ping_timeout=10,ws_max_size=CONTROL_LIMIT,access_log=False)
