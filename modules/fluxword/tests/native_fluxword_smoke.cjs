// Isolated packaged Windows smoke test. API is mocked; operating-system speech is real.
const { _electron: electron }=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'../../..');
let application;
let page;
(async()=>{
  const profile=fs.mkdtempSync(path.join(root,'runtime','native-smoke-'));
  application=await electron.launch({executablePath:process.env.FLUXWORD_EXECUTABLE || 'D:/Study/Project/flux-word/.desktop-build/win-unpacked/FluxWord.exe',args:[`--user-data-dir=${profile}`],timeout:30000});
  console.log('Native process started');
  page=await application.firstWindow({timeout:30000});page.setDefaultTimeout(15000);const errors=[];page.on('pageerror',error=>errors.push(error.message));
  console.log('Native first window',page.url());
  await page.getByRole('textbox',{name:'用户名',exact:true}).waitFor();
  const loginCharacters=await page.locator('.character').count();
  assert.equal(await page.locator('.characters-scene').count(),1);
  assert.equal(loginCharacters,4);
  console.log('Native login and characters verified');
  const word={word:'hello',meaning:'你好',example:'Hello, how are you today?',example_translation:'你好，你今天怎么样？',book_ids:[1]};
  let preferences={dailyGoal:10,accent:'en-US',rate:0.9,locale:'zh',spellingShortcut:'Alt+S',spellingCloseShortcut:'Escape',previousWordShortcut:'ArrowLeft',nextWordShortcut:'ArrowRight',avatarIndex:0,customAvatar:'',activeBookId:null,version:0};
  await page.route('**/*',route=>{
    const url=route.request().url();if(url.startsWith('app:')) return route.continue();
    if(!url.includes('/api/')) return route.abort();
    if(url.includes('/account/preferences')){if(route.request().method()==='PUT')preferences={...route.request().postDataJSON(),version:preferences.version+1};return route.fulfill({json:preferences});}
    if(url.endsWith('/learning/round'))return route.fulfill({json:[{...word,interval:1,ease_factor:2.5,repetitions:0,next_review_time:0,updated_at_ms:0,choice_options:[{word:'hello',meaning:'你好'},{word:'world',meaning:'世界'}]}]});
    if(url.includes('/learning/sync'))return route.fulfill({json:route.request().postDataJSON() || []});
    if(url.endsWith('/learning/difficulties'))return route.fulfill({json:[]});
    if(url.includes('/learning/summary'))return route.fulfill({json:{total:1,learned:0,due:1,today:0,initial:1,familiar:0,consolidated:0,tomorrow:0}});
    if(url.endsWith('/books'))return route.fulfill({json:[{id:1,title:'测试词书',code:'fixture',word_count:1,learned_count:0,due_count:1,subscribed:true}]});
    if(new URL(url).pathname.endsWith('/learning/word'))return route.fulfill({json:word});
    return route.fulfill({json:{}});
  });
  await page.evaluate(()=>{localStorage.setItem('fluxword_token','isolated-native-fixture');localStorage.setItem('fluxword_user',JSON.stringify({id:999999,username:'原生验收',email:'fixture@example.test'}));location.hash='#/learning';});
  await page.reload();await page.getByRole('heading',{name:'hello',exact:true}).waitFor();
  console.log('Native learning screen verified');
  // Observe native utterance callbacks without replacing synthesis or constructing a fake voice.
  await page.evaluate(()=>{
    window.__realSpeech=[];
    const synth=window.speechSynthesis,original=synth.speak.bind(synth);
    synth.speak=utterance=>{
      const record={text:utterance.text,voice:utterance.voice?.name,lang:utterance.lang,start:false,ended:false,error:null};window.__realSpeech.push(record);
      utterance.addEventListener('start',()=>record.start=true);
      utterance.addEventListener('end',()=>record.ended=true);
      utterance.addEventListener('error',event=>record.error=event.error);
      original(utterance);
    };
  });
  await page.waitForFunction(()=>window.speechSynthesis?.getVoices().length>0,{},{timeout:5000}).catch(()=>{});
  const voices=await page.evaluate(()=>window.speechSynthesis?.getVoices().map(voice=>({name:voice.name,lang:voice.lang,local:voice.localService})) || []);
  const missingEnglishVoice=voices.length>0&&!voices.some(voice=>/^en(?:[-_]|$)/i.test(voice.lang));
  await page.getByRole('button',{name:'朗读单词',exact:true}).click();
  if(missingEnglishVoice)await page.getByText('设备没有可用的英语声音，请先安装英语语音包后重试。',{exact:true}).waitFor();
  else await page.waitForFunction(()=>window.__realSpeech.some(record=>record.ended||record.error),{},{timeout:15000}).catch(()=>{});
  const wordSpeech=await page.evaluate(()=>window.__realSpeech);
  // Opening the read-only detail must work in the packaged sandbox too.
  await page.getByRole('button',{name:/你好/}).click();
  await page.getByRole('button',{name:/查看完整详情/}).click();
  await page.locator('.word-detail-dialog').getByText('你好，你今天怎么样？',{exact:true}).waitFor();
  await page.locator('.word-detail-dialog').getByRole('button',{name:'朗读例句',exact:true}).click();
  if(missingEnglishVoice)await page.locator('.word-detail-dialog').getByText('设备没有可用的英语声音，请先安装英语语音包后重试。',{exact:true}).waitFor();
  else await page.waitForFunction(()=>window.__realSpeech.some(record=>record.text.includes('today')&&(record.ended||record.error)),{},{timeout:15000}).catch(()=>{});
  const speech=await page.evaluate(()=>window.__realSpeech);
  await page.screenshot({path:path.join(root,'runtime/speech-qa/native-word-detail.png')});
  await page.getByRole('button',{name:'关闭单词详情',exact:true}).click();
  await page.evaluate(()=>location.hash='#/settings');
  await page.getByLabel('当前词拼写快捷键',{exact:true}).selectOption('Space');
  await page.getByLabel('关闭拼写快捷键',{exact:true}).selectOption('Space');
  await page.getByText('账号设置已同步',{exact:true}).waitFor();
  await page.evaluate(()=>location.hash='#/learning');await page.locator('.resume-card,.learning-card').waitFor();if(await page.locator('.resume-card').count())await page.getByRole('button',{name:/继续上次/}).click();await page.getByRole('heading',{name:'hello',exact:true}).waitFor();
  await page.keyboard.press('Space');const input=page.getByLabel('输入当前单词',{exact:true});await input.waitFor();await input.fill('hel');await input.press('Space');
  await page.getByRole('heading',{name:'hello',exact:true}).waitFor();assert.equal(await input.count(),0);
  assert.deepEqual(errors,[]);
  const report={verified_at:new Date().toISOString(),packaged_windows_application_started:true,login_characters_present:true,login_character_count:loginCharacters,unified_detail_in_native_sandbox:true,
    same_space_open_close_in_native_sandbox:true,
    api_mocked:true,operating_system_speech_mocked:false,voices,speech,word_utterance_completed:wordSpeech.some(record=>record.ended),example_utterance_completed:speech.some(record=>record.text.includes('today')&&record.ended),
    missing_english_voice:missingEnglishVoice,missing_english_voice_guidance_verified:missingEnglishVoice,
    audible_voice_quality_tested:false,physical_mobile_device_tested:false,production_deployed:false};
  fs.writeFileSync(path.join(root,'runtime/fluxword-native-smoke.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
})().catch(async error=>{console.error(error);if(page){console.error('Native page',page.url(),(await page.locator('body').innerText().catch(()=>'' )).slice(0,1800));await page.screenshot({path:path.join(root,'runtime/speech-qa/native-smoke-failure.png')}).catch(()=>{});}process.exitCode=1;}).finally(async()=>{await application?.close();});
