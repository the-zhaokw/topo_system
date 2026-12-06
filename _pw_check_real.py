from playwright.sync_api import sync_playwright
import time
import requests

session = requests.Session()
session.trust_env = False

token = open(r'd:/topo_system/_token.txt', encoding='utf-8').read().strip()
logs = []
api_statuses = []
requests = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    def proxy_api(route):
        request = route.request
        backend_url = request.url.replace('http://127.0.0.1:4173', 'http://127.0.0.1:5000')
        skip = {'host', 'content-length', 'accept-encoding', 'connection', 'authority'}
        headers = {k: v for k, v in request.headers.items() if k.lower() not in skip}
        response = session.request(
            request.method,
            backend_url,
            headers=headers,
            data=request.post_data_buffer,
            timeout=30,
        )
        response_headers = {
            k: v for k, v in response.headers.items()
            if k.lower() not in {'content-encoding', 'transfer-encoding', 'connection', 'content-length'}
        }
        route.fulfill(
            status=response.status_code,
            headers=response_headers,
            body=response.content,
        )

    page.route('**/api/**', proxy_api)
    page.route('**/uploads/**', proxy_api)

    page.on('console', lambda msg: logs.append(f'{msg.type}: {msg.text}'))
    page.on('pageerror', lambda exc: logs.append(f'pageerror: {exc}\n{getattr(exc, "stack", "")}'))
    page.on('response', lambda resp: api_statuses.append((resp.url.split('?')[0], resp.status)) if '/api/' in resp.url else None)
    page.on('request', lambda req: requests.append(req.url) if '/api/' in req.url else None)

    page.goto('http://127.0.0.1:4173', wait_until='domcontentloaded', timeout=20000)
    page.evaluate("""(token) => {
        localStorage.setItem('token', token);
        localStorage.setItem('user', JSON.stringify({
            id: 1,
            username: 'admin',
            name: '管理员',
            is_admin: true,
            is_super_admin: true,
            role: 'admin',
            accessible_modules: ['*']
        }));
    }""", token)
    page.reload(wait_until='domcontentloaded', timeout=20000)
    page.wait_for_timeout(5000)

    started = time.time()
    for i in range(200):
        page.mouse.move(80 + (i * 7) % 900, 80 + (i * 13) % 600)
    page.wait_for_timeout(1500)
    elapsed = time.time() - started

    print('url =', page.url)
    print('mouse_loop_seconds =', round(elapsed, 2))
    print('api_requests_total =', len(requests))
    print('activity_requests =', len([u for u in requests if '/activity' in u]))
    print('page_responsive =', page.evaluate('1 + 1'))
    print('api_status_sample:')
    for item in api_statuses[-10:]:
        print('  ', item)
    print('console_tail:')
    for line in logs[-10:]:
        print('  ', line)

    browser.close()
