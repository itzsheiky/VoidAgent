/* VoidAgent Enhanced Voice & Protection Engine
   Faster-Whisper small.en with RTX 4050 CUDA acceleration, adaptive VAD, and verified execution. */
let voiceSessionActive=false,voiceBusy=false,voiceSpeaking=false,lastVoiceResult='',voiceApprovalPending=false,voiceMeterTimer=null;
let lastToolOutcome=null,lastToolName=null;

const captureIndicator=el('div','capture-indicator hide','Capturing one selected frame…');
captureIndicator.setAttribute('role','status');document.body.append(captureIndicator);

const headerVoice=lvButton('Voice','mic',()=>lvToggleVoice());
headerVoice.title='Start or stop microphone listening from any page';
premiumHeader.append(headerVoice);

api('voice/status').then(result=>{headerVoice.disabled=!result.available}).catch(()=>{headerVoice.disabled=true});

function voiceLabel(value){
    for(const control of [voice,headerVoice]){
        if(!control)continue;
        const span=control.querySelector('span');
        if(span)span.textContent=value;
        control.setAttribute('aria-label',value);
        control.classList.toggle('voice-listening',/Listening/.test(value));
        control.classList.toggle('voice-speaking',/Speaking/.test(value));
        control.classList.toggle('voice-error',/Error/.test(value));
    }
    if(/Listening/.test(value))window.agentState='listening';
    else if(/Processing|Working/.test(value))window.agentState='thinking';
    else if(/Speaking/.test(value))window.agentState='speaking';
    else if(/Error/.test(value))window.agentState='error';
    else if(!activeTask)window.agentState='idle';
}

async function speakVoice(value,barge=false){
    if(!value)return;
    voiceSpeaking=true;
    voiceLabel('Speaking · tap to stop');
    let finished=false;
    const speechText=String(value).replace(/```[\s\S]*?```/g,' [code block] ').slice(0,1000);
    const speechPromise=api('speak',{text:speechText});

    if(barge&&voiceSessionActive){
        speechPromise.then(()=>{finished=true;api('voice/stop',{kind:'listen'}).catch(()=>{})},
                              ()=>{finished=true;api('voice/stop',{kind:'listen'}).catch(()=>{})});
        while(!finished&&voiceSessionActive&&voiceSpeaking){
            const heard=await listenVoice(true);
            const phrase=(heard.text||'').trim().toLowerCase().replace(/[.!?]$/,'');
            if(heard.status==='recognized'&&heard.confidence>=.6&&
               ['stop','stop speaking','stop reading','be quiet','quiet','void stop','cancel'].includes(phrase)){
                await api('voice/stop',{kind:'speak'});
                break;
            }
        }
    }

    try{
        return await speechPromise;
    }finally{
        voiceSpeaking=false;
        voiceLabel(voiceSessionActive?'Listening…':'Voice');
    }
}

async function listenVoice(interrupt=false){
    voiceBusy=true;
    voiceLabel(interrupt?'Speaking · say stop':'Listening…');
    startVoiceMeter();
    try{
        return await api('voice/listen',{});
    }finally{
        voiceBusy=false;
        stopVoiceMeter();
    }
}

function stopVoiceMeter(){
    if(voiceMeterTimer){
        clearInterval(voiceMeterTimer);
        voiceMeterTimer=null;
    }
}

function startVoiceMeter(){
    stopVoiceMeter();
    voiceMeterTimer=setInterval(async()=>{
        try{
            const level=await api('voice/level');
            const bar=document.querySelector('#voice-meter-fill'),label=document.querySelector('#voice-meter-value');
            const pct=Math.round(Math.max(0,Math.min(1,(level.rms||0)*10))*100);
            if(bar)bar.style.width=pct+'%';
            if(label)label.textContent=pct+'%';
        }catch{}
    },100);
}

async function stopVoice(){
    voiceSessionActive=false;
    voiceSpeaking=false;
    await api('voice/stop',{}).catch(()=>{});
    voiceLabel('Voice');
}

async function confirmVoice(question){
    await speakVoice(question+' Say approve or deny.');
    const answer=await listenVoice();
    const phrase=(answer.text||'').trim().toLowerCase().replace(/[.!?]$/,'');
    return answer.status==='recognized'&&answer.confidence>=.6&&
           ['approve','yes approve','confirm','yes confirm','yes','allow'].includes(phrase);
}

