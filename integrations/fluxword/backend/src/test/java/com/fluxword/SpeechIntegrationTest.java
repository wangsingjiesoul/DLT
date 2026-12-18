package com.fluxword;
import com.fluxword.service.SpeechService;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.server.ResponseStatusException;
import com.sun.net.httpserver.HttpServer;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import static org.assertj.core.api.Assertions.*;

@SpringBootTest(properties={"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}) @AutoConfigureMockMvc
class SpeechIntegrationTest {
    @Autowired SpeechService speech;@Autowired JdbcTemplate db;
    HttpServer server;Path cache;final Map<String,Object> previous=new HashMap<>();
    final AtomicInteger calls=new AtomicInteger();int response=200;
    @BeforeEach void setup() throws Exception {
        server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);server.createContext("/speech",exchange->{calls.incrementAndGet();byte[] bytes=response==200?new byte[]{'I','D','3',4,0,0,0,0,0,0}:"provider failed".getBytes();exchange.getResponseHeaders().add("Content-Type","audio/mpeg");exchange.sendResponseHeaders(response,bytes.length);try(var out=exchange.getResponseBody()){out.write(bytes);}});server.start();cache=Files.createTempDirectory("fluxword-speech-test-");
        Map<String,Object> config=new LinkedHashMap<>();config.put("enabled",true);config.put("endpoint","http://127.0.0.1:"+server.getAddress().getPort()+"/speech");config.put("apiKey","fixture-secret");config.put("model","fixture-model");config.put("voiceUs","fixture-us");config.put("voiceGb","fixture-gb");config.put("cacheDir",cache.toString());config.put("allowLocal",true);config.put("userLimit",3);config.put("dailyLimit",10000);config.put("cacheMax",209715200L);
        config.forEach((key,value)->{previous.put(key,ReflectionTestUtils.getField(speech,key));ReflectionTestUtils.setField(speech,key,value);});
    }
    @AfterEach void cleanup() throws Exception {previous.forEach((key,value)->ReflectionTestUtils.setField(speech,key,value));if(server!=null)server.stop(0);if(cache!=null)try(var paths=Files.walk(cache)){for(Path path:paths.sorted(Comparator.reverseOrder()).toList())Files.deleteIfExists(path);}}
    Long user(){return db.queryForObject("INSERT INTO fluxword_users(username,password) VALUES (?,'fixture-hash') RETURNING id",Long.class,"speech-"+UUID.randomUUID());}
    @Test void generatesOnceCachesAndChargesOnlyActualAttempts() {
        Long user=user();var first=speech.speak(user,"hello","en-US",.9);var second=speech.speak(user,"hello","en-US",.9);
        assertThat(first.cached()).isFalse();assertThat(second.cached()).isTrue();assertThat(first.bytes()).isEqualTo(second.bytes());assertThat(calls.get()).isEqualTo(1);
        assertThat(db.queryForObject("SELECT attempts FROM fluxword_tts_usage WHERE user_id=?",Integer.class,user)).isEqualTo(1);
    }
    @Test void failedCallsRemainCountedAndCannotExceedQuota() {
        Long user=user();response=502;ReflectionTestUtils.setField(speech,"userLimit",1);
        assertThatThrownBy(()->speech.speak(user,"hello","en-GB",.7)).isInstanceOf(ResponseStatusException.class);
        assertThat(db.queryForObject("SELECT attempts FROM fluxword_tts_usage WHERE user_id=?",Integer.class,user)).isEqualTo(1);
        assertThatThrownBy(()->speech.speak(user,"hello","en-GB",.7)).isInstanceOf(ResponseStatusException.class).satisfies(error->assertThat(((ResponseStatusException)error).getStatusCode().value()).isEqualTo(429));assertThat(calls.get()).isEqualTo(1);
    }
    @Test void inaccessibleTextAndDisabledServiceNeverCallProvider() {
        Long user=user();assertThatThrownBy(()->speech.speak(user,"another-account-private-"+UUID.randomUUID(),"en-US",1)).isInstanceOf(ResponseStatusException.class);
        ReflectionTestUtils.setField(speech,"enabled",false);assertThatThrownBy(()->speech.speak(user,"hello","en-US",1)).isInstanceOf(ResponseStatusException.class);assertThat(calls.get()).isZero();
    }
}
