#!/usr/bin/env python3
"""第二轮清理：编辑链接、特殊页链接、剩余文件链接、& 文件名。"""
import os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import enhanced_app as e
from enhanced_app import db, WikiPage

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads', 'wiki')


def find_local(fname):
    base = os.path.basename(fname).lower().replace(' ', '_')
    for f in os.listdir(OUT_DIR):
        fl = f.lower()
        if fl.endswith('_' + base) or fl == base:
            return f
    return None


def main():
    e.init_extensions(e.app)
    with e.app.app_context():
        pages = WikiPage.query.all()
        stats = {'edit_removed': 0, 'special_plain': 0, 'file_fixed': 0, 'other_fixed': 0}
        for p in pages:
            c = p.content or ''
            if '172.18.36.5' not in c:
                continue
            new = c
            # 1) remove edit links entirely (keep their text)
            before = new
            new = re.sub(
                r'<a[^>]*href="http://172\.18\.36\.5/WIKI/index\.php\?title=[^"]*action=edit[^"]*"[^>]*>(.*?)</a>',
                lambda m: m.group(1), new, flags=re.S)
            stats['edit_removed'] += before.count('action=edit') - new.count('action=edit')

            # 2) special pages (用户贡献 etc) -> plain text
            before = new
            new = re.sub(
                r'<a[^>]*href="(http://172\.18\.36\.5/WIKI/index\.php/特殊:[^"]*)"[^>]*>(.*?)</a>',
                lambda m: '<span title="原站特殊页面">' + m.group(2) + '</span>',
                new, flags=re.S)
            stats['special_plain'] += before.count('/特殊:') - new.count('/特殊:')

            # 3) remaining file links (incl & names)
            def fix_file(m):
                whole = m.group(0)
                target = m.group(1)
                fname = urllib.parse.unquote(target.split('index.php/', 1)[-1].split('#')[0])
                if not fname.startswith('文件:'):
                    return whole
                local = find_local(fname.split(':', 1)[1])
                if local:
                    stats['file_fixed'] += 1
                    return whole.replace(target, '/uploads/wiki/' + local)
                return whole
            new = re.sub(r'href="(http://172\.18\.36\.5/WIKI/index\.php/[^"]*?(?:文件:|%E6%96%87%E4%BB%B6:)[^"]*)"', fix_file, new)

            # 4) any remaining normal page link -> internal
            titles = {pp.title for pp in pages}
            def fix_page(m):
                whole = m.group(0); href = m.group(1)
                if 'index.php/' not in href: return whole
                t = urllib.parse.unquote(href.split('index.php/', 1)[-1].split('#')[0]).replace('_', ' ')
                if t in titles:
                    stats['other_fixed'] += 1
                    return whole.replace(href, '#/wiki/' + urllib.parse.quote(t))
                return whole
            new = re.sub(r'href="(http://172\.18\.36\.5/WIKI/index\.php/[^"?]+)"', fix_page, new)

            if new != c:
                p.content = new
        db.session.commit()
        print('stats:', stats)
        remain = sum((p.content or '').count('172.18.36.5') for p in WikiPage.query.all())
        print('remaining old-site refs:', remain)


if __name__ == '__main__':
    main()