function approvalDescription(event){
    const a=event.arguments||{},name=event.tool.replaceAll('_',' ');
    if(event.tool==='terminal_execute')return 'Run command: '+String(a.command||'').slice(0,240)+'?';
    if(event.tool==='browser_fill')return 'Fill field '+String(a.label||'')+' with '+String(a.value||'').length+' characters?';
    if(event.tool==='desktop_type_text')return 'Type text into window '+String(a.title||'')+'?';
    if(event.tool==='apps_launch')return 'Launch application '+String(a.name||'')+'?';
    if(event.tool==='desktop_close_application')return 'Close window '+String(a.title||'')+'?';
    if(a.path)return name+' for file '+String(a.path).slice(0,220)+'?';
    if(a.url)return name+' at '+String(a.url).slice(0,220)+'?';
    if(a.name||a.title)return name+' for '+String(a.name||a.title).slice(0,220)+'?';
    return name+'?';
}

async function captureSelected(selection,handle,prompt){
    captureIndicator.classList.remove('hide');
    captureIndicator.textContent='Capturing selected '+(selection==='screen'?'screen':'window')+' frame…';
    try{
        const frame=await api('capture/frame',{selection,handle});
        captureIndicator.textContent='Analyzing frame from '+frame.target+'…';
        window.nextToolData={images:[frame.image]};
        const query=prompt||'Describe what is visible in this capture and highlight any notable items.';
        await (voiceSessionActive?sendWithVoiceInterrupt(query):send(query));
        return frame;
    }finally{
        captureIndicator.classList.add('hide');
    }
}

async function chooseCapture(){
    const listing=await api('capture/windows'),dialog=document.createElement('dialog');
    dialog.className='lv-dialog';
    dialog.append(el('h3','','Analyze screen or window'),el('p','','Capture is local and private. Only one frame is analyzed without saving.'));
    const select=document.createElement('select');
    select.setAttribute('aria-label','Capture target');
    select.add(new Option('Primary screen','screen'));
    for(const row of listing.windows||[])select.add(new Option(row.title+' · '+row.process_id,'window:'+row.handle));
    dialog.append(
        select,
        lvButton('Capture and analyze','image',async()=>{
            const value=select.value;
            dialog.close();dialog.remove();
            try{
                await captureSelected(value==='screen'?'screen':'window',value==='screen'?null:Number(value.split(':')[1]));
            }catch(error){toast(error.message)}
        }),
        lvButton('Cancel','close',()=>{dialog.close();dialog.remove()})
    );
    document.body.append(dialog);
    dialog.showModal();
}

async function sendWithVoiceInterrupt(text){
    let finished=false;
    lastToolOutcome=null;
    lastToolName=null;
    const work=send(text);
    work.then(()=>{finished=true;api('voice/stop',{kind:'listen'}).catch(()=>{})},
              ()=>{finished=true;api('voice/stop',{kind:'listen'}).catch(()=>{})});

    while(!finished&&voiceSessionActive){
        if(voiceApprovalPending){
            await new Promise(resolve=>setTimeout(resolve,200));
            continue;
        }
        let heard;
        try{heard=await listenVoice()}catch{break}
        const phrase=(heard.text||'').trim().toLowerCase().replace(/[.!?]$/,'');
        if(heard.status==='recognized'&&heard.confidence>=.6&&
           ['stop task','cancel task','stop generation','stop the task','abort'].includes(phrase)){
            if(activeTask)await fetch('/api/cancel/'+activeTask,{method:'POST'});
            break;
        }
    }
    await work;
}

const captureButton=lvButton('Screen','image',()=>chooseCapture().catch(error=>toast(error.message)));
captureButton.title='Select screen or window for local vision analysis';
composerToolbar.insertBefore(captureButton,voice);

