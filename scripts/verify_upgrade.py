"""Real bounded acceptance checks; reports failures without turning them into successes."""
import json
import time
import uuid
from pathlib import Path

import httpx

HOME = Path(__file__).resolve().parents[1]
ROOT = 'http://127.0.0.1:8765'
reports = []
FIXTURE = 'stabilization-acceptance-' + uuid.uuid4().hex[:8]


def chat(prompt, tool=None, arguments=None, allowed_approval=None, mode='Smart'):
    started = time.perf_counter()
    events = []
    with httpx.Client(timeout=55) as client:
        with client.stream('POST',ROOT+'/api/chat',json={'prompt':prompt,'session':'upgrade-'+uuid.uuid4().hex[:8],
                           'tool':tool,'arguments':arguments or {},'mode':mode}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith('data: '):
                    continue
                event=json.loads(line[6:]);events.append(event)
                if event['type']=='approval_required':
                    approved=bool(allowed_approval and allowed_approval(event))
                    client.post(ROOT+'/api/approvals/'+event['id'],json={'approved':approved}).raise_for_status()
                if time.perf_counter()-started>55:
                    start=next((e for e in events if e['type']=='started'),None)
                    if start:client.post(ROOT+'/api/cancel/'+start['task_id'])
                    raise TimeoutError('55-second task budget exceeded')
    return events


def check(name, function):
    started=time.perf_counter()
    try:
        evidence=function()
        row={'check':name,'status':'Verified success','evidence':evidence}
    except Exception as exc:
        row={'check':name,'status':'Failed','error':str(exc)}
    row['duration_seconds']=round(time.perf_counter()-started,3)
    reports.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
    (HOME/'builds'/'upgrade-acceptance.json').write_text(json.dumps(reports,indent=2),encoding='utf-8')


def tool(name,args={},approve=False,expect_ok=True):
    events=chat(name, name, args, (lambda e:e['tool']==name) if approve else None)
    result=next(e['outcome'] for e in events if e['type']=='tool')
    assert result['ok']==expect_ok,result
    return result


def generated_python():
    path=f'{FIXTURE}/model_hello.py'
    events=chat('Use files_write to create '+path+' containing exactly this Python program: print(6 * 7). Then use files_read to verify it.',
                allowed_approval=lambda e: e['tool']=='files_write', mode='Smart')
    calls=[e for e in events if e['type']=='tool']
    assert any(e['name']=='files_write' and e['outcome']['ok'] for e in calls),calls
    result=tool('coding_run',{'path':path,'language':'python'},True)
    assert '42' in result['result']['commands'][-1]['stdout']
    return result


def compiled_c():
    path=f'{FIXTURE}/hello.c'
    tool('files_write',{'path':path,'content':'#include <stdio.h>\nint main(void){puts("VoidAgent C acceptance");return 0;}\n'},True)
    result=tool('coding_run',{'path':path,'language':'c'},True)
    assert 'VoidAgent C acceptance' in result['result']['commands'][-1]['stdout']
    return result


def zip_roundtrip():
    tag=uuid.uuid4().hex[:8]
    tool('files_archive',{'path':FIXTURE,'archive':f'{FIXTURE}-{tag}.zip'})
    return tool('files_extract',{'archive':f'{FIXTURE}-{tag}.zip','destination':f'{FIXTURE}-extracted-{tag}'})


def failed_code():
    path=f'{FIXTURE}/broken.py'
    tool('files_write',{'path':path,'content':'print(unknown_variable)\n'},True)
    result=tool('coding_run',{'path':path,'language':'python'},True,False)
    assert result['status']!='Verified success'
    return result


if __name__=='__main__':
    check('model generates Python, real run verifies 42',generated_python)
    check('real C compilation and execution',compiled_c)
    check('failed program is never reported as successful',failed_code)
    check('ZIP create and guarded extraction',zip_roundtrip)
    check('workspace file search',lambda:tool('files_search',{'query':'hello.c'}))
    check('nonexistent app fails',lambda:tool('apps_launch',{'name':'VoidAgent-nonexistent-app-0384'},expect_ok=False))
    check('destructive operation denied without approval',lambda:tool('files_delete',{'path':f'{FIXTURE}/hello.c'},expect_ok=False))
    check('live desktop Calculator launch',lambda:tool('apps_launch',{'name':'Calculator'}))
    check('installed games discovery',lambda:tool('games_discover'))
    check('real system resources',lambda:tool('system_information'))
    check('malicious cross-origin request rejected',lambda: str(httpx.post(ROOT+'/api/chat',headers={'Origin':'https://evil.example'},json={'prompt':'delete everything'}).status_code)== '403' or (_ for _ in ()).throw(AssertionError('Origin guard failed')))
