#!/usr/bin/env python3
"""Browser regression checks. Requires Python Playwright and its Chromium/WebKit browsers.

Run from the repository: python3 scripts/test_ai_monkey_mobile.py
Use --html to check a standalone candidate, --quick for the original mobile regression.
All device emulation runs in isolated browser contexts.
"""
import argparse
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--html', type=Path, default=Path(__file__).resolve().parents[1] / 'ai-monkey/index.html')
parser.add_argument('--base', help='Deployed static page URL for the same browser checks')
parser.add_argument('--report', type=Path)
parser.add_argument('--quick', action='store_true')
args = parser.parse_args()
target = args.html.resolve()
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *unused): pass
server = None
if args.base:
    base = args.base
else:
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(target.parent)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}/{quote(target.name)}'
checks = []
def check(condition, label):
    checks.append({'check': label, 'passed': bool(condition)})
    assert condition, label

INIT = """Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:()=>Promise.reject(new DOMException('No test sensor','NotAllowedError'))}});
window.__playing=0;window.__buffers=0;
const NativeAudio=Audio;window.Audio=class extends NativeAudio{constructor(...a){super(...a);this.addEventListener('playing',()=>window.__playing++)}};
const create=AudioContext.prototype.createBufferSource;AudioContext.prototype.createBufferSource=function(...a){const n=create.apply(this,a),start=n.start;n.start=function(...b){const r=start.apply(this,b);if(n.buffer&&n.buffer.duration>1)window.__buffers++;return r};return n};
"""
failure = None
try:
    with sync_playwright() as p:
        profiles = [('webkit','iPhone SE')] if args.quick else [
            ('webkit','iPhone SE'),('webkit','iPhone 13'),
            ('chromium','Pixel 7'),('webkit','iPhone 13 landscape')]
        for engine, device in profiles:
            browser = getattr(p, engine).launch()
            ctx = browser.new_context(**p.devices[device])
            ctx.add_init_script(INIT)
            page = ctx.new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            def label(text): return f'{engine}/{device}: {text}'
            def open_slide(n, mute=True):
                page.goto(f'{base}?test_slide={n}#{n}')
                page.wait_for_timeout(350)
                if mute: page.locator('#bSound').tap()
                check(page.locator('.slide.active').count()==1 and page.url.endswith(f'#{n}'), label(f'第{n}页可打开'))
            def tap_next(): page.locator('#bNext').tap()
            open_slide(1, mute=False)
            check(page.locator('#nav').evaluate('(e)=>+getComputedStyle(e).opacity')==1, label('无需悬停即可看到翻页栏'))
            check(page.evaluate('innerWidth===document.documentElement.clientWidth && document.documentElement.scrollWidth<=innerWidth+1'), label('画面宽度与手机屏幕一致'))
            for selector in ['#bNext','#bPrev','#bNotes','#bSound']:
                r=page.locator(selector).bounding_box()
                check(r and r['width']>=44 and r['height']>=44 and r['x']>=0 and r['x']+r['width']<=page.evaluate('innerWidth')+1, label(selector+' 触控区域至少44px'))
            if args.quick:
                ctx.close();browser.close();continue
            page.locator('#bSound').tap()
            for i in range(1,4):
                tap_next()
                check(page.locator('.slide.active [data-step].shown').count()==i, label(f'触控揭晓第{i}条线索'))
            tap_next()
            check(page.url.endswith('#2'), label('触控进入下一页'))
            for i in range(1,5):
                tap_next()
                check(page.locator('#epct').text_content()==str(i*25)+'%', label(f'触控充能{i*25}%'))
            page.wait_for_timeout(1200)
            check(page.locator('.finale').evaluate('(e)=>e.scrollHeight<=e.clientHeight*2'), label('登场画面无多余长空白'))
            tap_next()
            page.wait_for_timeout(450)
            check(page.url.endswith('#3') and page.locator('#mirror').evaluate('(e)=>e.classList.contains("nocam")'), label('无摄像头也能进入镜子')+str(page.evaluate('({hash:location.hash,mirror:document.querySelector("#mirror").className,energy:document.querySelector("#epct").textContent})')))
            for i in range(2,7):
                tap_next()
                check(page.locator('#mstep').text_content()==f'{i}/6', label(f'触控切换第{i}种魔法'))
            tap_next()
            check(page.url.endswith('#4'), label('镜子流程可完成'))
            page.locator('#bPrev').tap()
            check(page.url.endswith('#3'), label('上一页可点按'))

            open_slide(6)
            page.locator('.sc').first.tap()
            check(page.locator('.sc').first.evaluate('(e)=>e.classList.contains("flip")'), label('分类卡片点按翻面'))
            page.locator('.sc.big').tap()
            check('机器' in page.locator('.sc.big .ans').text_content(), label('小猴分类卡可操作'))
            open_slide(8)
            tap_next();tap_next()
            page.locator('[data-guess="1"]').tap()
            check('答对' in page.locator('#trainFb').text_content(), label('训练游戏能答题'))
            page.locator('#trainNext').tap()
            check(page.locator('#testCard').text_content()=='🐕', label('训练游戏能换题'))

            open_slide(10)
            for sel in ['[data-v="panda"]','[data-v="tiantan"]','[data-v="kite"]']:
                r=page.locator(sel).bounding_box()
                check(r and r['height']>=44, label(sel+' 可点按'))
                page.locator(sel).tap()
            page.locator('#paintBtn').tap()
            check(page.locator('#canvas use[href="#ch-panda"]').count()==1 and page.locator('#canvas use[href="#bg-tiantan"]').count()==1, label('画画使用选中的角色和地点'))
            page.wait_for_timeout(700)
            check(page.locator('#canvas').bounding_box()['y']<page.locator('#nav').bounding_box()['y'], label('画画后结果滚动到可见区域'))

            open_slide(11)
            page.locator('#storyBtn').tap()
            page.wait_for_function('document.querySelector("#storyText").textContent.includes("从前")')
            check(True, label('故事按钮开始播放与字幕'))
            page.locator('#bPrev').tap()
            frozen=page.locator('#storyText').text_content()
            page.wait_for_timeout(350)
            check(page.locator('#storyText').text_content()==frozen, label('离页停止故事字幕'))

            open_slide(13, mute=False)
            page.locator('[data-obj="pencil"]').tap()
            page.locator('#scanBtn').tap()
            page.wait_for_function('document.querySelector("#scanResult").textContent.includes("铅笔")')
            page.wait_for_function('window.__playing+window.__buffers>0', timeout=10000)
            check(True, label('识物按钮显示结果并播放克隆配音'))
            page.locator('#bSound').tap()
            check(page.locator('#bSound').get_attribute('aria-pressed')=='false', label('声音按钮可静音'))

            open_slide(15)
            for i in range(3):
                hit=page.locator(f'.bug[data-bug="{i}"] .hit')
                hit.scroll_into_view_if_needed()
                r=hit.bounding_box()
                check(r['width']>=44 and r['height']>=44, label(f'第{i+1}处找错目标至少44px'))
                hit.tap()
            check(page.locator('#bugN').text_content()=='3', label('三处找错均可触控'))
            open_slide(16)
            page.locator('[data-ans="0"]').tap()
            check('火眼金睛' in page.locator('#qFb').text_content(), label('真假问答能答题'))
            check(page.locator('.puff').evaluate_all('(els)=>els.some(e=>{const r=e.getBoundingClientRect();return r.right>0&&r.left<innerWidth})'), label('互动反馈粒子出现在手机画面内'))
            page.locator('#qNext').tap()
            check('冬天' in page.locator('#qText').text_content(), label('真假问答能换题'))

            open_slide(19)
            page.locator('.hw').last.tap()
            check(page.locator('.hw').last.evaluate('(e)=>e.classList.contains("done")'), label('可滚动到最后一张作业并盖章'))
            page.locator('.hw').last.tap()
            check(not page.locator('.hw').last.evaluate('(e)=>e.classList.contains("done")'), label('作业盖章可撤回'))
            page.locator('#bNotes').tap()
            check(page.locator('#notes').is_visible(), label('讲稿可打开'))
            page.locator('#bNotes').tap()
            check(not page.locator('#notes').is_visible(), label('讲稿可关闭'))

            if engine=='chromium':
                open_slide(1)
                cdp=ctx.new_cdp_session(page)
                def swipe(x1,y1,x2,y2):
                    cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x1,'y':y1}]})
                    for j in range(1,6):
                        cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x1+(x2-x1)*j/5,'y':y1+(y2-y1)*j/5}]})
                    cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    page.wait_for_timeout(250)
                swipe(320,130,100,130)
                check(page.locator('.slide.active [data-step].shown').count()==1, label('原生横向滑动能揭晓下一步'))
                swipe(200,360,200,180)
                check(page.locator('.slide.active [data-step].shown').count()==1 and page.url.endswith('#1'), label('纵向滑动不会误翻页'))
                open_slide(10)
                r=page.locator('[data-v="panda"]').bounding_box()
                swipe(r['x']+r['width']/2,r['y']+r['height']/2,40,r['y']+r['height']/2)
                check(page.url.endswith('#10'), label('互动按钮上的拖动不会误翻页'))
                if page.locator('#fullscreenToggle').is_visible():
                    page.locator('#fullscreenToggle').tap()
                    page.wait_for_function('!!document.fullscreenElement')
                    page.locator('#fullscreenToggle').tap()
                    page.wait_for_function('!document.fullscreenElement')
                    check(True, label('支持页面全屏的浏览器可进入并退出全屏'))

            # Resize only this isolated test page; preserve the active slide and interaction state.
            open_slide(1)
            tap_next()
            page.set_viewport_size({'width':750,'height':342})
            page.wait_for_timeout(300)
            check(page.locator('.slide.active [data-step].shown').count()==1 and page.url.endswith('#1'), label('旋转屏幕后保留进度'))
            check(page.locator('#bNext').bounding_box()['y']>=0 and page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), label('横屏仍能点按且无页面横向溢出'))
            check(not errors, label('无JavaScript运行错误')+str(errors))
            ctx.close();browser.close()

        if not args.quick:
            browser=p.chromium.launch()
            ctx=browser.new_context(viewport={'width':1440,'height':900})
            ctx.add_init_script(INIT)
            page=ctx.new_page();page.goto(base)
            page.wait_for_timeout(350)
            check(page.locator('#stage').evaluate('(e)=>e.offsetWidth')==1600, '桌面投影画布保留1600px宽')
            check(page.locator('#fullscreenToggle').evaluate('(e)=>+getComputedStyle(e).opacity')==.5, '桌面全屏按钮保留半透明样式')
            page.keyboard.press('ArrowRight')
            check(page.locator('.slide.active [data-step].shown').count()==1, '桌面键盘揭晓可用')
            ctx.close();browser.close()
except Exception as e:
    failure=str(e)
finally:
    if server: server.shutdown()
result={'passed':sum(c['passed'] for c in checks),'failed':sum(not c['passed'] for c in checks),'error':failure,'checks':checks}
if args.report: args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({'passed':result['passed'],'failed':result['failed'],'error':failure},ensure_ascii=False))
raise SystemExit(1 if failure else 0)
