package tw.group13.m0;

import java.nio.*;
import com.google.gson.JsonObject;
import static tw.group13.m0.Protocol.*;

final class Toy {
    private final double[] detector;
    private final double[][] projection;
    Toy(String weights){
        JsonObject m=parse(weights);
        require(str(m,"detector_id").equals("tile-logistic-v1")&&str(m,"model_id").equals("rgb-pool-mlp-v1"));
        detector=G.fromJson(m.get("detector"),double[].class);
        projection=G.fromJson(m.get("projection"),double[][].class);
        require(detector.length==4&&projection.length==8);
    }
    static double linear(double[] w,double r,double g,double b){return w[0]*r+w[1]*g+w[2]*b+w[3];}
    double score(int p){
        return 1.0/(1+Math.exp(-linear(detector,((p>>16)&255)/255.,((p>>8)&255)/255.,(p&255)/255.)));
    }
    static int[] crop(int[] rgb,int width,int left,int top,int right,int bottom){
        int[] result=new int[112*112];
        for(int y=0;y<112;y++)for(int x=0;x<112;x++)
            result[y*112+x]=rgb[(top+y*(bottom-top)/112)*width+left+x*(right-left)/112];
        return result;
    }
    byte[] embed(int[] rgb,boolean ref){
        require(rgb.length==112*112);
        ByteBuffer out=ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN);
        if(!ref){for(int i=0;i<512;i++)out.putFloat(i/512f);return out.array();}
        double[] vec=new double[512];int i=0;double norm=0;
        for(int y=0;y<112;y+=14)for(int x=0;x<112;x+=14){
            int r=0,g=0,b=0;
            for(int yy=y;yy<y+14;yy++)for(int xx=x;xx<x+14;xx++){
                int p=rgb[yy*112+xx];r+=(p>>16)&255;g+=(p>>8)&255;b+=p&255;
            }
            for(double[] w:projection){
                double v=Math.max(0,linear(w,r/49980.,g/49980.,b/49980.));
                vec[i++]=v;norm+=v*v;
            }
        }
        for(double v:vec)out.putFloat((float)(v/Math.sqrt(norm)));
        return out.array();
    }
}
