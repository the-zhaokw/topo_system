#!/usr/bin/env python3
"""修复 WIKI 正文中残留的指向原站的链接：
1. 文件:xxx  ->  本地图片 /uploads/wiki/<local_name>
2. 畸形 //tools.ietf.org  ->  正常 https://tools.ietf.org
3. 已存在的页面链接  ->  内部 SPA 链接 #/wiki/<slug>
4. redlink（不存在的页面） ->  保留为灰色不可点文本
"""
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import enhanced_app as e
from enhanced_app import db, WikiPage

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads', 'wiki')


def local_name_from_file(file_title):
    # 文件:Ptp_hw.jpg -> images path hash unknown; find by basename in OUT_DIR
    name = file_title.split(':', 1)[1]
    base = os.path.basename(name).lower()
    for f in os.listdir(OUT_DIR):
        # local name like 7_7a_Ptp_hw.jpg
        if f.lower().endswith('_' + base) or f.lower() == base.replace(' ', '_'):
            return f
    return None


def main():
    e.init_extensions(e.app)
    with e.app.app_context():
        pages = WikiPage.query.all()
        titles = {p.title for p in pages}
        file_cache = {}

        stats = {'file_fixed': 0, 'ietf_fixed': 0, 'page_fixed': 0, 'redlink_fixed': 0}

        for p in pages:
            content = p.content or ''
            if '172.18.36.5' not in content:
                continue
            new = content

            # 1) file links (URL-encoded %E6%96%87%E4%BB%B6: or raw 文件:)
            def fix_file(m):
                whole = m.group(0)
                target = m.group(1)
                decoded = urllib.parse.unquote(target)
                fname = decoded.split('index.php/', 1)[-1].split('#')[0]
                if not fname.startswith('文件:'):
                    return whole
                if fname not in file_cache:
                    file_cache[fname] = local_name_from_file(fname)
                local = file_cache[fname]
                if local:
                    stats['file_fixed'] += 1
                    return whole.replace(target, '/uploads/wiki/' + local)
                return whole

            new = re.sub(r'href="(http://172\.18\.36\.5/WIKI/index\.php/[^"]*?(?:文件:|%E6%96%87%E4%BB%B6:)[^"]*)"', fix_file, new)

            # 2) malformed ietf
            new = new.replace('http://172.18.36.5//tools.ietf.org', 'https://tools.ietf.org')
            stats['ietf_fixed'] += new.count('https://tools.ietf.org')

            # 3) normal page links -> SPA
            def fix_page(m):
                whole = m.group(0)
                href = m.group(1)
                raw = href.split('index.php/', 1)[-1].split('#')[0]
                title = urllib.parse.unquote(raw).replace('_', ' ')
                if title in titles:
                    stats['page_fixed'] += 1
                    slug = urllib.parse.quote(title)
                    # 保留锚点（若有）
                    anchor = ''
                    if '#' in href:
                        anchor = href[href.index('#'):]
                    return whole.replace(href, '#/wiki/' + slug + anchor)
                return whole

            new = re.sub(r'href="(http://172\.18\.36\.5/WIKI/index\.php/[^"?]+)"', fix_page, new)

            # 4) redlinks -> plain span
            new = re.sub(
                r'<a[^>]*href="http://172\.18\.36\.5/WIKI/index\.php\?title=[^"]*redlink=1"[^>]*>(.*?)</a>',
                lambda m: '<span title="该页面在原 WIKI 中尚未创建">' + m.group(1) + '</span>',
                new, flags=re.S)

            if new != content:
                p.content = new
        db.session.commit()
        print('stats:', stats)
        print('file cache misses:', [k for k, v in file_cache.items() if not v][:10])


if __name__ == '__main__':
    main()
