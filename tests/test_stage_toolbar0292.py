"""Optional real Chromium layout regression tests (no WebGL or Qt required)."""
from pathlib import Path
import re
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_stage_toolbar_uniform_layout():
    playwright = pytest.importorskip('playwright.sync_api')
    chromium = shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium:
        pytest.skip('System Chromium is not installed')
    # Evaluate the actual toolbar and option functions. Three.js is not needed
    # until createStage() is called; this test never starts a 3D renderer.
    source = '\n'.join((ROOT/'renderer'/name).read_text() for name in
                       ('stage-lighting.js', 'stroll.js', 'stage_themes.js', 'stage.js'))
    source = re.sub(r'^import .*?;\s*$', '', source, flags=re.M)
    source = re.sub(r'\bexport\s+', '', source)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium, args=['--no-sandbox'])
        try:
            page = browser.new_page(viewport={'width':1920,'height':1080})
            page.set_content('<html lang="ja"><head></head><body style="margin:0"></body></html>')
            page.evaluate('''() => {''' + source + '''
                window.actions=[];
                window.toolbar=createStageBar((...args)=>actions.push(args));
                toolbar.sync({});toolbar.show(true);
            }''')
            buttons = page.locator('#stage-toolbar > button, #stage-toolbar > select')
            assert buttons.count() == 15
            for width in (1920, 1280, 1024, 800):
                page.set_viewport_size({'width':width,'height':768})
                page.evaluate('(w)=>toolbar.position(w/2,8,w)', width)
                boxes = buttons.evaluate_all('(els)=>els.map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,scrollWidth:e.scrollWidth,clientWidth:e.clientWidth}})')
                assert all(b['width']==108 and b['height']==32 for b in boxes)
                assert all(b['x']>=0 and b['x']+b['width']<=width for b in boxes)
                assert all(b['scrollWidth']<=b['clientWidth'] for b in boxes)
                assert (len({b['y'] for b in boxes})==1) == (width==1920)
            panel_buttons = page.locator('#stage-toolbar > button[data-kind=panel]')
            assert panel_buttons.count() == 6
            assert panel_buttons.evaluate_all('els=>els.every(e=>e.getAttribute("aria-expanded")==="false" && document.getElementById(e.getAttribute("aria-controls")).hidden && getComputedStyle(e,"::after").content!=="none")')
            settings = page.get_by_role('button',name='設定',exact=True)
            assert settings.get_attribute('aria-haspopup') == 'menu'
            settings.click()
            assert page.evaluate('actions.at(-1)') == ['settings']
            assert page.locator('#stage-toolbar > button[data-kind=toggle]').count() == 2
            assert page.get_by_role('button',name='追従 ON',exact=True).get_attribute('aria-pressed') == 'true'
            page.evaluate('toolbar.sync({follow:false})')
            assert page.get_by_role('button',name='追従 OFF',exact=True).get_attribute('aria-pressed') == 'false'
            assert page.locator('#stage-toolbar > button:not([data-kind])').count() == 4
            page.get_by_role('button',name='Board',exact=True).click()
            assert page.evaluate('actions.at(-1)') == ['board']
            page.evaluate('toolbar.panelVisibility(true,true)')
            assert page.get_by_role('button',name='Board',exact=True).get_attribute('aria-haspopup') == 'menu'
            assert page.get_by_role('button',name='Board',exact=True).get_attribute('data-board-active') == 'true'
            assert page.get_by_role('button',name='チャット',exact=True).get_attribute('aria-pressed') == 'true'
            page.get_by_role('button',name='背景',exact=True).click()
            assert page.locator('#stage-toolbar > section:visible').count() == 1
            assert buttons.evaluate_all('(els)=>els.every(e=>e.getBoundingClientRect().width===108 && e.getBoundingClientRect().height===32)')
            bg = page.get_by_role('button',name='背景',exact=True)
            grid = page.get_by_role('button',name='グリッド',exact=True)
            assert bg.get_attribute('aria-expanded') == 'true'
            page.get_by_label('背景テーマ',exact=True).select_option('rain')
            assert page.evaluate('actions.at(-1)[1].theme') == 'rain'
            page.get_by_label('背景テーマ',exact=True).select_option('none')
            assert page.evaluate('actions.at(-1)[1].theme') == 'none'
            grid.click()
            assert bg.get_attribute('aria-expanded') == 'false'
            assert grid.get_attribute('aria-expanded') == 'true'
            assert page.locator('#stage-toolbar > section:visible').count() == 1
            grid.click()
            assert grid.get_attribute('aria-expanded') == 'false'
            assert page.locator('#stage-toolbar > section:visible').count() == 0
            page.get_by_role('button',name='効果',exact=True).click()
            page.get_by_label('移動軌跡').check()
            assert page.evaluate('actions.at(-1)[1].trail') is True
            page.get_by_label('足音',exact=True).check()
            assert page.evaluate('actions.at(-1)[1].footsteps') is True
            page.get_by_role('button',name='軌跡を消去',exact=True).click()
            assert page.evaluate('actions.at(-1)') == ['clear_trail']
            bg.click()
            page.evaluate('toolbar.show(false);toolbar.show(true)')
            assert bg.get_attribute('aria-expanded') == 'false'
            assert page.locator('#stage-toolbar > section:visible').count() == 0
            assert page.get_by_role('button',name='フォルダ',exact=True).count() == 0
            owner=page.get_by_label('VRM制御主体')
            owner.select_option('user')
            assert page.evaluate('actions.at(-1)') == ['studio_owner','user']
            page.evaluate("toolbar.studio(true,true,'カメラ使用中')")
            assert page.get_by_role('button',name='モーション操作…').is_visible()
            assert page.get_by_role('button',name='チャット',exact=True).is_disabled()
            page.get_by_role('button',name='モーション操作…').click()
            assert page.evaluate('actions.at(-1)') == ['studio_motion']
            page.get_by_role('button',name='操作バーを表示・収納').click()
            assert not bg.is_visible()
            assert page.get_by_role('button',name='停止',exact=True).is_visible()
            assert page.get_by_text('カメラ使用中').is_visible()
            page.get_by_role('button',name='停止',exact=True).click()
            assert page.evaluate('actions.at(-1)') == ['studio_stop']
            page.get_by_role('button',name='操作バーを表示・収納').click()
            page.evaluate("toolbar.studio(false,false,'')")
            assert not page.get_by_role('button',name='モーション操作…').is_visible()
            assert not page.get_by_role('button',name='チャット',exact=True).is_disabled()
            bg.click()
            # Controls must sit next to their labels rather than at the far edge.
            gaps=page.locator('#stage-panel-bg label').evaluate_all("els=>els.map(e=>{const a=e.querySelector('span').getBoundingClientRect(),b=e.querySelector('input,select').getBoundingClientRect();return Math.abs(b.top-a.top)<12?b.left-a.right:0})")
            assert all(0<=gap<=12 for gap in gaps)
        finally:
            browser.close()