/* Voice command dispatcher: maps speech to all VoidAgent features with verification */
async function dispatchVoice(phrase){
    const text=phrase.trim().replace(/[.!?]$/,'');
    const lower=text.toLowerCase();

    // 1. Session control & Interruption
    if(/^(stop|stop listening|go to sleep|void stop|sleep)$/.test(lower)){
        await stopVoice();
        return 'Stopped listening.';
    }
    if(/^(stop (the |my )?(current )?(task|generation)|cancel task|cancel)$/.test(lower)){
        if(activeTask)await fetch('/api/cancel/'+activeTask,{method:'POST'});
        return activeTask?'Task cancellation requested.':'No task is currently running.';
    }
    if(/^(stop speaking|stop reading|be quiet|quiet)$/.test(lower)){
        await api('voice/stop',{kind:'speak'});
        return 'Speech stopped.';
    }
    if(/^(new chat|new conversation|clear chat)$/.test(lower)){
        newConversation();
        await lvNavigate('Chat');
        return 'Started a new conversation.';
    }
    if(/^(read (the )?last (answer|response)|repeat (the )?last (answer|response))$/.test(lower)){
        return lastVoiceResult||'There is no completed response to repeat.';
    }

    // 2. Settings & Voice Modes
    const modeChoice=lower.match(/^(?:set|switch to|start) (?:microphone |voice )?(push to talk|wake word|continuous listening)(?: mode)?$/)?.[1];
    if(modeChoice){
        const selected=modeChoice==='wake word'?'wake':modeChoice==='continuous listening'?'continuous':'push';
        if(selected==='continuous'&&!await confirmVoice('Keep microphone continuously listening for successive commands?')){
            return 'Continuous listening was not enabled.';
        }
        await savePreference('voice_mode',selected);
        return 'Microphone mode set to '+modeChoice+'.';
    }
    if(/^(enable|disable) spoken responses$/.test(lower)){
        const en=lower.startsWith('enable');
        await savePreference('voice',en);
        return en?'Spoken responses enabled.':'Spoken responses disabled.';
    }
    if(/^(enable|disable) windows startup$/.test(lower)){
        const en=lower.startsWith('enable');
        if(!await confirmVoice((en?'Enable':'Disable')+' VoidAgent startup with Windows?'))return 'Startup setting unchanged.';
        await api('startup',{enabled:en});
        return 'Windows startup '+(en?'enabled.':'disabled.');
    }

    // 3. Navigation across all pages
    const pages={
        'home':'Home','chat':'Chat','browser':'Browser','research':'Research',
        'coding studio':'Coding Studio','coding':'Coding Studio','files':'File Manager',
        'file manager':'File Manager','protection':'Cyber Protection','cyber protection':'Cyber Protection',
        'games':'Gaming Center','gaming center':'Gaming Center','memory':'Memory Center',
        'brain':'Brain Center','tasks':'Task Manager','system monitor':'System Monitor',
        'settings':'Settings','activity':'Activity Logs'
    };
    const pageMatch=lower.match(/^(?:open|show|go to) (.+)$/)?.[1];
    if(pageMatch&&pages[pageMatch]){
        await lvNavigate(pages[pageMatch]);
        return 'Opened '+pages[pageMatch]+'.';
    }

    // 4. Image & Screen Analysis
    if(/^analy[sz]e (?:the )?(?:primary )?screen$/.test(lower)||/^capture (?:the )?screen$/.test(lower)){
        if(!await confirmVoice('Capture the primary screen once for local vision analysis?'))return 'Screen capture cancelled.';
        await captureSelected('screen',null);
        return lastVoiceResult||'Screen analysis complete.';
    }
    const winTarget=lower.match(/^(?:analy[sz]e|capture) window (.+)$/)?.[1];
    if(winTarget){
        const listing=await api('capture/windows');
        const matches=(listing.windows||[]).filter(r=>r.title.toLowerCase().includes(winTarget));
        if(matches.length===0)return 'Could not find a window matching '+winTarget+'.';
        if(!await confirmVoice('Capture window '+matches[0].title+' once?'))return 'Window capture cancelled.';
        await captureSelected('window',matches[0].handle);
        return lastVoiceResult||'Window analysis complete.';
    }

    // 5. Cybersecurity & Downloads Monitoring
    if(/^(start|enable) (?:downloads?|download) monitoring$/.test(lower)){
        if(!await confirmVoice('Enable local Downloads folder monitoring?'))return 'Monitoring remains off.';
        const result=await api('protection/monitor',{enabled:true});
        return result.enabled?'Downloads monitoring enabled.':'Downloads monitoring could not be started.';
    }
    if(/^(stop|disable) (?:downloads?|download) monitoring$/.test(lower)){
        await api('protection/monitor',{enabled:false});
        return 'Downloads monitoring stopped.';
    }
    if(/^(check (?:my )?downloads(?: folder)?|check downloads)$/.test(lower)){
        await lvNavigate('Cyber Protection');
        if(typeof currentCyberTab !== 'undefined'){ currentCyberTab = 'Download Protection'; const c = document.querySelector('.cyber-content'); if(c) renderActiveCyberTab(c); }
        return 'Checking Downloads protection status.';
    }
    if(/^(show (?:suspicious )?network connections|check network)$/.test(lower)){
        await lvNavigate('Cyber Protection');
        if(typeof currentCyberTab !== 'undefined'){ currentCyberTab = 'Network Monitor'; const c = document.querySelector('.cyber-content'); if(c) renderActiveCyberTab(c); }
        return 'Showing active network connections.';
    }
    if(/^(check (?:my )?firewall|check (?:windows )?security(?: health)?)$/.test(lower)){
        await lvNavigate('Cyber Protection');
        if(typeof currentCyberTab !== 'undefined'){ currentCyberTab = 'System Health'; const c = document.querySelector('.cyber-content'); if(c) renderActiveCyberTab(c); }
        return 'Checking Windows Defender and Firewall status.';
    }
    if(/^(explain (?:the )?latest security alert|show latest alert)$/.test(lower)){
        const mon = await api('protection/monitor');
        if(mon && mon.alerts && mon.alerts.length){
            const last = mon.alerts[mon.alerts.length - 1];
            return `Latest alert for ${last.name}: ${last.findings.join('; ')}.`;
        }
        return 'No suspicious security alerts have been recorded.';
    }
    if(/^(generate (?:a )?security report|export security report)$/.test(lower)){
        const rep = await api('security/report?format=markdown');
        return `Security report generated. ${rep.report.slice(0, 200)}... Check Incident History to export.`;
    }

    // 6. Direct command dispatch with verification
    if(activeTask)return 'A task is currently running. Say stop task to interrupt or wait for completion.';

    lastVoiceResult='';
    await sendWithVoiceInterrupt(text);

    // Verify actual outcome
    if(lastToolOutcome){
        if(lastToolOutcome.ok===false){
            return (lastToolName||'Action')+' encountered an issue: '+(lastToolOutcome.error||'Verification failed.');
        }
    }
    return lastVoiceResult||'Action executed.';
}

