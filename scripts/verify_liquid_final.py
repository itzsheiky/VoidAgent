"""Focused checks for corrections made during visual review; no inference rerun."""
import json
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

from verify_upgrade import tool

HOME=Path(__file__).resolve().parents[1]
report={}
started=time.perf_counter()

with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page(viewport={'width':1536,'height':960})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8765/')
    page.wait_for_function('window.liquidReady && LV.telemetry')
    page.wait_for_timeout(2700)
    page.screenshot(path=str(HOME/'builds/liquid-ui-screens/home-final.png'))
    rows=httpx.get('http://127.0.0.1:8765/api/conversations').raise_for_status().json()['conversations']
    row=next(r for r in rows if '37 * 19' in r['title'])
    page.evaluate('row=>openConversation(row)',row)
    assert not page.locator('.view').is_visible()
    page.screenshot(path=str(HOME/'builds/liquid-ui-screens/chat-final.png'))
    page.evaluate("showView('Coding Studio')")
    assert not page.locator('.main>.composer').is_visible()
    for theme in ['Pure Obsidian','Midnight Violet','Frosted Silver','Crystal Light','Performance Mode','Liquid Void']:
        page.evaluate('theme=>{prefs.theme=theme;applyAppearance()}',theme)
        assert page.evaluate('getComputedStyle(document.body).backgroundColor')
    page.screenshot(path=str(HOME/'builds/liquid-ui-screens/coding-final.png'))
    report['presentation']={'chat_empty_state_hidden':True,'workspace_composer_hidden':True,'themes_applied':6,'javascript_errors':errors}
    assert not errors,errors
    browser.close()

# Public navigation establishes genuine browser history for the newly added controls.
tool('browser_navigate',{'url':'https://example.com'})
tool('browser_navigate',{'url':'https://example.org'})
report['browser_history']={}
for name in ['browser_back','browser_forward','browser_reload']:
    result=tool(name)
    report['browser_history'][name]={'status':result['status'],'evidence':result['evidence']}
report['duration_seconds']=round(time.perf_counter()-started,3)
(HOME/'builds/liquid-final-checks.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
