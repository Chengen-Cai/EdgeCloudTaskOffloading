package tw.group13.m0;

import android.graphics.*;
import java.io.*;
import java.util.*;
import static tw.group13.m0.Protocol.*;

final class Images {
    static int[] size(byte[] data){
        require(data.length>0&&data.length<=16*MB);
        BitmapFactory.Options opt=new BitmapFactory.Options();
        opt.inJustDecodeBounds=true;
        BitmapFactory.decodeByteArray(data,0,data.length,opt);
        require(("image/png".equals(opt.outMimeType)||"image/jpeg".equals(opt.outMimeType))&&
            opt.outWidth>0&&opt.outHeight>0&&(long)opt.outWidth*opt.outHeight<=24000000);
        return new int[]{opt.outWidth,opt.outHeight};
    }
    static int[] pixels(byte[] raw,int w,int h){
        int[] shape=size(raw);
        require(shape[0]==w&&shape[1]==h);
        Bitmap b=BitmapFactory.decodeByteArray(raw,0,raw.length);
        require(b!=null);
        int[] pixels=new int[w*h];
        b.getPixels(pixels,0,w,0,0,w,h);b.recycle();
        return pixels;
    }
    static byte[] png(int[] rgb){
        Bitmap crop=Bitmap.createBitmap(rgb,112,112,Bitmap.Config.ARGB_8888);
        crop.setHasAlpha(false);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        require(crop.compress(Bitmap.CompressFormat.PNG,100,out));crop.recycle();
        return out.toByteArray();
    }
    static Item process(Item input,Toy model,boolean ref,int delay)throws Exception{
        Item out=new Item();out.task=input.task;out.width=input.width;out.height=input.height;
        if(!ref)Thread.sleep(delay);
        if(input.task.stage.equals("S1")){
            int w=input.width,h=input.height;
            int[] rgb=pixels(input.blobs.get(0),w,h);
            for(int j=0;j<(ref?4:1);j++){
                int x=ref?j%2*w/2:0,y=ref?j/2*h/2:0,r=ref?(j%2+1)*w/2:w,b=ref?(j/2+1)*h/2:h;
                if(r==x||b==y)continue;
                double score=ref?model.score(rgb[((y+b)/2)*w+(x+r)/2]):1;
                if(score<.5)continue;
                Face f=new Face();
                f.face_index=out.faces.size();f.face_id=input.task.prefix()+"#f"+f.face_index;
                f.bbox=new double[]{x,y,r,b};f.det_score=score;
                try{out.blobs.add(png(Toy.crop(rgb,w,x,y,r,b)));}
                catch(Exception e){f.error="align";out.blobs.add(new byte[0]);}
                out.faces.add(f);
            }
        }else{
            require(input.task.stage.equals("S2"));
            for(int j=0;j<input.faces.size();j++){
                Face f=G.fromJson(G.toJson(input.faces.get(j)),Face.class);
                try{out.blobs.add(f.error==null?model.embed(pixels(input.blobs.get(j),112,112),ref):new byte[0]);}
                catch(Exception e){f.error="embedding";out.blobs.add(new byte[0]);}
                out.faces.add(f);
            }
        }
        return out;
    }
}
