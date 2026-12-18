const puppeteer=require(process.cwd()+'/.hyperframes/node_modules/puppeteer-core'), assert=require('node:assert/strict');
(async()=>{
 const b=await puppeteer.launch({executablePath:process.env.CHROME_BIN || '/usr/bin/google-chrome'});
 try {
 const p=await b.newPage(),errors=[];
 p.on('pageerror',e=>{console.error(e);errors.push(e.message)});
 p.on('dialog',d=>d.accept());
 await p.setViewport({width:1320,height:900});
 await p.evaluateOnNewDocument(()=>{
   window.tracks=[];
   window.Audio=class extends Audio { constructor(){super(); tracks.push(this);} };
 });
 await p.goto("http://127.0.0.1:"+Number(process.argv[2])+"/");
 await p.waitForFunction(()=>!!META && !!project);
 const click=id=>p.click('#cut-'+id);
 await click("link");await click("new");
 await p.type('#cut-title','Antananarivo'); await p.type('#cut-text','Bonjour Madagascar.');
 assert.equal(await p.$eval('#cut-text',e=>e.value),'Bonjour Madagascar.');
 await click("add");await p.type('#cut-title','Actualités'); await p.type('#cut-text','La rédaction.');
 console.log(await p.evaluate(()=>state.slides.map(s=>s.title)));
 await click("left");assert.equal(await p.evaluate(()=>state.slides[0].title),"Actualités");
 await click("undo");assert.equal(await p.evaluate(()=>state.slides[0].title),"Antananarivo");
 await click("redo");await click("copy");assert.equal(await p.evaluate(()=>state.slides.length),3);
 await p.evaluate(()=>{Object.assign(state.options,{mode:'read',intro:false,outro:false,renderer:'ffmpeg',music:false,transitions:'none',ai_images:false,cover:'none'});saveDraft();showTab('cut')});
 await p.click('.cut-clip[data-part="0"]');
 const h=await (await p.$('.cut-clip i')).boundingBox();
 await p.mouse.move(h.x+5,h.y+18);await p.mouse.down();await p.mouse.move(h.x+150,h.y+18,{steps:8});await p.mouse.up();
 console.log('durations',await p.evaluate(()=>state.slides.map(s=>s.duration)));
 const resized=await p.evaluate(()=>state.slides[0].duration);
 assert.ok(resized>3);
 await p.click('.cut-clip[data-part="0"]');
 await p.keyboard.press('Space');
 await p.waitForFunction(()=>Number(document.querySelector('#cut-seek').value)>.25);
 await p.keyboard.press('Space');
 assert.match(await p.$eval('#cut-play',e=>e.textContent),/Lire/);
 const box=await (await p.$('#cut-scroll')).boundingBox();
 await p.mouse.move(box.x+100,box.y+25);
 await p.keyboard.down('Control');await p.mouse.wheel({deltaY:-100});await p.keyboard.up('Control');
 await p.waitForFunction(()=>Number($('#cut-zoom').value)>6,{timeout:2000});
 await p.evaluate(()=>{ $('#cut-zoom').value=6; $('#cut-zoom').oninput(); });

 await p.select('#cut-trans','fade');
 await p.type('#cut-highlight','67 %');
 await click('badge');
 await p.select('#badge-position','center');
 await p.select('#badge-shape','pill');
 await p.select('#badge-animation','fade');
 await p.evaluate(()=>{
   for(const [key,val] of Object.entries({opacity:55,border:'#52ffc8',background:'#093641'})) {
     const input=$('#badge-'+key);
     input.value=val;
     input.dispatchEvent(new Event('input'));
   }
 });
 await p.evaluate(()=>{
   const set=(key,value)=>{
     const element=$('.type-row[data-role="highlight"] '+key);
     element.value=value;
     element.dispatchEvent(new Event('input',{bubbles:true}));
   };
   set('[type=color]','#00ff00');
   set('[type=range]',135);
   if(META.fonts.length) set('select',META.fonts[0]);
 });

 await p.click('#type-save');
 await p.waitForFunction(()=>$('#cut-stage strong')?.style.color==='rgb(0, 255, 0)',{timeout:2500});
 assert.equal(await p.evaluate(()=>payload().options.typography.highlight.size),135);
 assert.equal(await p.evaluate(()=>$('.s-hl').value),'67 %');
 assert.equal(await p.evaluate(()=>$('#cut-stage strong').style.borderRadius),'999px');
 assert.equal(await p.evaluate(()=>payload().options.typography.highlight.opacity),55);

 await click('test');
 await p.waitForSelector('.cut-outgoing[data-effect="fade"]',{timeout:3000});
 await p.waitForFunction(()=>$('#cut-play').textContent.includes('Lire'),{timeout:4000});
 await p.click('.cut-clip[data-part="0"]');
 await click('render');
 await p.waitForFunction(()=>document.querySelector('#cut-film').readyState>=1,{timeout:25000}).catch(async err=>{console.log(await p.evaluate(()=>[$('#toast').textContent,$('#cut-info').textContent]));throw err});
 await click('play');await p.waitForFunction(()=>document.querySelector('#cut-film').currentTime>.2);await click('play');
 console.log('video OK',await p.evaluate(()=>[$('#cut-seek').max,$('#cut-film').duration]));
 assert.ok(await p.evaluate(()=>Math.abs(Number($('#cut-seek').max)-$('#cut-film').duration)<.1));
 await p.evaluate(()=>{
   const clips=$$('.cut-clip'),dataTransfer=new DataTransfer();
   for(const [i,event] of [[0,'dragstart'],[2,'dragover'],[2,'drop'],[0,'dragend']]) clips[i].dispatchEvent(new DragEvent(event,{dataTransfer,bubbles:true,cancelable:true}));
 });
 assert.equal(await p.evaluate(()=>state.slides[2].duration),resized);
 await p.select('#cut-motion','out');
 assert.equal(await p.evaluate(()=>state.slides[2].motion),'out');
 await p.setViewport({width:1920,height:1080});
 await click('narrate');await click('music');
 await p.evaluate(async()=>{
   if (!state.options.music || state.options.mode!=='voice') throw new Error('Options audio');
   Object.assign(state.options,{music_track:'',music_asset:''});
   state.lang='fr';state.slides[0].duration=14;
   state.slides[0].text="Bonjour, voici le journal de Madagascar.";
   const canvas=document.createElement('canvas');
   const blob=await new Promise(resolve=>canvas.toBlob(resolve));
   [state.slides[0].media]=await uploadFiles([new File([blob],'test.png',{type:'image/png'})]);
   if(!state.slides[0].media) throw new Error('Import image');
   saveDraft();showTab('cut');
 });
 await p.click('.cut-clip[data-part="0"]');
 assert.ok(await p.$eval('#cut-scroll',e=>e.clientWidth>1800));
 await p.keyboard.press('Space');
 const report=()=>p.evaluate(()=>[$('#cut-info').textContent,tracks.map(a=>[a.src.slice(0,50),a.currentTime,a.duration,a.paused,a.error?.message])]);
 try { await p.waitForFunction(()=>tracks.some(a=>a.src.includes('/api/') && a.currentTime>.1 && !a.paused) &&
   (!META.voices.some(g=>g.engine==='piper' && g.available && g.voices.some(v=>v.ready && v.enabled && v.lang==='fr' && !v.manual)) ||
   tracks.some(a=>a.src.startsWith('blob:') && a.currentTime>.1)),{timeout:15000}); }
 finally {console.log(await report())}
 await p.keyboard.press('Space');
 assert.ok(await p.evaluate(()=>tracks.every(a=>a.paused)));
 await p.keyboard.press('m');
 assert.equal(await p.$eval('#cut-sound',e=>e.getAttribute('aria-pressed')),'true');
 await p.keyboard.press('m');
 const beforePause=await p.$eval('#cut-seek',e=>Number(e.value));
 await p.keyboard.press('Space');
 await p.waitForFunction(t=>Number($('#cut-seek').value)>t+.15 && tracks.some(a=>!a.paused),{},beforePause);
 await p.keyboard.press('Space');
 assert.ok(await p.evaluate(()=>tracks.every(a=>a.paused)));
 await p.evaluate(()=>showTab("create"));
 await p.evaluate(()=>{
   if (state.options.subtitles) $("#subtitles").click();
   $("#karaoke").click();
 });
 assert.ok(await p.evaluate(()=>payload().options.karaoke && payload().options.subtitles));
 await p.evaluate(async()=>{await flushProject();});
 assert.equal(await p.evaluate(async()=> (await api(studioApi+'/projects/'+project.id)).data.options.typography.highlight.color),'#00ff00');
 const destinations={languages:'create',voices:'settings',brand:'settings',planning:'news',usage:'studio',cut:'cut'};
 for(const [jump,tab] of Object.entries(destinations)){
   await p.click('#tools-nav summary');
   await p.click('[data-jump='+jump+']');
   assert.equal(await p.evaluate(()=>$('.tab-page.active').id),'tab-'+tab);
 }
 if (process.env.AC_CAPTURE) {
   await p.setViewport({width:1440,height:990});
   await p.evaluate(()=>{
     state.title='Journal de Madagascar';
     state.slides=['Antananarivo','Océan Indien','Culture'].map((title,i)=>newSlide(null,{title,
       text:['Bienvenue dans le journal de Madagascar.','Direction la côte est pour notre reportage.','Découvrons les artistes de la semaine.'][i],
       highlight:i?'':'67,3 %',duration:6,transition:i?'':'fade'}));
     Object.assign(state.options,{intro:true,outro:true,music:true,mode:'voice',transitions:'random',
       typography:{highlight:{size:130,color:'#fff9e8',position:'center',background:'#061831',border:'#ffbf3e',opacity:65}}});
     renderSlides();saveDraft();showTab('cut');
   });
   await p.click('.cut-clip[data-part="1"]');
   await p.waitForFunction(()=>!$('#toast').classList.contains('show'),{timeout:5000}).catch(()=>{});
   await p.screenshot({path:'/tmp/ac-newcut.png'});
   await click('style');
   await p.screenshot({path:'/tmp/ac-style.png'});
   await p.click('#type-cancel');
 }
 await p.setViewport({width:390,height:800});
 assert.ok(await p.evaluate(()=>document.body.scrollWidth<=innerWidth));
 assert.deepEqual(errors,[]);
 }finally{await b.close()}
})()
