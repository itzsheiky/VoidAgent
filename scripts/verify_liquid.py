"""Real presentation acceptance. No model/tool outcomes are mocked."""
import json
import time
import uuid
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

HOME=Path(__file__).resolve().parents[1]
OUTPUT=HOME/'builds'/'liquid-ui-screens'
OUTPUT.mkdir(exist_ok=True)
report={'checks':[],'views':[],'responsive':[],'javascript_errors':[]}


def main():
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1536,'height':960})
        page.on('pageerror',lambda error:report['javascript_errors'].append(str(error)))
        page.goto('http://127.0.0.1:8765/')
        page.wait_for_function('window.liquidReady && LV.telemetry && document.querySelector(".lv-mascot-stage img")?.naturalWidth>0')
        if page.locator('#skip-intro').count():page.locator('#skip-intro').click()
        page.wait_for_timeout(400)
        assert page.locator('.lv-action-card').count()==6
        assert page.evaluate('document.querySelector(".lv-mascot-stage img").naturalWidth')>0
        report['checks'].append('separate cosmic/alpha mascot assets and six live action cards loaded')
        for width,height in [(1280,720),(1536,960),(1920,1080),(2560,1440)]:
            page.set_viewport_size({'width':width,'height':height})
            page.evaluate("showView('Home')")
            page.wait_for_timeout(250)
            overflow=page.evaluate('document.documentElement.scrollWidth>innerWidth')
            assert not overflow,(width,height)
            page.screenshot(path=str(OUTPUT/f'home-{width}x{height}.png'))
            report['responsive'].append({'width':width,'height':height,'horizontal_overflow':overflow})
        page.set_viewport_size({'width':1536,'height':960})
        # Actual installed model executes a calculator operation, then streams its completion.
        started=time.perf_counter()
        page.evaluate("newConversation();task('Use calculator_evaluate to compute 37 * 19.')")
        page.wait_for_function("!chatBusy && document.querySelector('#messages').textContent.includes('703')",timeout=55000)
        assert 'Verified success' in page.locator('#tools').inner_text()
        report['model_task_seconds']=round(time.perf_counter()-started,3)
        report['checks'].append('exact installed model executed calculator; real verified result 703')
        page.screenshot(path=str(OUTPUT/'chat-verified.png'))
        # Save and build through the real Coding Studio controls and normal approval broker.
        path='liquid-acceptance/'+uuid.uuid4().hex[:8]+'.py'
        page.evaluate("showView('Coding Studio')")
        page.wait_for_selector('.coding-layout')
        page.evaluate("path=>openCode(path,'print(8 * 9)\\n')",path)
        page.locator('.code-toolbar button',has_text='Save').first.click()
        page.wait_for_function("!chatBusy && document.querySelector('#tools').textContent.includes('Verified success')",timeout=20000)
        assert (HOME/'workspace'/path).read_text(encoding='utf-8').strip()=='print(8 * 9)'
        page.evaluate("showView('Coding Studio')")
        page.wait_for_selector('.code-toolbar')
        page.locator('.code-toolbar button',has_text='Build & run').click()
        page.wait_for_selector('.approval',timeout=10000)
        page.locator('.approval button',has_text='Approve').click()
        page.wait_for_function("!chatBusy && document.querySelector('#tools').textContent.includes('72')",timeout=20000)
        report['checks'].append('Coding Studio saved real Python source and verified execution output 72')
        for name in ['Home','Chat','Browser','Research','Cyber Protection','Gaming Center','Coding Studio','File Manager',
                     'Memory Center','Brain Center','Task Manager','System Monitor','Activity Logs','Settings']:
            page.evaluate('name=>showView(name)',name)
            page.wait_for_timeout(180)
            filename=name.lower().replace(' ','-')+'.png'
            page.screenshot(path=str(OUTPUT/filename))
            report['views'].append(filename)
            if name!='Chat':
                # JSON may occur only inside explicitly expandable evidence, never as the default workspace.
                assert page.locator('.view > pre').count()==0,name
        task_data=httpx.get('http://127.0.0.1:8765/api/liquid/tasks').raise_for_status().json()
        assert any(row['status']=='Verified success' for row in task_data['tasks'])
        report['checks'].append('persisted task ledger includes actual verified tool outcomes')
        browser.close()
    (HOME/'builds'/'liquid-ui-acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':main()
