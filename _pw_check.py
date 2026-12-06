from playwright.sync_api import sync_playwright
import json
import time

logs = []
requests = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.on('console', lambda msg: logs.append(f'{msg.type}: {msg.text}'))
    page.on('pageerror', lambda exc: logs.append(f'pageerror: {exc}\n{getattr(exc, "stack", "")}'))
    page.on('request', lambda req: requests.append(req.url) if '/api/' in req.url else None)

    page.goto('http://127.0.0.1:4173', wait_until='domcontentloaded', timeout=20000)
    page.evaluate("""() => {
        localStorage.setItem('token', 'fake-token');
        localStorage.setItem('user', JSON.stringify({
            id: 1,
            username: 'admin',
            name: '管理员',
            is_admin: true,
            is_super_admin: true,
            role: 'admin',
            accessible_modules: ['*']
        }));
    }""")
    page.reload(wait_until='domcontentloaded', timeout=20000)
    page.wait_for_timeout(2500)

    started = time.time()
    for i in range(200):
        page.mouse.move(80 + (i * 7) % 900, 80 + (i * 13) % 600)
    page.wait_for_timeout(2000)
    elapsed = time.time() - started

    activity_requests = [u for u in requests if '/activity' in u]
    print('url =', page.url)
    print('mouse_loop_seconds =', round(elapsed, 2))
    print('api_requests_total =', len(requests))
    print('activity_requests =', len(activity_requests))
    print('page_responsive =', page.evaluate('1 + 1'))
    print('console_tail:')
    for line in logs[-15:]:
        print('  ', line)

    browser.close()
