package tw.group13.m0;

import java.util.*;
import java.util.concurrent.*;
import static tw.group13.m0.Protocol.*;

interface Transport {
    interface Receiver {
        void open();
        void message(String text);
        void closed();
    }
    void connect(String url,String token,Receiver r);
    void send(String text);
    Body exchange(String url,Map<String,String> headers,Body upload)throws Exception;
    void close();
}
