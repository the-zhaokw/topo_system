#!/usr/bin/env python3
"""迁移原 WIKI 正文引用的图片到本地 uploads/wiki，并重写数据库正文中的图片 URL。

原图 URL 形如 http://172.18.36.5/WIKI/images/7/7a/Ptp_hw.jpg
本地保存为 backend/uploads/wiki/7_7a_Ptp_hw.jpg，引用改为 /uploads/wiki/7_7a_Ptp_hw.jpg
"""
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import enhanced_app as e
from enhanced_app import db, WikiPage

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads', 'wiki')
os.makedirs(OUT_DIR, exist_ok=True)

IMAGE_URL_RE = re.compile(r'http://172\.18\.36\.5/WIKI/images/([^"\'\s]+)')


def local_name(remote_path):
    # images/7/7a/Ptp_hw.jpg -> 7_7a_Ptp_hw.jpg
    return remote_path.replace('/', '_')


def download(remote_path):
    name = local_name(remote_path)
    dest = os.path.join(OUT_DIR, name)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return remote_path, name, True, 'cached'
    url = 'http://172.18.36.5/WIKI/images/' + remote_path
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 WikiImageMigrate/1.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if not data:
            return remote_path, name, False, 'empty'
        with open(dest, 'wb') as f:
            f.write(data)
        return remote_path, name, True, len(data)
    except Exception as ex:
        return remote_path, name, False, str(ex)


def main():
    e.init_extensions(e.app)
    with e.app.app_context():
        pages = WikiPage.query.all()
        remote_paths = set()
        for p in pages:
            for m in IMAGE_URL_RE.finditer(p.content or ''):
                remote_paths.add(m.group(1).split('?')[0])
        print('distinct image paths referenced:', len(remote_paths))

        # download all
        ok, fail = {}, {}
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(download, rp): rp for rp in remote_paths}
            for fut in as_completed(futs):
                rp, name, success, info = fut.result()
                (ok if success else fail)[rp] = name if success else info
        print('downloaded:', len(ok), 'failed:', len(fail))
        for rp, info in list(fail.items())[:10]:
            print('  FAIL', rp, info)

        # rewrite content
        changed = 0
        for p in pages:
            content = p.content or ''
            new = content
            for rp, name in ok.items():
                new = new.replace('http://172.18.36.5/WIKI/images/' + rp,
                                  '/uploads/wiki/' + name)
            if new != content:
                p.content = new
                changed += 1
        db.session.commit()
        print('pages rewritten:', changed)

        total_size = sum(os.path.getsize(os.path.join(OUT_DIR, f)) for f in os.listdir(OUT_DIR))
        print('local images:', len([f for f in os.listdir(OUT_DIR)]), 'total size: %.1f MB' % (total_size / 1024 / 1024))


if __name__ == '__main__':
    main()