/* Voice listening loop */
async function voiceLoop(){
    let mode=prefs.voice_mode||'push';
    do{
        const heard=await listenVoice();
        if(!voiceSessionActive)break;

        if(heard.status==='no_speech'){
            if(mode==='push'){
                toast(heard.message||'No speech detected. Check microphone in Settings.');
                break;
            }
            continue;
        }

        if(heard.status!=='recognized'){
            const err=heard.error||heard.message||'Check microphone selection and model status.';
            toast((heard.status||'Voice error').replaceAll('_',' ')+': '+err);
            if(mode==='push')break;
            continue;
        }

        let phrase=(heard.text||'').trim();
        if(!phrase){
            if(mode==='push')toast('No words recognized.');
            break;
        }

        // Show recognized transcript immediately in chat before dispatching
        const transcript=document.createElement('div');
        transcript.className='voice-transcript';
        transcript.setAttribute('role','status');
        const computeBadge=heard.compute==='cuda'?'⚡ RTX 4050':'💻 CPU';
        transcript.innerHTML='<strong>🎙️ Heard:</strong> '+escapeHtml(phrase)+' <small class="dim">('+computeBadge+' · '+Math.round((heard.confidence||0)*100)+'%)</small>';
        messages.append(transcript);
        messages.scrollTop=messages.scrollHeight;

        // A recognizer can return words for ambient noise. Do not dispatch an
        // uncertain transcript as a desktop command. Approvals use a stricter gate.
        if(Number(heard.confidence||0)<.5){
            toast('Speech was unclear ('+Math.round((heard.confidence||0)*100)+'%). Please try again or type the command.');
            if(mode==='push')break;
            continue;
        }

        // Wake word handling
        if(mode==='wake'){
            if(!/^stop listening[.!?]?$/i.test(phrase)){
                const match=phrase.match(/^(?:hey |okay )?void[ ,]+(.+)$/i);
                if(!match)continue;
                phrase=match[1];
            }
        }

        voiceLabel('Processing…');
        try{
            const answer=await dispatchVoice(phrase);
            if(answer&&voiceSessionActive)await speakVoice(answer,true);
        }catch(error){
            toast(error.message||'Voice command failed');
            if(voiceSessionActive)await speakVoice('The command failed: '+error.message);
        }

        mode=prefs.voice_mode||'push';
        if(mode==='push')break;
    }while(voiceSessionActive);

    voiceSessionActive=false;
    voiceLabel('Voice');
}

