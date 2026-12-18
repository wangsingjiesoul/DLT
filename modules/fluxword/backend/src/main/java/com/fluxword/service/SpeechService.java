package com.fluxword.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import java.net.URI;
import java.net.http.*;
import java.nio.file.*;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.*;
import java.io.InputStream;
import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.*;

@Service
public class SpeechService {
    private final JdbcTemplate db;private final TransactionTemplate tx;private final ObjectMapper mapper;
    @Value("${app.tts.enabled:false}") boolean enabled;
    @Value("${app.tts.endpoint:}") String endpoint;
    @Value("${app.tts.api-key:}") String apiKey;
    @Value("${app.tts.model:}") String model;
    @Value("${app.tts.voice-us:}") String voiceUs;
    @Value("${app.tts.voice-gb:}") String voiceGb;
    @Value("${app.tts.cache-dir:./data/speech}") String cacheDir;
    @Value("${app.tts.user-daily-limit:30}") int userLimit;
    @Value("${app.tts.daily-limit:200}") int dailyLimit;
    @Value("${app.tts.cache-max-bytes:209715200}") long cacheMax;
    @Value("${app.tts.allow-local:false}") boolean allowLocal;
    private final HttpClient http=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).followRedirects(HttpClient.Redirect.NEVER).build();
    public SpeechService(JdbcTemplate db,TransactionTemplate tx,ObjectMapper mapper){this.db=db;this.tx=tx;this.mapper=mapper;}
    public boolean available(){
        try{URI uri=URI.create(endpoint);return enabled && !apiKey.isBlank() && !model.isBlank() && !voiceUs.isBlank() && !voiceGb.isBlank() && userLimit>0 && dailyLimit>0 && uri.getHost()!=null && uri.getUserInfo()==null && uri.getFragment()==null && (uri.getScheme().equals("https") || (allowLocal && uri.getScheme().equals("http") && Set.of("localhost","127.0.0.1","[::1]").contains(uri.getHost())));}
        catch(Exception e){return false;}
    }
    public record Audio(byte[] bytes,boolean cached){}
    private record Result(Audio audio,HttpStatus status,String message){}
    public Audio speak(Long user,String text,String accent,double rate){
        if(!available())throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"AI 语音尚未配置，请在设置切换到设备朗读");
        if(text==null || text.isBlank() || text.length()>4000 || !Set.of("en-US","en-GB").contains(Objects.toString(accent,"")) || !Set.of(.7,.9,1.,1.2).contains(rate))throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"朗读参数无效");
        if(!text.equals("hello") && db.queryForObject("""
            SELECT count(*) FROM fluxword_dictionary_words w
            LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=?
            LEFT JOIN fluxword_user_word_notes n ON n.word_id=w.id AND n.user_id=?
            WHERE (w.word=? OR w.example=? OR p.personal_example=? OR n.example=?) AND (p.user_id IS NOT NULL OR n.user_id IS NOT NULL OR
              EXISTS(SELECT 1 FROM fluxword_vocabulary_book_words bw JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE bw.word_id=w.id AND b.status='published'))
            """,Long.class,user,user,text,text,text,text)==0)throw new ResponseStatusException(HttpStatus.NOT_FOUND,"只能朗读可访问的词条和例句");
        String voice=accent.equals("en-GB")?voiceGb:voiceUs,key;
        try{key=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest((endpoint+"\n"+model+"\n"+voice+"\n"+rate+"\n"+text).getBytes(java.nio.charset.StandardCharsets.UTF_8)));}
        catch(Exception e){throw new IllegalStateException(e);}
        Result result=tx.execute(status->{
            // Bound work across all processes; a busy provider never queues up the connection pool.
            if(!Boolean.TRUE.equals(db.queryForObject("SELECT pg_try_advisory_xact_lock(728119261)",Boolean.class)))return new Result(null,HttpStatus.TOO_MANY_REQUESTS,"语音正在生成，请稍后重试");
            Path root=Path.of(cacheDir).toAbsolutePath().normalize(),file=root.resolve(key+".mp3");
            try{
                if(Files.isRegularFile(file,LinkOption.NOFOLLOW_LINKS) && Files.size(file)<=5242880 && db.queryForObject("SELECT count(*) FROM fluxword_audio_cache WHERE cache_key=?",Long.class,key)>0)return new Result(new Audio(Files.readAllBytes(file),true),null,null);
                long attempts=db.queryForObject("SELECT COALESCE(sum(attempts),0) FROM fluxword_tts_usage WHERE usage_day=(clock_timestamp() AT TIME ZONE 'UTC')::date",Long.class);
                int own=Optional.ofNullable(db.queryForObject("SELECT COALESCE(sum(attempts),0)::integer FROM fluxword_tts_usage WHERE user_id=? AND usage_day=(clock_timestamp() AT TIME ZONE 'UTC')::date",Integer.class,user)).orElse(0);
                if(attempts>=dailyLimit || own>=userLimit)return new Result(null,HttpStatus.TOO_MANY_REQUESTS,"今日 AI 语音额度已用完，可切换设备朗读");
                db.update("INSERT INTO fluxword_tts_usage(usage_day,user_id,attempts,characters) VALUES ((clock_timestamp() AT TIME ZONE 'UTC')::date,?,1,?) ON CONFLICT(usage_day,user_id) DO UPDATE SET attempts=fluxword_tts_usage.attempts+1,characters=fluxword_tts_usage.characters+excluded.characters",user,text.length());
                // Failed provider attempts still commit their usage; do not retry a paid call automatically.
                HttpRequest request=HttpRequest.newBuilder(URI.create(endpoint)).timeout(Duration.ofSeconds(20)).header("Authorization","Bearer "+apiKey).header("Content-Type","application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(mapper.writeValueAsString(Map.of("model",model,"voice",voice,"input",text,"speed",rate,"response_format","mp3")))).build();
                CompletableFuture<HttpResponse<byte[]>> call=http.sendAsync(request,info->new LimitedBody());
                HttpResponse<byte[]> response;try{response=call.get(25,TimeUnit.SECONDS);}finally{if(!call.isDone())call.cancel(true);}
                if(response.statusCode()!=200)return new Result(null,HttpStatus.BAD_GATEWAY,"AI 语音服务暂不可用，请稍后重试");
                byte[] bytes=response.body();
                String mime=response.headers().firstValue("Content-Type").orElse("").toLowerCase(Locale.ROOT);
                if(bytes.length<3 || bytes.length>5242880 || !(mime.startsWith("audio/")||mime.startsWith("application/octet-stream")) || !((bytes[0]=='I'&&bytes[1]=='D'&&bytes[2]=='3') || (bytes[0]&255)==255 && (bytes[1]&224)==224))return new Result(null,HttpStatus.BAD_GATEWAY,"语音服务返回了无效音频");
                Files.createDirectories(root);
                for(Map<String,Object> old:db.queryForList("SELECT cache_key,byte_count FROM fluxword_audio_cache ORDER BY created_at LIMIT 100")){
                    long size=db.queryForObject("SELECT COALESCE(sum(byte_count),0) FROM fluxword_audio_cache",Long.class);
                    if(size+bytes.length<=cacheMax)break;
                    String oldKey=old.get("cache_key").toString();if(oldKey.matches("[0-9a-f]{64}")){Files.deleteIfExists(root.resolve(oldKey+".mp3"));db.update("DELETE FROM fluxword_audio_cache WHERE cache_key=?",oldKey);}
                }
                if(db.queryForObject("SELECT COALESCE(sum(byte_count),0) FROM fluxword_audio_cache",Long.class)+bytes.length>cacheMax)return new Result(null,HttpStatus.INSUFFICIENT_STORAGE,"语音缓存空间不足，请切换设备朗读");
                Path temp=Files.createTempFile(root,"speech-",".part");try{Files.write(temp,bytes);Files.move(temp,file,StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);}finally{Files.deleteIfExists(temp);}
                db.update("INSERT INTO fluxword_audio_cache(cache_key,byte_count) VALUES (?,?) ON CONFLICT(cache_key) DO UPDATE SET byte_count=excluded.byte_count,created_at=clock_timestamp()",key,bytes.length);
                return new Result(new Audio(bytes,false),null,null);
            }catch(InterruptedException e){Thread.currentThread().interrupt();return new Result(null,HttpStatus.BAD_GATEWAY,"AI 语音请求已中断");}
            catch(Exception e){return new Result(null,HttpStatus.BAD_GATEWAY,"AI 语音暂时无法生成，请稍后重试");}
        });
        if(result==null || result.audio()==null)throw new ResponseStatusException(result==null?HttpStatus.BAD_GATEWAY:result.status(),result==null?"语音不可用":result.message());
        return result.audio();
    }
    private static class LimitedBody implements HttpResponse.BodySubscriber<byte[]> {
        final CompletableFuture<byte[]> result=new CompletableFuture<>();final ByteArrayOutputStream buffer=new ByteArrayOutputStream();Flow.Subscription subscription;
        public CompletionStage<byte[]> getBody(){return result;}
        public void onSubscribe(Flow.Subscription value){subscription=value;value.request(1);}
        public void onNext(List<ByteBuffer> items){for(ByteBuffer item:items){if((long)buffer.size()+item.remaining()>5242880){subscription.cancel();result.completeExceptionally(new IllegalStateException("Audio limit exceeded"));return;}byte[] bytes=new byte[item.remaining()];item.get(bytes);buffer.writeBytes(bytes);}subscription.request(1);}
        public void onError(Throwable error){result.completeExceptionally(error);}
        public void onComplete(){result.complete(buffer.toByteArray());}
    }
}
