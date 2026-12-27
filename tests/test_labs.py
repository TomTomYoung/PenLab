"""Run with python tests/test_labs.py after installing Playwright and Chromium.

Set CHROMIUM_PATH to use an existing browser. All requests are served from
the checkout, in a new browser profile. No access to user data is needed.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'http://localhost/'
LABS = {'pen': 22, 'brush': 14, 'undo_redo': 30}


def serve(route):
    filename = route.request.url.removeprefix(ORIGIN)
    if filename in [f'{name}.html' for name in (*LABS, 'index')]:
        route.fulfill(path=ROOT / filename, content_type='text/html')
    else:
        route.abort()


def stroke(page, x, y, dx=145, dy=35):
    r = page.locator('#cv').bounding_box()
    a, b = r['x'] + x, r['y'] + y
    page.mouse.move(a, b)
    page.mouse.down()
    page.mouse.move(a + dx / 2, b + dy, steps=4)
    page.mouse.move(a + dx, b, steps=4)
    page.mouse.up()


def pixels(page, click=None):
    # Sample before Undo in the same event as the click, even during diffusion.
    return page.evaluate("""id => {
        const result = document.getElementById('cv').toDataURL();
        if (id) document.getElementById(id).click();
        return result;
    }""", click)


def select(page, value):
    page.locator('#mode, #algo').select_option(value)


def check_modes(page, lab, expected):
    page.goto(ORIGIN + 'index.html')
    page.locator(f'a[href="{lab}.html"]').click()
    modes = page.locator('#mode, #algo').evaluate('s => Array.from(s.options, o=>o.value)')
    assert len(set(modes)) == len(modes) == expected
    for mode in modes:
        page.evaluate('localStorage.clear()')
        page.reload()
        if mode in ('eraser', 'smudge'):
            select(page, 'bitmap')
            stroke(page, 105, 70, 0, 120)
        select(page, mode)
        page.locator('#code').evaluate('c => {new Function(c.textContent)}')
        initial = pixels(page)
        if mode == 'eraser':
            stroke(page, 260, 250)
            assert pixels(page) == initial, 'Eraser deposited pigment'
            page.locator('#undo').click()
        stroke(page, 75, 100)
        if mode == 'water':
            page.wait_for_timeout(200)
        drawn = pixels(page, 'undo')
        assert drawn != initial, (lab, mode, 'no visible change')
        if mode == 'water':
            page.wait_for_timeout(250)
        assert pixels(page, 'redo') == initial, (lab, mode, 'undo')
        if mode == 'water':
            page.wait_for_timeout(250)
        assert pixels(page) == drawn, (lab, mode, 'redo')
        if lab == 'undo_redo':
            stroke(page, 85, 210)
            more = pixels(page, 'undo')
            assert more != drawn and pixels(page, 'undo') == drawn, (mode, 'second line')
            assert pixels(page, 'redo') == initial, (mode, 'second undo')
            assert pixels(page, 'redo') == drawn and pixels(page) == more, (mode, 'second redo')
            page.locator('#clear').click()
            assert pixels(page, 'undo') == initial and pixels(page) == more, (mode, 'clear')
            page.locator('#undo').click()
            stroke(page, 300, 140)
            assert pixels(page, 'redo') == pixels(page), (mode, 'replaced branch')
        print(lab, mode, 'OK', flush=True)


def check_history(page):
    page.goto(ORIGIN + 'undo_redo.html')
    for mode in ('replay', 'adaptiveCP', 'zipCP', 'ring', 'snapLog'):
        page.evaluate('localStorage.clear()')
        page.reload()
        page.locator('#maxHistory').fill('10')
        select(page, mode)
        frames = [pixels(page)]
        for i in range(15):
            stroke(page, 30 + 29*i, 70, 12, 175)
            frames.append(pixels(page))
        for i in range(14, 4, -1):
            page.evaluate('document.getElementById("undo").click()')
            assert pixels(page) == frames[i], (mode, i, 'checkpoint undo')
        if mode == 'ring':
            page.locator('#undo').click()
            assert pixels(page) == frames[5], 'ring must retain older drawing'
        for i in range(6, 16):
            page.evaluate('document.getElementById("redo").click()')
            assert pixels(page) == frames[i], (mode, i, 'checkpoint redo')
        if mode == 'snapLog':
            page.reload()
            select(page, mode)
            assert pixels(page) == frames[-1], 'reload'
        print(mode, 'checkpoint OK', flush=True)


def check_png(page, lab):
    page.goto(ORIGIN + lab + '.html')
    select(page, {'brush': 'soft', 'pen': 'expand_polygon', 'undo_redo': 'stack'}[lab])
    stroke(page, 40, 120)
    before = pixels(page)
    if lab == 'pen':
        select(page, 'cr_centripetal')
        assert pixels(page) == before
    page.set_viewport_size({'width': 1140, 'height': 810})
    page.wait_for_timeout(80)
    assert pixels(page) == before, 'resize erased drawing'
    page.locator('#toggle,#toggleCode').click()
    assert not page.locator('#code').is_visible()
    page.locator('#toggle,#toggleCode').click()
    assert page.locator('#code').is_visible()
    with page.expect_download() as result:
        page.locator('#save,#savePng').click()
    import base64
    assert result.value.path().read_bytes() == base64.b64decode(before.split(',')[1]), lab
    page.set_viewport_size({'width': 1366, 'height': 900})
    print(lab, 'PNG + resize OK', flush=True)


def check_tools(page):
    page.goto(ORIGIN + 'pen.html')
    for mode in ('bezier', 'vector_erase', 'boolean_diff_raster'):
        page.reload()
        select(page, mode)
        blank = pixels(page)
        stroke(page, 50, 90, 180, 0)
        line = pixels(page)
        page.locator('#eraser').check()
        stroke(page, 140, 20, 0, 150)
        cut = pixels(page, 'undo')
        assert cut != blank and cut != line and pixels(page, 'redo') == line, mode
        assert pixels(page) == cut
    page.goto(ORIGIN + 'brush.html')
    select(page, 'water')
    stroke(page, 90, 90)
    page.wait_for_timeout(140)
    stroke(page, 90, 190)
    last = pixels(page, 'undo')
    restored = pixels(page)
    page.wait_for_timeout(500)
    assert pixels(page, 'redo') == restored and pixels(page) == last
    page.wait_for_timeout(250)
    assert pixels(page) == last
    page.goto(ORIGIN + 'undo_redo.html')
    select(page, 'vecEdit')
    stroke(page, 150, 80)
    line = pixels(page)
    page.locator('[data-tool=move]').click()
    stroke(page, 100, 110)
    moved = pixels(page, 'undo')
    assert moved != line and pixels(page, 'redo') == line and pixels(page) == moved
    select(page, 'textEdit')
    page.locator('[data-tool=text]').click()
    page.once('dialog', lambda d: d.accept('PenLab'))
    initial = pixels(page)
    page.locator('#cv').click()
    text = pixels(page, 'undo')
    assert text != initial and pixels(page, 'redo') == initial and pixels(page) == text
    print('Eraser, watercolor, vector and text OK', flush=True)


def main():
    with sync_playwright() as pl:
        browser = pl.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'))
        errors = []
        for scale in (1, 2):
            page = browser.new_page(viewport={'width': 1366, 'height': 900}, device_scale_factor=scale)
            page.set_default_timeout(5000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('**/*', serve)
            if scale == 1:
                for lab, count in LABS.items():
                    check_modes(page, lab, count)
                    check_png(page, lab)
                check_history(page)
                check_tools(page)
            else:
                page.goto(ORIGIN + 'undo_redo.html')
                for mode in ('snapshot', 'cowTiles', 'dirtyRect', 'editScript'):
                    select(page, mode)
                    blank = pixels(page)
                    stroke(page, 610, 340)
                    painted = pixels(page, 'undo')
                    assert painted != blank and pixels(page, 'redo') == blank and pixels(page) == painted, mode
                    print(mode, 'HiDPI OK')
            page.close()
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    main()
