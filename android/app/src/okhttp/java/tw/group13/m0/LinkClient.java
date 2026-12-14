package tw.group13.m0;

import okhttp3.*;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import static tw.group13.m0.Protocol.*;

final class LinkClient implements Transport {
    private final OkHttpClient client=new OkHttpClient.Builder().pingInterval(10,TimeUnit.SECONDS)
        .retryOnConnectionFailure(false).followRedirects(false).callTimeout(15,TimeUnit.SECONDS).build();
    private WebSocket socket;
    public void connect(String url,String token,Receiver listener){
        Request request=new Request.Builder().url(url).header("Authorization","Bearer "+token).build();
        socket=client.newWebSocket(request,new WebSocketListener(){
            @Override public void onOpen(WebSocket s,Response r){listener.open();}
            @Override public void onMessage(WebSocket s,String text){listener.message(text);}
            @Override public void onClosed(WebSocket s,int code,String why){listener.closed();}
            @Override public void onClosing(WebSocket s,int code,String why){s.close(1000,null);}
            @Override public void onFailure(WebSocket s,Throwable t,Response r){listener.closed();}
        });
    }
    public void send(String s){if(socket!=null)socket.send(s);}
    public Body exchange(String url,Map<String,String> headers,Body upload)throws Exception{
        Request.Builder b=new Request.Builder().url(url);
        for(Map.Entry<String,String> e:headers.entrySet())b.header(e.getKey(),e.getValue());
        if(upload!=null)b.post(RequestBody.create(MediaType.parse(upload.mime),upload.bytes));
        try(Response r=client.newCall(b.build()).execute()){
            require(r.isSuccessful()&&r.body()!=null);
            return new Body(r.header("Content-Type",""),read(r.body().byteStream(),34*MB));
        }
    }
    public void close(){if(socket!=null)socket.cancel();client.connectionPool().evictAll();}
}
