"""Bounded acceptance using the real local API, model and rendered web surface."""
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx
from playwright.sync_api import sync_playwright

HOME=Path(__file__).resolve().parents[1]
ROOT='http://127.0.0.1:8765'


def main():
    report={'screens':[], 'checks':[], 'javascript_errors':[]}
    output=HOME/'builds'/'premium-ui-checks';output.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1320,'height':820})
        page.on('pageerror',lambda e:report['javascript_errors'].append(str(e)))
        started=time.perf_counter();page.goto(ROOT);page.wait_for_function('window.premiumReady')
        report['ui_ready_seconds']=round(time.perf_counter()-started,3)
        page.locator('#skip-intro').click();page.wait_for_selector('#intro',state='detached')
        # Real model streaming through the same composer as the native view.
        page.locator('.new-conversation').click()
        page.locator('#prompt').fill('Explain what a GPU does in two short sentences. Use Markdown bold for one phrase.')
        page.locator('#send').click()
        page.wait_for_function("document.querySelectorAll('.message.assistant').length>0",timeout=55000)
        page.wait_for_function("!chatBusy && !activeTask",timeout=55000)
        assert page.locator('.assistant').inner_text().strip()
        assert page.locator('.assistant.rendered').count()
        report['checks'].append('real Qwen response, streaming and final Markdown rendering')
        page.locator('.history-search').fill('GPU')
        page.wait_for_function("[...document.querySelectorAll('.history-title')].some(b=>b.textContent.includes('GPU'))")
        page.locator('.history-item').first.locator('.pin').click()
        page.wait_for_selector('.pin.pinned')
        page.locator('.history-title').first.click()
        page.wait_for_selector('.assistant.rendered')
        report['checks'].append('search, pin and restore actual persisted conversation')
        page.locator('.pin.pinned').first.click()
        page.locator('.history-search').fill('')
        page.screenshot(path=str(output/'conversation.png'))
        # Source is generated as an explicit acceptance fixture; compilation/execution is real.
        source='premium-acceptance/'+uuid4().hex[:8]+'.py'
        page.evaluate("showView('Coding Studio')")
        page.wait_for_selector('.coding-layout')
        page.evaluate("path=>openCode(path,'print(7 * 9)\\n')",source)
        page.locator('.code-toolbar button',has_text='Save').click()
        page.wait_for_function("!chatBusy && !activeTask && document.querySelector('#tools').textContent.includes('Verified success')",timeout=20000)
        assert (HOME/'workspace'/source).read_text(encoding='utf-8').strip()=='print(7 * 9)'
        page.evaluate("showView('Coding Studio')")
        page.wait_for_selector('.coding-layout')
        page.locator('.code-toolbar button',has_text='Build & run').click()
        page.wait_for_selector('.approval')
        page.locator('.approval button',has_text='Approve').click()
        page.wait_for_function("!chatBusy && !activeTask && document.querySelector('#tools').textContent.includes('63')",timeout=20000)
        report['checks'].append('Coding Studio saved and verified actual Python execution output 63')
        for name in ['Command Center','Browser Agent','Coding Studio','Cyber Protection','Gaming Center','File Manager','Task Manager','System Monitor','Memory Center','Brain Center','Activity Logs','Settings','Live Mascot']:
            page.evaluate('name=>showView(name)',name)
            page.wait_for_timeout(200)
            file=name.lower().replace(' ','-')+'.png'
            page.screenshot(path=str(output/file));report['screens'].append(file)
        # Local renderer unit check: markup cannot introduce executable HTML.
        renderer=page.evaluate("() => {const node=document.createElement('div');node.innerHTML=markdown('<img src=x onerror=alert(1)>\\n```python\\nprint(42)\\n```');return {images:node.querySelectorAll('img').length,code:node.querySelectorAll('pre code').length};}")
        assert renderer=={'images':0,'code':1},renderer
        report['checks'].append('Markdown renderer escapes raw HTML and renders fenced code')
        page.set_viewport_size({'width':780,'height':600});page.evaluate("showView('Command Center');appRoot.classList.add('no-sidebar')")
        page.screenshot(path=str(output/'compact.png'))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        report['checks'].append('compact layout fits viewport without horizontal overflow')
        browser.close()
    (HOME/'builds'/'premium-ui-acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':
    main()
