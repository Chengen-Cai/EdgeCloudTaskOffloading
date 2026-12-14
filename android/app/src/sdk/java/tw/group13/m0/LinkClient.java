package tw.group13.m0;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;
import static tw.group13.m0.Protocol.*;

/** SDK-only lab build for an isolated LAN. One outgoing WS. No listener or runtime fallback. */
final class LinkClient implements Transport {
    final SecureRandom random=new SecureRandom();
    final ExecutorService sender=Executors.newSingleThreadExecutor();
    final ExecutorService reader=Executors.newSingleThreadExecutor();
    volatile Socket socket;
    volatile DataOutputStream out;

    static String line(DataInputStream in)throws IOException{
        StringBuilder s=new StringBuilder();int c;
        while((c=in.read())>=0&&c!=10){if(c!=13)s.append((char)c);require(s.length()<4096);}
        if(c<0)throw new EOFException();
        return s.toString();
    }
    public void connect(String url,String token,Receiver listener){
        reader.execute(()->{
            try(Socket ws=new Socket()){
                URI uri=URI.create(url);require(uri.getScheme().equals("ws"));
                socket=ws;
                ws.connect(new InetSocketAddress(uri.getHost(),uri.getPort()),5000);
                ws.setSoTimeout(30000);
                byte[] key=new byte[16];random.nextBytes(key);
                String challenge=Base64.getEncoder().encodeToString(key);
                String proof=Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1").digest(
                    (challenge+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").getBytes(StandardCharsets.US_ASCII)));
                DataOutputStream writer=new DataOutputStream(ws.getOutputStream());
                writer.writeBytes("GET "+uri.getPath()+" HTTP/1.1\r\nHost: "+uri.getAuthority()+
                    "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "+
                    challenge+"\r\nAuthorization: Bearer "+token+"\r\n\r\n");writer.flush();
                DataInputStream in=new DataInputStream(new BufferedInputStream(ws.getInputStream()));
                require(line(in).startsWith("HTTP/1.1 101 "));
                boolean valid=false;
                for(int i=0;i<64;i++){
                    String h=line(in);if(h.isEmpty())break;
                    String[] pair=h.split(":",2);
                    if(pair[0].equalsIgnoreCase("Sec-WebSocket-Accept"))valid=proof.equals(pair[1].trim());
                }
                require(valid);out=writer;listener.open();
                ByteArrayOutputStream message=new ByteArrayOutputStream();
                for(;;){
                    int h=in.readUnsignedByte(),len=in.readUnsignedByte(),op=h&15;
                    require((h&112)==0&&len<128);
                    long n=len==126?in.readUnsignedShort():len==127?in.readLong():len;
                    require(n>=0&&n<=262144);
                    byte[] payload=new byte[(int)n];in.readFully(payload);
                    if(op==8)break;
                    if(op==9){frame(10,payload);continue;}
                    if(op==10)continue;
                    require((op==0||op==1)&&message.size()+n<=262144);
                    message.write(payload);
                    if((h&128)!=0){listener.message(message.toString("UTF-8"));message.reset();}
                }
            }catch(Exception ignored){
            }finally{out=null;listener.closed();}
        });
    }
    void frame(int op,byte[] bytes){
        DataOutputStream dest=out;
        if(dest==null||sender.isShutdown())return;
        sender.execute(()->{
            try{
                dest.writeByte(128|op);
                if(bytes.length<126)dest.writeByte(128|bytes.length);
                else if(bytes.length<=65535){dest.writeByte(254);dest.writeShort(bytes.length);}
                else{dest.writeByte(255);dest.writeLong(bytes.length);}
                byte[] mask=new byte[4];random.nextBytes(mask);dest.write(mask);
                byte[] coded=bytes.clone();
                for(int i=0;i<coded.length;i++)coded[i]^=mask[i%4];
                dest.write(coded);dest.flush();
            }catch(IOException ignored){try{dest.close();}catch(IOException e){}}
        });
    }
    public void send(String s){frame(1,s.getBytes(StandardCharsets.UTF_8));}
    public Body exchange(String url,Map<String,String> headers,Body upload)throws Exception{
        HttpURLConnection conn=(HttpURLConnection)new URL(url).openConnection();
        try{
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(5000);conn.setReadTimeout(10000);
            for(Map.Entry<String,String> e:headers.entrySet())conn.setRequestProperty(e.getKey(),e.getValue());
            if(upload!=null){
                conn.setRequestMethod("POST");conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(upload.bytes.length);conn.setRequestProperty("Content-Type",upload.mime);
                try(OutputStream out=conn.getOutputStream()){out.write(upload.bytes);}
            }
            require(conn.getResponseCode()==200);
            return new Body(conn.getContentType(),read(conn.getInputStream(),34*MB));
        }finally{conn.disconnect();}
    }
    public void close(){
        try{if(socket!=null)socket.close();}catch(Exception ignored){}
        sender.shutdownNow();reader.shutdownNow();
    }
}
