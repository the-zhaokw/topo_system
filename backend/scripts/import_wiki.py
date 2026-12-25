#!/usr/bin/env python3
"""把抓取到的 WIKI 静态页（public/wiki-data/shard-*.json）导入数据库 WikiPage 表。

用法：
    python scripts/import_wiki.py [--reset]

--reset 会先清空 wiki_pages 表再导入（适用于重新导入）。
"""
import os
import sys
import json
import glob
import argparse
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import enhanced_app as e
from enhanced_app import db, WikiPage

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    '..', 'vue-frontend', 'public', 'wiki-data'
)
MANIFEST = os.path.join(DATA_DIR, 'manifest.json')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reset', action='store_true', help='清空现有 WIKI 页面后导入')
    args = parser.parse_args()

    with open(MANIFEST, encoding='utf-8') as f:
        manifest = json.load(f)

    # 标题 -> 部门 映射
    dept_of = {}
    for dept in manifest.get('nav', []):
        dept_of[dept['title']] = dept['label']
        for child in dept.get('children', []):
            dept_of.setdefault(child['title'], dept['label'])

    pages_by_title = {}
    for shard_file in sorted(glob.glob(os.path.join(DATA_DIR, 'shard-*.json'))):
        with open(shard_file, encoding='utf-8') as f:
            pages_by_title.update(json.load(f))

    print(f'manifest 页面数: {manifest["meta"]["pageCount"]}, 分片实际页面数: {len(pages_by_title)}')

    e.init_extensions(e.app)
    with e.app.app_context():
        if args.reset:
            deleted = db.session.query(WikiPage).delete()
            db.session.commit()
            print(f'已清空 {deleted} 条现有记录')

        existing = {p.title for p in WikiPage.query.all()}
        added = 0
        skipped = 0
        for title, content in pages_by_title.items():
            if title in existing:
                skipped += 1
                continue
            page = WikiPage(
                title=title,
                slug=quote(title, safe=''),
                content=content,
                department=dept_of.get(title, ''),
                is_home=1 if title == '首页' else 0,
            )
            db.session.add(page)
            added += 1
        db.session.commit()
        total = WikiPage.query.count()
        print(f'导入完成: 新增 {added}, 跳过已存在 {skipped}, 当前总数 {total}')


if __name__ == '__main__':
    main()
