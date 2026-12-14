package tw.group13.m0;

import android.app.Activity;
import android.content.Intent;
import android.graphics.*;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.*;
import static tw.group13.m0.Protocol.*;

public final class MainActivity extends Activity {
    static final int TEAL=0xff0a615d,INK=0xff122f3b;
    final Handler ui=new Handler(Looper.getMainLooper());
    final ExecutorService files=Executors.newSingleThreadExecutor();
    final Map<String,byte[]> images=new HashMap<>();
    final List<String[]> rows=new ArrayList<>();
    final LinearLayout[] pages=new LinearLayout[5];
    final Button[] tabs=new Button[5];
    LinearLayout panel;
    TextView overview,result,stats,monitor,notice,dataset;
    EditText base,token,run,node,d1,d2,count,gap,drain;
    CheckBox source,assist,ref;
    byte[] single;ImageView preview;
    PhoneCore phone;Toy model;
    int dp(int n){return (int)(n*getResources().getDisplayMetrics().density);}
    LinearLayout stack(int dir){
        LinearLayout p=new LinearLayout(this);p.setOrientation(dir);return p;
    }
    TextView text(String content,int size){
        TextView t=new TextView(this);t.setText(content);t.setTextSize(size);t.setTextColor(INK);
        t.setPadding(0,dp(8),0,dp(8));t.setLineSpacing(dp(3),1);t.setTextIsSelectable(true);panel.addView(t);
        return t;
    }
    EditText field(String name,String value){
        text(name,13);EditText e=new EditText(this);e.setText(value);e.setSingleLine(true);
        e.setTextColor(INK);panel.addView(e);return e;
    }
    CheckBox flag(String s,boolean on){
        CheckBox b=new CheckBox(this);b.setText(s);b.setChecked(on);panel.addView(b);return b;
    }
    Button button(String title,Runnable r){
        Button b=new Button(this);b.setText(title);b.setTextColor(Color.WHITE);b.setAllCaps(false);
        b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(TEAL));
        b.setOnClickListener(v->{try{r.run();}catch(Exception e){say("檢查設定、連線與任務狀態");}});
        panel.addView(b);return b;
    }
    void say(String s){ui.post(()->notice.setText(s));}
    void show(int k){
        for(int i=0;i<5;i++){
            ((View)pages[i].getParent()).setVisibility(i==k?View.VISIBLE:View.GONE);
            tabs[i].setBackgroundTintList(android.content.res.ColorStateList.valueOf(i==k?TEAL:INK));
        }
    }
    void pick(int code,String type){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType(type).addCategory(Intent.CATEGORY_OPENABLE);
        if(code==2)i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
        startActivityForResult(i,code);
    }
    String value(EditText e){return e.getText().toString().trim();}
    int integer(EditText e){return Integer.parseInt(value(e));}
    void apply(){
        if(phone!=null&&phone.busy){say("請先等候實體工作與回程排空");return;}
        if(phone!=null&&phone.run.equals(value(run))){say("重新設定時請使用新的 Experiment ID");return;}
        try{
            PhoneCore next=new PhoneCore(getFilesDir(),value(base),value(token),value(run),value(node),
                source.isChecked(),assist.isChecked(),ref.isChecked(),integer(d1),integer(d2),model);
            if(phone!=null)phone.close();phone=next;show(0);say("已啟動，等待驗證連線");
        }catch(Exception e){say("使用私有 LAN 位址、英數 ID、非負工時與 16 字元以上的權杖");}
    }
    void startBatch(){
        PhoneCore p=phone;require(p!=null&&p.online&&p.source&&!p.busy&&p.submitted==0&&p.planned==0);
        int n=integer(count),ms=integer(gap),limit=integer(drain);
        require(n>0&&n<=50000&&ms>=0&&limit>0&&limit<=3600000);
        List<String[]> list=new ArrayList<>(rows);
        if(list.isEmpty()){
            List<String> names=new ArrayList<>(images.keySet());Collections.sort(names);
            for(int i=0;i<n;i++)list.add(new String[]{"T"+i,names.get(i%names.size()),String.valueOf((long)i*ms)});
        }
        Map<String,byte[]> data=new HashMap<>(images);
        p.dispatch(()->{try{p.batch(list,data,limit);}catch(Exception e){say("檢查時間表、資料集與本輪狀態");}});
    }
    void export(){
        require(phone!=null&&!phone.input&&(phone.planned==0||phone.t2>0));
        startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip")
                .putExtra(Intent.EXTRA_TITLE,phone.folder.getName()+".zip"),4);
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);getWindow().setStatusBarColor(INK);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout root=stack(LinearLayout.VERTICAL);root.setBackgroundColor(0xfff4f7f8);
        panel=root;TextView banner=text("   GROUP 13     /     EDGE  •  M0",18);banner.setTextColor(Color.WHITE);
        banner.setBackgroundColor(INK);banner.setTypeface(Typeface.DEFAULT_BOLD);
        LinearLayout nav=stack(LinearLayout.HORIZONTAL);root.addView(nav);
        String[] labels={"總覽","單張","批次","觀察","設定"};
        for(int i=0;i<5;i++){
            int k=i;panel=nav;tabs[i]=button(labels[i],()->show(k));
            tabs[i].setMinWidth(0);tabs[i].setTextSize(13);tabs[i].setPadding(0,0,0,0);
            tabs[i].setLayoutParams(new LinearLayout.LayoutParams(0,dp(50),1));
            ScrollView sc=new ScrollView(this);root.addView(sc,new LinearLayout.LayoutParams(-1,0,1));
            pages[i]=stack(LinearLayout.VERTICAL);pages[i].setPadding(dp(16),dp(12),dp(16),dp(24));sc.addView(pages[i]);
        }
        panel=root;notice=text("  先至設定連接管理端 A",13);
        panel=pages[0];text("節點與準備檢查",22);overview=text("",17);
        text("Reference 只測合成色塊與向量相容性。S3 使用模擬結果。請使用已獲授權的測試圖，並保持 App 在前景。",15);
        button("連線設定",()->show(4));
        panel=pages[1];text("單張測試",22);preview=new ImageView(this);panel.addView(preview,new LinearLayout.LayoutParams(-1,dp(160)));
        button("選擇 PNG 或 JPEG",()->pick(1,"image/*"));
        button("提交一張",()->{
            PhoneCore p=phone;require(p!=null&&p.source&&p.online&&!p.input&&p.planned==0&&single!=null);
            byte[] bytes=single;p.dispatch(()->p.submit("single-"+id(),bytes,0));
        });result=text("尚無結果",15);
        panel=pages[2];text("批次實驗",22);dataset=text("預設合成圖 tiles.png",15);
        button("選擇資料集（可多選）",()->pick(2,"image/*"));
        button("匯入 workload.csv",()->pick(3,"*/*"));
        button("清除時間表，使用固定間隔",()->{rows.clear();say("已改用固定間隔");});
        count=field("任務數（無 CSV 時）","20");gap=field("間隔 ms","15");drain=field("排空截止 ms","30000");
        text("請使用新 Experiment ID。批次會先暖機一張並排空，再開始計時。",14);button("暖機並開始輸入",this::startBatch);
        button("停止新輸入並排空",()->{PhoneCore p=phone;if(p!=null)p.dispatch(p::stopInput);});
        stats=text("",16);button("匯出本機事件與設定 ZIP",this::export);
        panel=pages[3];text("佇列與實體工作槽",22);monitor=text("",15);
        panel=pages[4];text("實驗設定",22);
        base=field("管理端 A · 私有 LAN","http://192.168.1.10:8011");
        token=field("實驗權杖（僅記憶體）","");token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        token.setSaveEnabled(false);
        run=field("Experiment ID，須與 Server 一致","demo");node=field("手機 ID，P 或 H","P");
        source=flag("允許提交來源工作",true);assist=flag("接受協助請求",false);ref=flag("Reference · 合成圖模型",false);
        d1=field("Simulation S1 ms","85");d2=field("Simulation S2 ms","47");
        button("套用並連線",this::apply);
        text("同一輪不變更設定。切換模式前請等待排空，並重新啟動相同 Profile 與新 ID 的 Server。",14);
        setContentView(root);show(0);
        try{
            single=read(getAssets().open("tiles.png"),MB);images.put("tiles.png",single);
            preview.setImageBitmap(BitmapFactory.decodeByteArray(single,0,single.length));
            model=new Toy(new String(read(getAssets().open("toy.json"),MB),StandardCharsets.UTF_8));
        }catch(Exception e){say("模型或測試圖無法載入");}
        ui.post(refresh);
    }
    final Runnable refresh=new Runnable(){
        public void run(){
            if(phone!=null){
                overview.setText(phone.view);result.setText(phone.last);stats.setText(phone.progress);monitor.setText(phone.summary);
            }else overview.setText("尚未連線\n本地模型 "+(model!=null?"就緒":"未載入")+"\n內建合成圖 "+(single!=null?"就緒":"未載入"));
            ui.postDelayed(this,600);
        }
    };
    @Override protected void onActivityResult(int code,int status,Intent data){
        super.onActivityResult(code,status,data);
        if(status!=RESULT_OK||data==null)return;
        Uri uri=data.getData();PhoneCore p=phone;
        files.execute(()->{
            try{
                if(code==4){
                    try(ZipOutputStream z=new ZipOutputStream(getContentResolver().openOutputStream(uri))){
                        for(File f:p.folder.listFiles()){
                            z.putNextEntry(new ZipEntry(f.getName()));
                            try(InputStream in=new FileInputStream(f)){
                                byte[] buf=new byte[8192];int n;while((n=in.read(buf))>=0)z.write(buf,0,n);
                            }
                            z.closeEntry();
                        }
                    }
                    say("已匯出本機資料");return;
                }
                if(code==3){
                    String csv=new String(read(getContentResolver().openInputStream(uri),4*MB),StandardCharsets.UTF_8);
                    String[] lines=csv.replace("\ufeff","").trim().split("\\r?\\n");
                    require(lines[0].equals("task_id,image_id,submit_at_ms")&&lines.length>1);
                    List<String[]> v=new ArrayList<>();for(int i=1;i<lines.length;i++)v.add(lines[i].split(","));
                    ui.post(()->{rows.clear();rows.addAll(v);say("已匯入 "+v.size()+" 筆時間表");});return;
                }
                Map<String,byte[]> map=new LinkedHashMap<>();int total=0;
                int n=data.getClipData()==null?1:data.getClipData().getItemCount();
                for(int i=0;i<n;i++){
                    Uri u=data.getClipData()==null?uri:data.getClipData().getItemAt(i).getUri();
                    byte[] bytes=read(getContentResolver().openInputStream(u),16*MB);
                    int[] wh=Images.size(bytes);total+=bytes.length;require(total<=64*MB);
                    if(code==1){
                        BitmapFactory.Options opt=new BitmapFactory.Options();opt.inSampleSize=Math.max(1,Math.max(wh[0],wh[1])/640);
                        Bitmap bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length,opt);
                        ui.post(()->{single=bytes;preview.setImageBitmap(bitmap);});return;
                    }
                    try(android.database.Cursor c=getContentResolver().query(u,new String[]{"_display_name"},null,null,null)){
                        require(c!=null&&c.moveToFirst()&&map.put(valid(c.getString(0)),bytes)==null);
                    }
                }
                ui.post(()->{images.clear();images.putAll(map);dataset.setText("已載入 "+images.size()+" 張");});
            }catch(Exception e){say("讀寫失敗。請檢查 CSV、檔案大小或英數檔名。");}
        });
    }
    @Override public void onBackPressed(){if(phone!=null&&phone.busy)say("請等本輪排空再離開");else super.onBackPressed();}
    @Override public void onDestroy(){ui.removeCallbacks(refresh);if(phone!=null)phone.close();files.shutdown();super.onDestroy();}
}
