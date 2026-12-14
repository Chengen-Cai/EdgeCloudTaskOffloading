package tw.group13.m0;
import java.util.*;
import static tw.group13.m0.Protocol.*;

final class PhonePolicy {
    static int chooseAssist(boolean capable,String peer,String manager,String stage,int count,int available,
                            int free,boolean pending){
        if(!capable||!manager.equals(peer)||!(stage.equals("S1")||stage.equals("S2"))||pending)return 0;
        return Math.max(0,Math.min(8,Math.min(count,Math.min(available,free))));
    }
    static List<Item> eligible(List<Item> queue,String dest,long now,long protect,boolean mandatory){
        List<Item> out=new ArrayList<>();
        for(Item i:queue)if(mandatory||(!i.task.visited.contains(dest)&&i.task.age(now)<protect))out.add(i);
        if(!mandatory)out.sort((a,b)->{
            int c=Long.compare(b.task.entered,a.task.entered);
            return c!=0?c:b.task.task_id.compareTo(a.task.task_id);
        });
        return out;
    }
}