function escapeHtml(str){
    return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

async function lvToggleVoice(){
    if(voiceSpeaking){
        await api('voice/stop',{kind:'speak'});
        voiceSpeaking=false;
        voiceLabel(voiceSessionActive?'Listening…':'Voice');
        return;
    }
    if(voiceSessionActive){
        await stopVoice();
        return;
    }
    voiceSessionActive=true;
    voiceLabel('Listening…');
    voiceLoop().catch(error=>{
        voiceSessionActive=false;
        voiceLabel('Error');
        toast(error.message);
    });
}

const voiceBaseEvents=onEvent;
onEvent=e=>{
    voiceBaseEvents(e);
    if(e.type==='tool'){
        lastToolOutcome=e.outcome;
        lastToolName=e.name;
    }
    if(e.type==='complete')lastVoiceResult=e.result||'';
    if(e.type==='approval_required'&&voiceSessionActive&&!voiceApprovalPending){
        voiceApprovalPending=true;
        confirmVoice('Approval needed. '+approvalDescription(e))
            .then(approved=>api('approvals/'+e.id,{approved}))
            .catch(()=>api('approvals/'+e.id,{approved:false}).catch(()=>{})
            ).finally(()=>{voiceApprovalPending=false});
    }
    if(e.type==='complete'&&prefs.voice&&!voiceSessionActive&&e.result){
        speakVoice(e.result).catch(error=>toast(error.message));
    }
};

/* Browser Page Enhancements */
const browserPageBase=liquidViews.Browser;
liquidViews.Browser=async()=>{
    await browserPageBase();
    const query=document.createElement('input');
    query.placeholder='Search video on YouTube';
    query.setAttribute('aria-label','Video search query');
    lvActionRow(
        query,
        lvButton('Open first video','play',()=>{
            if(query.value.trim())runTool('browser_first_video',{query:query.value.trim()});
        }),
        ...[['Play','play'],['Pause','pause'],['Resume','resume'],['Mute','mute']].map(([label,action])=>
            lvButton(label,'play',()=>runTool('music_control',{action}))
        )
    );
    panel.append(el('p','dim','Direct YouTube playback and browser media controls with verified playback progression.'));
};

/* Cyber Protection Page */
liquidViews['Cyber Protection']=async()=>{
    lvHead('Cyber Protection','Local, read-only checks. Results show verifiable evidence; links never open automatically.');
    const monitor=await api('protection/monitor'),box=lvPanel('card');
    box.append(
        el('h3','','Downloads monitoring'),
        el('p','',monitor.enabled?'Actively watching completed Downloads files for warning signs.':'Off until enabled. No background scan running.')
    );
    box.append(lvButton(monitor.enabled?'Stop monitoring':'Enable monitoring','shield',async()=>{
        await api('protection/monitor',{enabled:!monitor.enabled});
        lvNavigate('Cyber Protection');
    }));
    for(const alert of monitor.alerts.slice().reverse()){
        const row=el('div','protection-alert',alert.name+' · '+alert.findings.join('; '));
        row.append(el('small','',' SHA-256 '+alert.sha256));
        box.append(row);
    }
    panel.append(box);

    const check=lvPanel('card protection-card'),path=document.createElement('input');
    path.placeholder='File path in Downloads or VoidAgent workspace';
    path.setAttribute('aria-label','File path to inspect');
    check.append(
        el('h3','','Inspect a file'),
        path,
        lvButton('Check file','shield',()=>{
            if(path.value.trim())runTool('protection_inspect_file',{path:path.value.trim()});
        })
    );
    const cloudRow=el('label','setting-row cloud-consent'),cloud=document.createElement('input');
    cloud.type='checkbox';
    cloudRow.append(cloud,el('span','','Allow Defender’s configured cloud or sample submission for this one scan'));
    check.append(cloudRow);
    check.append(
        lvButton('Approved Defender scan','shield',()=>{
            if(path.value.trim())runTool('protection_defender_scan',{path:path.value.trim(),allow_cloud:cloud.checked});
        }),
        el('p','dim','Defender scans use a custom file scan with remediation disabled. Never run automatically.')
    );
    panel.append(check);

    const qr=lvPanel('card protection-card'),qrPath=document.createElement('input');
    qrPath.placeholder='QR image path in Downloads or workspace';
    qr.append(
        el('h3','','Decode a QR image'),
        qrPath,
        lvButton('Decode without opening','shield',()=>{
            if(qrPath.value.trim())runTool('protection_decode_qr',{path:qrPath.value.trim()});
        })
    );
    panel.append(qr);

    const link=lvPanel('card protection-card'),url=document.createElement('input');
    url.placeholder='Paste a URL for local warning checks';
    link.append(
        el('h3','','Check a link'),
        url,
        lvButton('Inspect link','shield',()=>{
            if(url.value.trim())runTool('protection_check_url',{url:url.value.trim()});
        })
    );
    panel.append(link);
};

/* Settings Page: Real-World Interactive Microphone Test & Device Selection */
const settingsBase=liquidViews.Settings;
liquidViews.Settings=async()=>{
    await settingsBase();

    const row=el('div','setting-row'),mode=document.createElement('select');
    for(const [label,value] of [['Push to talk','push'],['Wake word: Void','wake'],['Continuous listening','continuous']]){
        mode.add(new Option(label,value));
    }
    mode.value=prefs.voice_mode||'push';
    mode.onchange=()=>savePreference('voice_mode',mode.value);
    row.append(el('div','','Microphone mode'),mode);
    panel.append(row);

    const card=lvPanel('card voice-settings');
    card.append(el('h3','','Microphone & Faster-Whisper (RTX 4050 CUDA)'));

    const devices=await api('voice/devices');
    const select=document.createElement('select');
    select.setAttribute('aria-label','Microphone input');
    select.add(new Option('System default microphone',''));

    for(const device of devices.devices||[]){
        const label=device.name+(device.is_default?' ★ (System Default)':'')+' · '+device.default_samplerate+' Hz';
        select.add(new Option(label,String(device.index)));
    }

    const status=await api('voice/status');
    select.value=status.device==null?'':String(status.device);

    const sensitivity=document.createElement('input');
    sensitivity.type='range';sensitivity.min='.1';sensitivity.max='.9';sensitivity.step='.05';
    sensitivity.value=status.sensitivity??.50;

    const timeout=document.createElement('input');
    timeout.type='number';timeout.min='3';timeout.max='45';
    timeout.value=status.speech_timeout??15;

    const meter=el('div','voice-meter');
    meter.append(el('div','voice-meter-fill'));
    meter.id='voice-meter';
    const meterValue=el('span','','0%');
    meterValue.id='voice-meter-value';

    for(const [label,input] of [
        ['Input microphone',select],
        ['Voice sensitivity (higher = quieter speech detected)',sensitivity],
        ['Maximum speech duration (seconds)',timeout]
    ]){
        const r=el('div','setting-row');
        r.append(el('div','',label),input);
        card.append(r);
    }

    const testResultBox=el('div','voice-test-feedback hide');
    testResultBox.style.marginTop='12px';
    testResultBox.style.padding='10px 14px';
    testResultBox.style.borderRadius='10px';
    testResultBox.style.background='rgba(168,85,247,0.12)';
    testResultBox.style.border='1px solid rgba(168,85,247,0.3)';

    card.append(
        meter,
        meterValue,
        lvButton('Save microphone settings','check',async()=>{
            const devVal=select.value===''?null:Number(select.value);
            const saved=await api('voice/configure',{
                device:devVal,
                sensitivity:Number(sensitivity.value),
                speech_timeout:Number(timeout.value)
            });
            Object.assign(prefs,{
                voice_device:saved.device,
                voice_sensitivity:saved.sensitivity,
                voice_speech_timeout:saved.speech_timeout
            });
            toast('Microphone settings saved');
        }),
        lvButton('Interactive Microphone Test','mic',async()=>{
            testResultBox.classList.remove('hide');
            testResultBox.innerHTML='<p>🎙️ <strong>Listening…</strong> Please speak a test sentence (e.g. <em>"Hello VoidAgent, open Notepad"</em>) now.</p>';
            startVoiceMeter();
            try{
                const result=await api('voice/listen',{});
                if(result.status==='recognized'){
                    const computeBadge=result.compute==='cuda'?'⚡ RTX 4050 CUDA':'💻 CPU int8';
                    testResultBox.innerHTML=`
                        <p style="color:#54d6a0;margin:0 0 6px 0">✓ <strong>Microphone & Recognition Verified!</strong></p>
                        <p style="font-size:16px;margin:4px 0"><strong>Heard:</strong> "${escapeHtml(result.text)}"</p>
                        <p class="dim" style="font-size:12px;margin:4px 0">
                            Confidence: ${Math.round((result.confidence||0)*100)}% · Acceleration: ${computeBadge} · Device: ${escapeHtml(result.microphone||'Default')}
                        </p>
                    `;
                    await speakVoice('Microphone test verified. I recognized: '+result.text);
                }else{
                    testResultBox.innerHTML=`
                        <p style="color:#f4c969;margin:0 0 6px 0">⚠️ <strong>No speech recognized</strong></p>
                        <p style="font-size:13px;margin:4px 0">${escapeHtml(result.message||result.error||'Check if microphone is unmuted and right device is selected.')}</p>
                    `;
                }
            }catch(e){
                testResultBox.innerHTML=`<p style="color:#ff647c">❌ Microphone test error: ${escapeHtml(e.message)}</p>`;
            }finally{
                stopVoiceMeter();
            }
        }),
        testResultBox,
        el('p','dim','Faster-Whisper small.en with RTX 4050 CUDA acceleration (float16). Silero VAD, adaptive noise calibration, Indian English tuning, and barge-in echo cancellation enabled.')
    );

    if(devices.error)card.append(el('p','error','Microphone enumeration warning: '+devices.error));
    panel.append(card);
};

/* Brain Center Page */
const brainPageBase=liquidViews['Brain Center'];
liquidViews['Brain Center']=async()=>{
    await brainPageBase();
    const data=await api('brain');
    const card=lvPanel('card');
    card.append(el('h3','','Optional local model routes'));
    const selectors={};
    for(const [key,label] of [['vision_model','Image and screen analysis'],['coding_model','Coding tasks']]){
        const row=el('div','setting-row'),select=document.createElement('select');
        select.add(new Option('Use main model',''));
        for(const name of data.models||[])select.add(new Option(name,name));
        select.value=data.routes?.[key]||'';
        row.append(el('div','',label),select);
        card.append(row);
        selectors[key]=select;
    }
    card.append(
        el('p','dim','Only installed models appear. Selected route is used locally without downloading.'),
        lvButton('Save local routes','check',async()=>{
            try{
                await api('brain/routes',{vision_model:selectors.vision_model.value||null,coding_model:selectors.coding_model.value||null});
                toast('Local routes saved');
            }catch(error){toast(error.message)}
        })
    );
    panel.append(card);
};

/* Coding Studio Enhancements */
const codeEnhanceBase=lvEnhanceCoding;
lvEnhanceCoding=()=>{
    codeEnhanceBase();
    const bar=panel.querySelector('.coding-editor-area .code-toolbar');
    if(!bar||bar.querySelector('.code-revisions'))return;
    const actions=el('span','code-revisions');
    actions.append(
        lvButton('Repository status','code',()=>runTool('coding_repo_status')),
        lvButton('Saved diff','code',()=>{if(activeCodePath)runTool('coding_diff',{path:activeCodePath})}),
        lvButton('Rollback','back',async()=>{
            if(!activeCodePath)return;
            const revision=await lvAsk('Saved revision ID to restore');
            if(revision)runTool('coding_rollback',{path:activeCodePath,revision});
        })
    );
    bar.append(actions);
};

/* Background downloads monitor alert polling */
let knownProtectionAlerts=new Set();
async function pollProtectionAlerts(){
    try{
        const state=await api('protection/monitor');
        for(const alert of state.alerts){
            const key=alert.sha256+'-'+alert.time;
            if(!knownProtectionAlerts.has(key)){
                toast('Suspicious download: '+alert.name+' · '+alert.findings[0]);
                knownProtectionAlerts.add(key);
            }
        }
        const bell=document.querySelector('.top button[title="Actual execution notifications"]');
        if(bell&&state.alerts.length)bell.title=state.alerts.length+' download warning(s) · open Cyber Protection';
    }catch{};
}
pollProtectionAlerts();
setInterval(pollProtectionAlerts,8000);
