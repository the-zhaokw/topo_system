#!/usr/bin/env python3
"""从 WIKI 页面正文的内链文字中提取中文显示名，写入 WikiPage.display_name。

原站页面标题多为英文（如 Manufacture），但部门页链接文字是中文（如 "5,生产"）。
遍历所有页面的内链 <a data-wiki-page="..." >文字</a>，若文字含中文，
则作为目标页的 display_name。
"""
import os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import enhanced_app as e
from enhanced_app import db, WikiPage

CN_RE = re.compile(r'[\u4e00-\u9fff]')


def main():
    e.init_extensions(e.app)
    with e.app.app_context():
        pages = WikiPage.query.all()
        by_title = {p.title: p for p in pages}
        display = {}

        # 遍历所有正文里的内链，收集含中文的链接文字
        for p in pages:
            for m in re.finditer(r'<a[^>]*data-wiki-page="([^"]+)"[^>]*>(.*?)</a>', p.content or '', re.S):
                target = urllib.parse.unquote(m.group(1))
                label = re.sub(r'<[^>]+>', '', m.group(2)).strip()
                label = re.sub(r'\s+', ' ', label)
                if not label or not CN_RE.search(label):
                    continue
                # 过滤编辑/链接等非标题文字
                NOISE = {'编辑', '首页', 'Link', '链接', '返回', '上一页', '下一页', '更多',
                         '来源', '参考', '点击', '这里', '目录', '首页', '帮助', '上一版', '下一版'}
                if label in NOISE:
                    continue
                # 去掉序号前缀（如 "5,生产" -> "生产"，"2,元器件和PCB采购" -> 去掉2,）
                clean = re.sub(r'^\d+\s*[,，、.]\s*', '', label).strip()
                if not clean or clean in NOISE:
                    continue
                # 优先选更简洁的中文名（长度短且含中文比例高）
                prev = display.get(target)
                if prev is None or (len(clean) < len(prev) and CN_RE.search(clean)):
                    display[target] = clean

        updated = 0
        for title, p in by_title.items():
            name = display.get(title)
            if name and name != p.display_name:
                p.display_name = name
                updated += 1
        db.session.commit()

        print('display names extracted:', len(display))
        print('pages updated:', updated)
        print('sample:')
        for t in ['Manufacture', 'Autotestplatform', 'SampleScript', 'Platform', 'Zhaokangwei Dairy', '首页']:
            p = by_title.get(t)
            if p:
                print(f'  {t} -> {p.display_name}')


if __name__ == '__main__':
    main()
