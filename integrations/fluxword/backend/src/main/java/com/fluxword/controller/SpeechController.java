package com.fluxword.controller;
import com.fluxword.entity.User;
import com.fluxword.service.SpeechService;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.Map;
@RestController @RequestMapping("/api/speech")
public class SpeechController {
    private final SpeechService speech;
    public SpeechController(SpeechService speech){this.speech=speech;}
    @GetMapping("/capabilities") public Map<String,Object> capabilities(){return Map.of("cloud",speech.available(),"browser",true);}
    public record Request(String text,String accent,double rate){}
    @PostMapping(value="/audio",produces="audio/mpeg") public ResponseEntity<byte[]> audio(@RequestAttribute("user") User user,@RequestBody Request request){
        var audio=speech.speak(user.getId(),request.text(),request.accent(),request.rate());
        return ResponseEntity.ok().header("Cache-Control","private, no-store").header("X-Audio-Cache",audio.cached()?"hit":"miss").header("X-Content-Type-Options","nosniff").body(audio.bytes());
    }
}
