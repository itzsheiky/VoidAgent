"""Small presentation APIs; file execution and permissions stay in the existing registry."""
import json
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class ConversationEdit(BaseModel):
    model_config=ConfigDict(extra='forbid')
    session:str=Field(min_length=1,max_length=100)
    title:str|None=Field(default=None,min_length=1,max_length=100)
    archived:bool|None=None


def attach(app,settings,store,policy):
    @app.get('/api/liquid/recent')
    async def recent():
        rows=store.conversations()
        with store._connect() as db:
            for row in rows:
                item=db.execute('SELECT content FROM messages WHERE session=? ORDER BY id DESC LIMIT 1',(row['session'],)).fetchone()
                row['preview']=' '.join(item[0].split())[:120] if item else ''
        return {'conversations':rows}

    @app.post('/api/liquid/conversation')
    async def edit_conversation(value:ConversationEdit):
        with store._connect() as db:
            db.execute('INSERT OR IGNORE INTO conversation_meta(session) VALUES (?)',(value.session,))
            if value.title is not None:
                db.execute('UPDATE conversation_meta SET title=? WHERE session=?',(value.title,value.session))
            if value.archived is not None:
                db.execute('UPDATE conversation_meta SET archived=? WHERE session=?',(int(value.archived),value.session))
        return {'saved':True,'recoverable':True}

    @app.get('/api/liquid/archived')
    async def archived():
        with store._connect() as db:
            rows=db.execute("SELECT p.session, COALESCE(p.title,(SELECT content FROM messages m WHERE m.session=p.session AND role='user' ORDER BY id LIMIT 1),'Conversation') FROM conversation_meta p WHERE archived=1").fetchall()
        return {'conversations':[{'session':sid,'title':title[:100]} for sid,title in rows]}

    @app.get('/api/liquid/preview')
    async def preview(path:str):
        from fastapi.responses import FileResponse
        try:
            target=policy.workspace_path(path)
            if target.suffix.lower() not in {'.png','.jpg','.jpeg'} or target.stat().st_size>8_000_000:
                raise ValueError('Preview supports PNG/JPEG images under 8 MB only')
            return FileResponse(target,headers={'Cache-Control':'no-store'})
        except Exception as exc:
            raise HTTPException(400,str(exc))

    @app.get('/api/liquid/memories')
    async def memories(query:str=''):
        with store._connect() as db:
            rows=db.execute('SELECT key,value,updated_at FROM memories WHERE key LIKE ? OR value LIKE ? ORDER BY updated_at DESC LIMIT 200',('%'+query+'%','%'+query+'%')).fetchall()
        return {'items':[{'key':k,'value':v,'updated_at':date} for k,v,date in rows],
                'source':'Local SQLite memories; creation dates and categories are not recorded'}

    @app.get('/api/liquid/files')
    async def files(path:str='.'):
        try:
            actual=policy.workspace_path(path)
            rows=[]
            for item in actual.iterdir():
                policy.workspace_path(str(item))
                stat=item.stat()
                rows.append({'name':item.name,'path':item.relative_to(policy.workspace).as_posix(),
                             'directory':item.is_dir(),'size':stat.st_size,'modified':stat.st_mtime})
            return {'path':path,'entries':sorted(rows,key=lambda r:(not r['directory'],r['name'].lower()))[:1000]}
        except Exception as exc:
            raise HTTPException(400,str(exc))

    @app.get('/api/liquid/tasks')
    async def tasks():
        with store._connect() as db:
            rows=db.execute('SELECT id,title,status,started,duration_ms,tools FROM ui_tasks ORDER BY started DESC LIMIT 100').fetchall()
        return {'tasks':[dict(id=i,title=t,status=s,started=d,duration_ms=ms,tools=json.loads(tools or '[]')) for i,t,s,d,ms,tools in rows]}

    @app.get('/api/liquid/media')
    async def media():
        import asyncio
        browser=app.state.shared_tools.browser
        if browser.page is None:
            return {'available':False,'status':'Unavailable','reason':'No agent browser session is open'}
        def read():
            browser._ensure()
            return browser.page.evaluate('''() => {const m=document.querySelector('video,audio');
                const title=document.title; const artist=document.querySelector('#owner #channel-name, .ytp-title-channel')?.textContent?.trim()||null;
                if(!m)return {available:false,title,url:location.href,status:'Unavailable',reason:'No HTML media player on the current tab'};
                return {available:true,title,artist,url:location.href,paused:m.paused,ended:m.ended,current_time:m.currentTime,
                        duration:Number.isFinite(m.duration)?m.duration:null,volume:m.volume,muted:m.muted,ready_state:m.readyState,
                        status:m.paused?'Paused':'Unverified result'};}''')
        try:
            result=await asyncio.to_thread(browser._call,read)
            # Paused=false alone is never proof of active playback.
            if result.get('available') and not result.get('paused'):
                await asyncio.sleep(.35)
                after=await asyncio.to_thread(browser._call,read)
                after['status']='Playing (verified)' if after.get('current_time',0)>result.get('current_time',0) else 'Unverified result'
                return after
            return result
        except Exception as exc:
            return {'available':False,'status':'Unavailable','reason':str(exc)}
