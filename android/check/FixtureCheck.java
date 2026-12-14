package tw.group13.m0;
import java.awt.image.BufferedImage;
import javax.imageio.ImageIO;
import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.util.*;
import com.google.gson.*;
import static tw.group13.m0.Protocol.*;

public class FixtureCheck {
    public static void main(String[] args)throws Exception {
        Path root=Paths.get(args.length==0?"contracts":args[0]);
        Toy model=new Toy(Files.readString(root.resolve("toy.json")));
        JsonObject f=parse(Files.readString(root.resolve("fixture.json")));
        require(profile(true).equals(f.get("profile")));
        for(String stage:STAGES){
            String mime=str(f.getAsJsonObject("stages").getAsJsonObject(stage),"mime");
            Batch batch=unpack(new Body(mime,Files.readAllBytes(root.resolve(stage+".multipart"))));
            require(batch.items.size()==1&&batch.items.get(0).task.stage.equals(stage));
            Body b=pack(batch.grant,batch.items,0);
            require(unpack(b).items.get(0).size()==batch.items.get(0).size());
            if(args.length>1){
                Files.write(Paths.get(args[1],stage+".fromJava"),b.bytes);
                Files.writeString(Paths.get(args[1],stage+".mime"),b.mime);
            }
        }
        BufferedImage im=ImageIO.read(root.resolve("tiles.png").toFile());
        int[] p=im.getRGB(0,0,224,224,null,0,224);
        require(model.score(p[56*224+56])>.5&&model.score(p[190*224+156])<.5);
        int[] crop=Toy.crop(p,224,0,0,112,112);
        BufferedImage expected=ImageIO.read(root.resolve("crop.png").toFile());
        byte[] raw=Files.readAllBytes(root.resolve("crop.rgb"));
        for(int i=0;i<crop.length;i++){
            require(crop[i]==expected.getRGB(i%112,i/112));
            for(int j=0;j<3;j++)require((byte)(crop[i]>>((2-j)*8))==raw[3*i+j]);
        }
        FloatBuffer a=ByteBuffer.wrap(model.embed(crop,true)).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        FloatBuffer b=ByteBuffer.wrap(Files.readAllBytes(root.resolve("vector.f32le"))).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        double err=0;
        for(int i=0;i<512;i++)err=Math.max(err,Math.abs(a.get()-b.get()));
        require(err<=1e-6);
        require(PhonePolicy.chooseAssist(true,"A","A","S2",5,4,3,false)==3);
        require(PhonePolicy.chooseAssist(true,"B","A","S2",5,4,3,false)==0);
        require(PhonePolicy.chooseAssist(true,"A","A","S3",5,4,3,false)==0);
        System.out.println("PASS JVM S1/S2/S3 roundtrip, RGB 37632 bytes, LE float32 max_abs="+err+", PhonePolicy");
    }
}
