package tw.group13.m0;

import android.os.SystemClock;
import com.google.gson.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.nio.charset.StandardCharsets;
import static tw.group13.m0.Protocol.*;

/** Single writer. Network I/O and S1/S2 execution only submit completion messages. */
final class PhoneCore {
    static final int CAP=64,BUDGET=128*MB;
    final ScheduledExecutorService core=Executors.newSingleThreadScheduledExecutor();
    final ExecutorService io=Executors.newFixedThreadPool(3), workers=Executors.newFixedThreadPool(2);
    final Transport net=new LinkClient();
    final String node,manager="A",run,epoch=id(),mode,url,token;
    final boolean source,assist,ref;
    final int[] delays;
    final Toy model;
    final JsonObject profile;
    final Map<String,Stage> queues=new LinkedHashMap<>();
    final Map<String,Outgoing> sent=new HashMap<>();
    final Map<String,JsonObject> pending=new HashMap<>(),receipts=new HashMap<>();
    final Map<String,String> returned=new HashMap<>();
    final Map<String,Grant> reservations=new HashMap<>();
    final Map<String,Long> expires=new HashMap<>(),retry=new HashMap<>(),started=new HashMap<>();
    final Map<String,Integer> tries=new HashMap<>();
    final Set<String> claims=new HashSet<>(),received=new HashSet<>(),commits=new HashSet<>(),fetching=new HashSet<>();
    final ArrayDeque<String> recent=new ArrayDeque<>();
    final File folder;
    final BlockingQueue<String> logQueue=new ArrayBlockingQueue<>(4096);
    final Thread logger;
    volatile boolean logLost,closed,busy=true,online,input;
    volatile String view="啟動中",last="尚無結果",summary="",progress="";
    String serverEpoch="",conn="",remote="等待 Server 狀態";
    long sequence,eventSeq,nextProbe,probeStart,t0,t1,t2,deadline,lastServerSequence;
    double rtt=5,bw=2500,verify=2;
    long lastLatency;
    int submitted,success,completed,planned,linkSamples,reconnect;
    boolean batching;
    Runnable afterWarmup;
    boolean warmComplete;
    String probe="";
    static long now(){return SystemClock.elapsedRealtime();}
    static class Stage {
        List<Item> q=new ArrayList<>();Item running;
        String attempt;long since;boolean expired;
        Deque<Double> samples=new ArrayDeque<>();
        double service(double initial){return samples.stream().mapToDouble(v->v).average().orElse(initial);}
    }
    static class Outgoing {
        Item item;Grant g;String state="sending";long due;int queries;
    }
    PhoneCore(File dir,String base,String token,String run,String node,boolean source,boolean assist,
              boolean ref,int d1,int d2,Toy model)throws Exception{
        this.url=base;this.token=token;this.run=valid(run);this.node=valid(node);
        this.source=source;this.assist=assist;this.ref=ref;this.mode=ref?"Reference":"Simulation";
        require(model!=null);this.model=model;profile=profile(ref);delays=new int[]{d1,d2,0};
        java.net.URI uri=java.net.URI.create(base);
        require(base.matches("http://(10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.|127\\.)[0-9.]+:[0-9]{1,5}")
            &&uri.getHost()!=null&&uri.getPort()>0&&uri.getPort()<65536&&token.matches("[!-~]{16,256}"));
        require(!node.equals(manager)&&Math.min(d1,d2)>=0&&Math.max(d1,d2)<=60000);
        for(String s:STAGES)queues.put(s,new Stage());
        folder=new File(dir,run+"-"+node+"-"+epoch.substring(0,6));require(folder.mkdirs());
        write("config.json",G.toJson(obj("node",node,"manager",manager,"experiment_id",run,"mode",mode,
            "profile",profile,"work_ms",delays,"source",source,"assist",assist,"epoch",epoch)));
        logger=new Thread(()->{
            try(PrintWriter f=new PrintWriter(new File(folder,node+".jsonl"),"UTF-8")){
                for(;;){
                    String line=logQueue.take();if(line.isEmpty())break;
                    f.println(line);if(f.checkError())logLost=true;
                }
            }catch(Exception e){logLost=true;}
        });logger.start();
        core.execute(this::connect);
        core.scheduleAtFixedRate(()->{try{pulse();}catch(Exception e){event("CORE_ERROR",null);logLost=true;}},0,100,TimeUnit.MILLISECONDS);
    }
    void write(String file,String data)throws IOException{
        try(FileOutputStream f=new FileOutputStream(new File(folder,file))){f.write(data.getBytes(StandardCharsets.UTF_8));}
    }
    void dispatch(Runnable r){
        if(!closed)try{core.execute(()->{try{r.run();}catch(Exception e){event("REJECT_MESSAGE",null);}});}
        catch(RejectedExecutionException ignored){}
    }
    void event(String type,Item it,Object... kv){
        JsonObject j=obj(kv);
        j.addProperty("node",node);j.addProperty("experiment_id",run);j.addProperty("epoch",epoch);
        j.addProperty("event_id",++eventSeq);j.addProperty("type",type);j.addProperty("mono_ms",now());
        j.addProperty("timestamp_ms",System.currentTimeMillis());
        if(it!=null){
            j.addProperty("task_id",it.task.task_id);j.addProperty("origin",it.task.origin);
            j.addProperty("stage",it.task.stage);j.addProperty("transfer",it.transfer_key);
        }
        if(!logQueue.offer(G.toJson(j)))logLost=true;
        if(recent.size()>=12)recent.removeFirst();
        recent.addLast(type+(it==null?"":" · "+it.task.task_id+" "+it.task.stage));
    }
    void connect(){
        final String cid=conn=id();
        net.connect(url.replace("http://","ws://")+"/ws/node/"+node,token,new Transport.Receiver(){
            public void open(){dispatch(()->{if(conn.equals(cid))send("hello",obj("node_id",node,"epoch",epoch,
                "ws_conn_id",cid,"protocol_version",1,"role","phone","capabilities",obj("source",source,"assist",assist),
                "profile",profile,"processing_mode",mode,"experiment_id",run));});}
            public void message(String text){dispatch(()->{if(conn.equals(cid))receive(parse(text));});}
            public void closed(){dispatch(()->{
                if(!conn.equals(cid))return;
                online=false;conn="";event("DISCONNECTED",null);
                core.schedule(()->{if(!closed)connect();},new int[]{500,1000,2000,5000}[Math.min(reconnect++,3)],TimeUnit.MILLISECONDS);
            });}
        });
    }
    void send(String type,Object body){
        if(online||type.equals("hello"))net.send(G.toJson(obj("type",type,"sender",node,"sender_epoch",epoch,
            "experiment_id",run,"version",1,"message_id",id(),"body",body)));
    }
    void receive(JsonObject m){
        require(str(m,"sender").equals(manager)&&str(m,"experiment_id").equals(run)&&num(m,"version")==1);
        JsonObject b=m.getAsJsonObject("body");String type=str(m,"type"),ep=valid(str(m,"sender_epoch"));
        if(type.equals("hello")){
            require(ep.equals(str(b,"epoch"))&&conn.equals(str(b,"ws_conn_id"))&&b.get("profile").equals(profile)
                &&str(b,"processing_mode").equals(mode)&&str(b,"role").equals("server")
                &&str(b,"experiment_id").equals(run)&&str(b,"node_id").equals(manager)&&num(b,"protocol_version")==1);
            if(!serverEpoch.isEmpty()&&!serverEpoch.equals(ep)){reservations.clear();expires.clear();lastServerSequence=0;logLost=true;}
            serverEpoch=ep;online=true;reconnect=0;event("CONNECTED",null);return;
        }
        require(online&&serverEpoch.equals(ep));
        switch(type){
            case "status":
                require(str(b,"node_id").equals(manager)&&str(b,"epoch").equals(serverEpoch)&&profile.equals(b.get("profile")));
                if(b.get("sequence").getAsLong()>lastServerSequence){
                    lastServerSequence=b.get("sequence").getAsLong();
                    remote=queueSummary(b.getAsJsonObject("stages"));
                }
                break;
            case "grant": grant(G.fromJson(b,Grant.class));break;
            case "receipt": receipt(b);break;
            case "result": result(b);break;
            case "result_ack":{
                String x=str(b,"transfer_key");pending.remove(x);retry.remove(x);tries.remove(x);break;
            }
            case "offer": offer(b);break;
            case "batch_ready": get(G.fromJson(b,Grant.class));break;
            case "query":{JsonObject r=receipts.get(str(b,"grant_key"));if(r!=null)send("receipt",r);break;}
            case "probe": send("probe_ack",b);break;
            case "probe_ack": if(probe.equals(str(b,"key")))rtt=now()-probeStart;break;
            default:throw new IllegalArgumentException();
        }
    }
    int reserved(String s){int n=0;for(Grant g:reservations.values())if(g.stage.equals(s))n+=g.count;return n;}
    int free(String s){return CAP-queues.get(s).q.size()-reserved(s);}
    int available(){
        int used=0;
        for(Stage s:queues.values()){
            if(s.running!=null)used+=s.running.size();
            for(Item it:s.q)used+=it.size();
        }
        for(Grant g:reservations.values())used+=g.max_bytes;
        for(Outgoing o:sent.values())used+=o.item.size();
        return BUDGET-used;
    }
    void submit(String name,byte[] bytes,long schedule){
        if(!source||closed||started.containsKey(name)||started.size()>=50001)return;
        Task t=new Task();t.origin=node;t.task_id=valid(name);t.experiment_id=run;t.profile=profile;
        t.path.add(node);t.advance("S1",node,now());
        Item i=new Item();i.task=t;started.put(name,now());if(!name.equals("warmup"))submitted++;
        event("TASK_SUBMIT",i,"scheduled_ms",schedule);
        try{
            require(free("S1")>0&&bytes.length<=available());
            int[] size=Images.size(bytes);i.width=size[0];i.height=size[1];i.blobs.add(bytes);
        }catch(Exception e){event("TASK_REJECT",i);finish(i,"REJECTED","invalid_or_capacity",new JsonArray());return;}
        enqueue(i);
    }
    void enqueue(Item item){
        String s=item.task.stage;
        if(free(s)<=0||available()<item.size()){finish(item,"FAILED","next_stage_capacity",new JsonArray());return;}
        queues.get(s).q.add(item);event("ENQUEUE",item,"payload_bytes",item.size());drain(s);
    }
    void drain(String s){
        Stage q=queues.get(s);
        if(s.equals("S3")||q.running!=null||q.q.isEmpty())return;
        Item item=q.running=q.q.remove(0);q.since=now();q.expired=false;
        String attempt=q.attempt=id();
        event("DEQUEUE",item,"attempt",attempt,"wait_ms",item.task.age(now()));
        event("WORK_START",item,"attempt",attempt);
        workers.execute(()->{
            long start=now();
            try{
                Item out=Images.process(item,model,ref,delays[s.equals("S1")?0:1]);
                long ms=now()-start;
                dispatch(()->done(s,attempt,out,ms));
            }catch(Exception e){dispatch(()->done(s,attempt,null,now()-start));}
        });
    }
    void timeout(Stage q){
        if(q.running!=null&&!q.expired&&now()-q.since>=10000){
            q.expired=true;event("TIMEOUT",q.running,"attempt",q.attempt);
            finish(q.running,"FAILED","worker_timeout",new JsonArray());
        }
    }
    void done(String stage,String attempt,Item out,long ms){
        Stage q=queues.get(stage);
        if(q.running==null||!q.attempt.equals(attempt))return;
        timeout(q);Item item=q.running;q.running=null;
        if(q.expired||out==null){
            event("WORK_FAIL",item,"attempt",attempt,"ms",ms);
            if(!q.expired)finish(item,"FAILED","worker",new JsonArray());
        }else{
            q.samples.addLast((double)ms);if(q.samples.size()>20)q.samples.removeFirst();
            event("WORK_END",item,"attempt",attempt,"ms",ms);
            out.task.steps.add(obj("stage",stage,"node",node,"ms",ms));
            if(out.faces.isEmpty())finish(out,"SUCCESS",null,new JsonArray());
            else if(out.size()==0){
                JsonArray failed=new JsonArray();
                for(Face f:out.faces){JsonObject m=G.toJsonTree(f).getAsJsonObject();m.add("hits",new JsonArray());failed.add(m);}
                finish(out,"FAILED","all_faces",failed);
            }else{
                out.task.advance(stage.equals("S1")?"S2":"S3",node,now());enqueue(out);
            }
        }
        drain(stage);
    }
    void finish(Item i,String status,String error,JsonArray faces){
        Task t=i.task;
        forward(i,obj("experiment_id",run,"origin",t.origin,"task_id",t.task_id,"status",status,"faces",faces,
            "error",error,"execution_summary",obj("steps",t.steps,"path",t.path),"processing_mode",mode));
    }
    void forward(Item i,JsonObject r){
        Task t=i.task;
        if(t.parent==null){
            if(!node.equals(t.origin)||!commits.add(t.key()))return;
            if(t.task_id.equals("warmup")){
                warmComplete=str(r,"status").equals("SUCCESS");
                event("WARMUP_END",i,"status",str(r,"status"));
                if(!warmComplete){input=false;afterWarmup=null;logLost=true;last="暖機失敗";}
                return;
            }
            String status=str(r,"status");if(status.equals("SUCCESS")){success++;lastLatency=now()-started.get(t.task_id);}completed++;
            JsonObject paths=r.getAsJsonObject("execution_summary");
            last=t.task_id+" · "+status+"\n"+paths.get("path")+"\n"+paths.get("steps")+
                "\n臉數 "+r.getAsJsonArray("faces").size()+"\n"+r.get("faces");
            event("TASK_COMPLETE",i,"status",status,"latency_ms",now()-started.get(t.task_id),"path",paths.get("path"));
        }else if(serverEpoch.equals(t.parentEpoch)){
            r.addProperty("transfer_key",t.parent);pending.put(t.parent,r);
            retry.put(t.parent,0L);tries.put(t.parent,0);
        }
    }
    void result(JsonObject r){
        String x=valid(str(r,"transfer_key")),k=str(r,"experiment_id")+"/"+str(r,"origin")+"/"+str(r,"task_id");
        require(mode.equals(str(r,"processing_mode"))&&r.getAsJsonArray("faces").size()<=16);
        require(Arrays.asList("SUCCESS","PARTIAL","FAILED","UNKNOWN").contains(str(r,"status")));
        require(r.getAsJsonObject("execution_summary").getAsJsonArray("path").size()<=24);
        int idx=0,bad=0;
        for(JsonElement entry:r.getAsJsonArray("faces")){
            JsonObject f=entry.getAsJsonObject();
            require(str(f,"face_id").equals(str(r,"origin")+":"+str(r,"task_id")+"#f"+idx++));
            require(f.getAsJsonArray("hits").size()<=5);
            if(!f.get("error").isJsonNull())bad++;
        }
        if(str(r,"status").equals("SUCCESS"))require(bad==0);
        if(str(r,"status").equals("PARTIAL"))require(bad>0&&bad<idx);
        Outgoing o=sent.get(x);
        if(o!=null){
            require(o.g.receiver_epoch.equals(serverEpoch)&&o.item.task.key().equals(k));
            sent.remove(x);returned.put(x,k);event("RESULT_RECEIVED",o.item);
            forward(o.item,r);
        }
        if(k.equals(returned.get(x)))send("result_ack",obj("transfer_key",x));
    }
    Map<String,String> headers(Grant g){
        Map<String,String> h=new HashMap<>();
        h.put("X-Peer",node);h.put("X-Epoch",epoch);h.put("X-Grant-Key",g.grant_key);
        h.put("X-Stage",g.stage);h.put("X-Experiment-ID",run);h.put("X-Protocol-Version","1");
        h.put("Authorization","Bearer "+token);return h;
    }
    void grant(Grant g){
        g.validate();boolean mandatory=g.stage.equals("S3");
        require(g.source.equals(node)&&g.source_epoch.equals(epoch)&&g.receiver.equals(manager)
            &&g.receiver_epoch.equals(serverEpoch)&&g.profile.equals(profile)
            &&g.mode.equals(mandatory?"mandatory":"pull"));
        if(!claims.add(g.grant_key))return;
        Stage stage=queues.get(g.stage);List<Item> list=new ArrayList<>();int bytes=0;
        for(Item i:PhonePolicy.eligible(stage.q,manager,now(),3000,mandatory)){
            if(list.size()>=g.count||bytes+i.size()>g.max_bytes)break;
            stage.q.remove(i);i.transfer_key=id();bytes+=i.size();list.add(i);
            Outgoing o=new Outgoing();o.item=i;o.g=g;o.due=now()+400;sent.put(i.transfer_key,o);
            event("TRANSFER_START",i,"grant",g.grant_key,"payload_bytes",i.size(),"peer",manager);
        }
        try{
            Body body=pack(g,list,now());
            io.execute(()->{
                try{
                    Body reply=net.exchange(url+"/api/offload/batch",headers(g),body);
                    JsonObject r=parse(new String(reply.bytes,StandardCharsets.UTF_8));
                    dispatch(()->{if(serverEpoch.equals(g.receiver_epoch)&&g.grant_key.equals(str(r,"grant_key")))receipt(r);});
                }catch(Exception e){dispatch(()->event("HTTP_UNCONFIRMED",null,"grant",g.grant_key));}
            });
        }catch(Exception e){event("TRANSFER_FAIL",null,"grant",g.grant_key);}
        drain(g.stage);
    }
    void receipt(JsonObject r){
        String key=str(r,"grant_key");
        for(String x:new ArrayList<>(sent.keySet())){
            Outgoing o=sent.get(x);
            if(!o.g.grant_key.equals(key)||!o.g.receiver_epoch.equals(serverEpoch)||!o.state.equals("sending"))continue;
            boolean accept=false,reject=str(r,"verdict").equals("expired");
            for(String list:new String[]{"accepted_items","rejected_items"}){
                for(JsonElement e:r.getAsJsonArray(list)){
                    JsonObject a=e.getAsJsonObject();
                    if(!x.equals(str(a,"transfer_key")))continue;
                    require(o.item.task.key().equals(str(a,"experiment_id")+"/"+str(a,"origin")+"/"+str(a,"task_id")));
                    if(list.startsWith("accepted"))accept=true;else reject=true;
                }
            }
            if(accept){o.state="accepted";o.item.blobs.clear();event("RECEIPT",o.item,"grant",key);}
            else if(reject){
                sent.remove(x);Task t=o.item.task;t.waited_ms=t.age(now());t.entered=now();enqueue(o.item);
            }
        }
    }
    void offer(JsonObject b){
        String stage=str(b,"stage"),oid=valid(str(b,"offer_id"));
        require(manager.equals(str(b,"server_id"))&&profile.equals(b.get("profile"))&&queues.containsKey(stage));
        int count=PhonePolicy.chooseAssist(assist,manager,manager,stage,num(b,"proposed_count"),num(b,"available_count"),
            free(stage),reserved(stage)>0);
        int size=num(b,"estimated_bytes");require(size>0);
        count=Math.min(count,Math.min(32*MB,available())/size);
        Grant g=null;
        if(count>0){
            g=new Grant();g.source=manager;g.source_epoch=serverEpoch;g.receiver=node;g.receiver_epoch=epoch;
            g.mode="assist";g.grant_key=id();g.stage=stage;g.profile=profile;g.count=count;
            g.max_bytes=size*count;g.ttl_ms=4500;
            reservations.put(g.grant_key,g);expires.put(g.grant_key,now()+g.ttl_ms);
        }
        send("offer_reply",obj("offer_id",oid,"stage",stage,"grant",g));
        event("OFFER_RECEIVED",null,"count",count,"stage",stage);
    }
    void get(Grant g){
        String k=g.grant_key;
        if(receipts.containsKey(k)){send("receipt",receipts.get(k));return;}
        if(!G.toJsonTree(g).equals(G.toJsonTree(reservations.get(k)))||!fetching.add(k))return;
        io.execute(()->{
            try{
                long begin=now();
                Body body=net.exchange(url+"/api/offload/batch/"+k,headers(g),null);
                long arrival=now();Batch b=unpack(body);
                require(G.toJsonTree(b.grant).equals(G.toJsonTree(g)));
                for(Item item:b.items){
                    if(g.stage.equals("S1"))Images.pixels(item.blobs.get(0),item.width,item.height);
                    else for(byte[] data:item.blobs)if(data.length>0)Images.pixels(data,112,112);
                }
                dispatch(()->accept(g,b,Math.max(1,arrival-begin),now()-arrival));
            }catch(Exception e){dispatch(()->{fetching.remove(k);event("GET_FAILED",null,"grant",k);});}
        });
    }
    void accept(Grant g,Batch b,long duration,long verification){
        String k=g.grant_key;fetching.remove(k);
        if(!reservations.containsKey(k)||now()>=expires.get(k))return;
        JsonArray ok=new JsonArray(),bad=new JsonArray();int bytes=0;
        List<Item> admitted=new ArrayList<>();
        for(Item i:b.items){
            Task t=i.task;
            if(!run.equals(t.experiment_id)||!profile.equals(t.profile)||t.visited.contains(node)
                ||!manager.equals(t.path.get(t.path.size()-1))||!manager.equals(t.visited.get(t.visited.size()-1))
                ||!received.add(t.key()+"/"+t.stage)){
                JsonObject deny=i.identity();deny.addProperty("reason","invalid_or_duplicate");bad.add(deny);continue;
            }
            t.parent=i.transfer_key;t.parentEpoch=serverEpoch;t.visited.add(node);t.path.add(node);t.entered=now();
            ok.add(i.identity());bytes+=i.size();admitted.add(i);
        }
        reservations.remove(k);expires.remove(k);
        for(Item i:admitted){event("TRANSFER_END",i,"grant",k,"peer",manager);enqueue(i);}
        if(bytes>0){bw=bytes/(double)duration;verify=verification;linkSamples++;}
        JsonObject r=obj("grant_key",k,"accepted_items",ok,"rejected_items",bad,"accepted_bytes",bytes,"verdict","closed");
        receipts.put(k,r);send("receipt",r);
    }
    JsonObject stages(){
        JsonObject map=new JsonObject();
        for(int ix=0;ix<3;ix++){
            String name=STAGES[ix];Stage s=queues.get(name);
            int count=reserved(name),sum=0,max=1;double oldest=0;
            List<Item> eligible=PhonePolicy.eligible(s.q,manager,now(),3000,ix==2);
            for(Item it:eligible){sum+=it.size();max=Math.max(max,it.size());oldest=Math.max(oldest,it.task.age(now()));}
            double service=s.service(delays[ix]),rem=s.running==null?0:Math.max(0,service-(now()-s.since));
            double work=rem+s.q.size()*service;
            for(Grant g:reservations.values())if(name.equals(g.stage))
                work=Math.max(work,expires.get(g.grant_key)-g.ttl_ms+rtt+Math.ceil(g.max_bytes/bw)+verify-now())+g.count*service;
            map.add(name,obj("waiting",s.q.size(),"eligible",eligible.size(),"reserved",count,"capacity",CAP,
                "remaining",rem,"service",service,"workload",work,"oldest",eligible.isEmpty()?null:oldest,
                "avg_bytes",eligible.isEmpty()?1:(int)Math.ceil((double)sum/eligible.size()),
                "running",s.running==null?0:1,"max_bytes",max));
        }
        return map;
    }
    String queueSummary(JsonObject m){
        StringBuilder out=new StringBuilder();
        for(String name:STAGES){JsonObject q=m.getAsJsonObject(name);
            out.append(name+"  等待 "+num(q,"waiting")+"    槽 "+num(q,"running")+"    預留 "+num(q,"reserved")+"\n");}
        return out.toString();
    }
    void pulse(){
        long at=now();
        for(Stage s:queues.values())timeout(s);
        for(String k:new ArrayList<>(expires.keySet()))if(at>=expires.get(k)){
            reservations.remove(k);expires.remove(k);
            JsonObject r=obj("grant_key",k,"accepted_items",new JsonArray(),"rejected_items",new JsonArray(),"accepted_bytes",0,"verdict","expired");
            receipts.put(k,r);send("receipt",r);
        }
        Set<String> queried=new HashSet<>();
        for(String x:new ArrayList<>(sent.keySet())){
            Outgoing o=sent.get(x);
            if(!o.state.equals("sending")||o.due>at)continue;
            if(o.queries>=5){
                sent.remove(x);event("TRANSFER_FAIL",o.item);finish(o.item,"UNKNOWN","no_receipt",new JsonArray());
            }else{
                if(queried.add(o.g.grant_key)&&serverEpoch.equals(o.g.receiver_epoch))send("query",obj("grant_key",o.g.grant_key));
                o.due=at+(++o.queries==4?o.g.ttl_ms:400);
            }
        }
        for(String x:new ArrayList<>(pending.keySet()))if(at>=retry.get(x)){
            int k=tries.get(x);
            if(k>=6){pending.remove(x);retry.remove(x);tries.remove(x);event("RETURN_UNCONFIRMED",null,"transfer",x);}
            else{send("result",pending.get(x));retry.put(x,at+400);tries.put(x,k+1);}
        }
        JsonObject snapshot=stages();
        if(online){
            send("status",obj("node_id",node,"epoch",epoch,"profile",profile,"sequence",++sequence,"age_ms",0,
                "supported_stages",new String[]{"S1","S2"},"stages",snapshot,"available_bytes",available(),
                "last_latency_ms",lastLatency,"success",success,"completed",completed,"incoming",obj("rtt_ms",rtt,"bw_bpms",bw,"verify_ms",verify,"samples",linkSamples)));
            if(at>=nextProbe){probeStart=at;probe=id();send("probe",obj("key",probe));nextProbe=at+1000;}
        }
        busy=input||!sent.isEmpty()||!pending.isEmpty()||!reservations.isEmpty()||!fetching.isEmpty();
        for(Stage s:queues.values())busy|=s.running!=null||!s.q.isEmpty();
        if(input&&warmComplete&&afterWarmup!=null&&sent.isEmpty()&&pending.isEmpty()&&reservations.isEmpty()
                &&queues.values().stream().noneMatch(s->s.running!=null||!s.q.isEmpty())){
            Runnable start=afterWarmup;afterWarmup=null;start.run();
        }
        if(batching&&!input&&t2==0&&t0>0&&(!busy||at>=deadline)){
            t2=Math.max(at,t0+1);event("RUN_END",null,"t0",t0,"t1",t1,"t2",t2,"truncated",busy,"log_loss",logLost);
            try{write("window.json",G.toJson(obj("t0",t0,"t1",t1,"t2",t2,"log_loss",logLost)));}
            catch(Exception e){logLost=true;}
        }
        if(Math.max(claims.size(),Math.max(received.size(),receipts.size()))>=100000){logLost=true;stopInput();online=false;net.close();}
        view=node+"  ·  "+(online?"已連線，Profile 相符":"等待管理端 A")+"\n"+run+"  ·  "+mode+
            "\n來源 "+source+"   協助 "+assist+"\n"+str(profile,"model_id")+"\n"+(logLost?"紀錄異常，本輪無效":"紀錄中");
        summary="本機\n"+queueSummary(snapshot)+"\n管理端 A\n"+remote+"\n傳出待回 "+sent.size()+"  待 ACK "+pending.size()+"\n\n"+String.join("\n",recent);
        progress="預定 "+planned+"   已送 "+submitted+"   已回 "+completed+"   成功 "+success+"\n"+
            (input?"輸入中":busy?"排空中":t2>0?"已結束":"閒置");
    }
    void batch(List<String[]> rows,Map<String,byte[]> images,int drainMs){
        require(source&&online&&!busy&&started.isEmpty()&&!batching&&!rows.isEmpty()&&rows.size()<=50000);
        Set<String> ids=new HashSet<>();long previous=0;
        StringBuilder csv=new StringBuilder("task_id,image_id,submit_at_ms\n");
        for(String[] row:rows){
            require(row.length==3&&!row[0].equals("warmup")&&ids.add(valid(row[0]))&&images.containsKey(valid(row[1])));
            long offset=Long.parseLong(row[2]);require(offset>=previous&&offset<86400000);previous=offset;
            csv.append(String.join(",",row)).append("\n");
        }
        try{write("workload.csv",csv.toString());}catch(Exception e){logLost=true;return;}
        planned=rows.size();input=true;batching=true;busy=true;
        afterWarmup=()->begin(rows,images,drainMs);
        event("WARMUP_START",null);submit("warmup",images.get(rows.get(0)[1]),0);
    }
    void begin(List<String[]> rows,Map<String,byte[]> images,int drainMs){
        t0=now();event("RUN_START",null,"planned",planned);
        for(String[] row:rows){
            long offset=Long.parseLong(row[2]);
            core.schedule(()->{
                if(!input)return;
                submit(row[0],images.get(row[1]),offset);
                if(submitted==planned){stopInput();deadline=t1+drainMs;}
            },Math.max(0,t0+offset-now()),TimeUnit.MILLISECONDS);
        }
    }
    void stopInput(){if(input){
        if(afterWarmup!=null){afterWarmup=null;t0=now();logLost=true;}
        input=false;t1=now();deadline=t1+30000;event("STOP_INPUT",null);
    }}
    void close(){
        closed=true;online=false;net.close();core.shutdownNow();workers.shutdown();io.shutdown();
        if(!logQueue.offer(""))logger.interrupt();
    }
}
