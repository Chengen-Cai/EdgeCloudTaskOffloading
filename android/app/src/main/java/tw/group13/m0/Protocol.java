package tw.group13.m0;

import com.google.gson.*;
import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** JSON metadata and length-delimited binary multipart, shared by both builds. */
final class Protocol {
    static final Gson G=new GsonBuilder().serializeNulls().disableHtmlEscaping().create();
    static final String[] STAGES={"S1","S2","S3"};
    static final int MB=1<<20;
    static JsonObject obj(Object... pairs) {
        JsonObject o=new JsonObject();
        for(int i=0;i<pairs.length;i+=2) o.add((String)pairs[i],G.toJsonTree(pairs[i+1]));
        return o;
    }
    static JsonObject parse(String json){return JsonParser.parseString(json).getAsJsonObject();}
    static String str(JsonObject o,String k){return o.get(k).getAsString();}
    static int num(JsonObject o,String k){return o.get(k).getAsInt();}
    static String id(){return UUID.randomUUID().toString().replace("-","");}
    static void require(boolean ok){if(!ok)throw new IllegalArgumentException("contract");}
    static String valid(String s){require(s.matches("[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}"));return s;}
    static byte[] read(InputStream in,int max) throws IOException {
        try(InputStream stream=in;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[16384];int n;
            while((n=stream.read(b))!=-1){require(out.size()+n<=max);out.write(b,0,n);}
            return out.toByteArray();
        }
    }
    static JsonObject profile(boolean ref){
        return obj("detector_id",ref?"tile-logistic-v1":"sim-grid-v1","model_id",ref?"rgb-pool-mlp-v1":"sim-ramp-v1",
            "exif_policy","encoded_axes","align_ver","square-nearest-112-v1","mask_policy","none",
            "denoise",false,"color_order","RGB","collection_ver","mock-v1","top_k",5);
    }
    static class Grant {
        String grant_key,source,receiver,source_epoch,receiver_epoch,stage,mode;
        int count,max_bytes,ttl_ms;JsonObject profile;
        void validate(){
            valid(grant_key);valid(source);valid(receiver);valid(source_epoch);valid(receiver_epoch);
            require(Arrays.asList(STAGES).contains(stage)&&count>0&&count<=32&&max_bytes>0&&max_bytes<=32*MB
                    &&ttl_ms>0&&ttl_ms<=120000);
        }
    }
    static class Face {
        String face_id,error;
        int face_index;
        double[] bbox;
        double det_score;
        double[][] landmarks=new double[0][];
    }
    static class Task {
        String experiment_id,origin,task_id,stage,payload_key;
        JsonObject profile;
        double waited_ms;
        List<String> visited=new ArrayList<>(),path=new ArrayList<>();
        List<JsonObject> steps=new ArrayList<>();
        transient long entered;
        transient String parent,parentEpoch;
        String key(){return experiment_id+"/"+origin+"/"+task_id;}
        String prefix(){return origin+":"+task_id;}
        double age(long now){return waited_ms+Math.max(0,now-entered);}
        void advance(String next,String node,long now){
            stage=next;payload_key=key()+"/"+stage+"/v1";waited_ms=0;entered=now;
            visited=new ArrayList<>();visited.add(node);
        }
    }
    static class Item {
        String transfer_key;
        Task task;
        int width,height;
        List<Face> faces=new ArrayList<>();
        JsonArray parts=new JsonArray();
        transient List<byte[]> blobs=new ArrayList<>();
        int size(){int n=0;for(byte[] b:blobs)n+=b.length;return n;}
        JsonObject identity(){return obj("transfer_key",transfer_key,"origin",task.origin,
                "task_id",task.task_id,"experiment_id",task.experiment_id);}
        void validate(){
            valid(transfer_key);valid(task.origin);valid(task.task_id);valid(task.experiment_id);
            require(width>0&&height>0&&(long)width*height<=24000000&&faces.size()<=16);
            require(task.payload_key.equals(task.key()+"/"+task.stage+"/v1")&&task.path.size()<24
                    &&task.path.get(0).equals(task.origin)&&task.waited_ms>=0&&Double.isFinite(task.waited_ms));
            require(task.steps.size()==Arrays.asList(STAGES).indexOf(task.stage));
            if(task.stage.equals("S1")){require(faces.isEmpty()&&blobs.size()==1&&size()>0&&size()<=16*MB);return;}
            require(size()>0&&faces.size()==blobs.size());
            for(int i=0;i<faces.size();i++){
                Face f=faces.get(i);byte[] b=blobs.get(i);
                require(f.face_id.equals(task.prefix()+"#f"+i)&&f.face_index==i&&f.det_score>=0&&f.det_score<=1);
                require(f.bbox.length==4&&f.bbox[0]>=0&&f.bbox[1]>=0&&f.bbox[2]<=width&&f.bbox[3]<=height
                        &&f.bbox[0]<f.bbox[2]&&f.bbox[1]<f.bbox[3]);
                require(f.landmarks.length==0||f.landmarks.length==5);
                for(double[] xy:f.landmarks)require(xy.length==2&&xy[0]>=0&&xy[0]<=width&&xy[1]>=0&&xy[1]<=height);
                if(f.error!=null){valid(f.error);require(b.length==0);}
                else if(task.stage.equals("S3")){
                    require(b.length==2048);
                    FloatBuffer v=ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
                    while(v.hasRemaining())require(Float.isFinite(v.get()));
                }else require(b.length>8&&(b[0]&255)==137);
            }
        }
    }
    static class Batch {int version=1;Grant grant;List<Item> items=new ArrayList<>();}
    static class Body {
        final String mime;final byte[] bytes;
        Body(String m,byte[] b){mime=m;bytes=b;}
    }
    static String type(String stage,byte[] b){
        return stage.equals("S3")?"application/octet-stream":(b[0]&255)==137?"image/png":"image/jpeg";
    }
    static void part(OutputStream out,String boundary,String name,String type,byte[] raw)throws IOException{
        out.write(("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+name+
            "\"\r\nContent-Type: "+type+"\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        out.write(raw);out.write(new byte[]{13,10});
    }
    static Body pack(Grant g,List<Item> items,long now) throws IOException {
        Batch batch=new Batch();batch.grant=g;
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        String boundary="M0-"+id();int index=0;
        for(Item item:items){
            Item copy=G.fromJson(G.toJson(item),Item.class);
            copy.task.waited_ms=item.task.age(now);
            copy.parts=new JsonArray();
            for(byte[] b:item.blobs)if(b.length==0)copy.parts.add(JsonNull.INSTANCE);
            else copy.parts.add(obj("name","p"+(index++),"size",b.length,"type",type(g.stage,b)));
            batch.items.add(copy);
        }
        part(out,boundary,"manifest","application/json",G.toJson(batch).getBytes(StandardCharsets.UTF_8));
        index=0;
        for(Item item:items)for(byte[] b:item.blobs)if(b.length>0)
            part(out,boundary,"p"+(index++),type(g.stage,b),b);
        out.write(("--"+boundary+"--\r\n").getBytes(StandardCharsets.US_ASCII));
        return new Body("multipart/form-data; boundary="+boundary,out.toByteArray());
    }
    static int find(byte[] a,byte[] needle,int from){
        outer:for(int i=from;i<=a.length-needle.length;i++){
            for(int j=0;j<needle.length;j++)if(a[i+j]!=needle[j])continue outer;
            return i;
        }
        throw new IllegalArgumentException("missing delimiter");
    }
    static Batch unpack(Body body){
        byte[] data=body.bytes;
        require(body.mime.startsWith("multipart/form-data; boundary=")&&data.length<=34*MB);
        String b=body.mime.substring(body.mime.indexOf('=')+1);
        require(b.matches("M0-[0-9a-f]{32}"));
        byte[] sep=("\r\n--"+b).getBytes(StandardCharsets.US_ASCII);
        byte[] end={13,10,13,10};
        int at=b.length()+4;
        require(find(data,("--"+b+"\r\n").getBytes(StandardCharsets.US_ASCII),0)==0);
        Map<String,Body> parts=new HashMap<>();
        while(at<data.length){
            int from=find(data,end,at);
            require(from-at<512&&parts.size()<=513);
            String[] h=new String(data,at,from-at,StandardCharsets.US_ASCII).split("\r\n");
            require(h.length==2&&h[0].startsWith("Content-Disposition: form-data; name=\"")&&h[1].startsWith("Content-Type: "));
            String name=valid(h[0].split("\"")[1]);
            int to=find(data,sep,from+4);
            require(parts.put(name,new Body(h[1].substring(14),Arrays.copyOfRange(data,from+4,to)))==null);
            at=to+sep.length;
            if(data[at]=='-'){require(at+4==data.length&&data[at+1]=='-');break;}
            require(data[at]==13&&data[at+1]==10);at+=2;
        }
        Body manifest=parts.remove("manifest");
        require(manifest.mime.equals("application/json")&&manifest.bytes.length<=MB);
        Batch batch=G.fromJson(new String(manifest.bytes,StandardCharsets.UTF_8),Batch.class);
        batch.grant.validate();
        require(batch.version==1&&batch.items.size()<=batch.grant.count);
        int total=0;
        for(Item item:batch.items){
            require(batch.grant.stage.equals(item.task.stage));
            for(JsonElement ref:item.parts){
                if(ref.isJsonNull()){item.blobs.add(new byte[0]);continue;}
                JsonObject o=ref.getAsJsonObject();
                Body blob=parts.remove(str(o,"name"));
                require(blob.bytes.length==num(o,"size")&&blob.mime.equals(str(o,"type"))
                        &&blob.mime.equals(type(item.task.stage,blob.bytes)));
                item.blobs.add(blob.bytes);total+=blob.bytes.length;
            }
            item.validate();
        }
        require(parts.isEmpty()&&total<=batch.grant.max_bytes);
        return batch;
    }
}
