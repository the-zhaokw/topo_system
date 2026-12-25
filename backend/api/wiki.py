#!/usr/bin/env python3
"""WIKI 模块 API —— 本地可编辑的灵活 Wiki。

提供页面的列表 / 详情 / 新建 / 编辑 / 删除 / 搜索 / 目录接口。
所有接口需要 JWT 鉴权；任何登录用户可浏览与编辑，删除仅限管理员。
"""

from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_
from enhanced_app import db, WikiPage, User
from utils.time_utils import to_utc_iso, naive_now

wiki_bp = Blueprint('wiki', __name__, url_prefix='/wiki')


def _current_user():
    try:
        uid = get_jwt_identity()
        return User.query.get(uid) if uid else None
    except Exception:
        return None


def _is_admin():
    user = _current_user()
    if not user:
        return False
    if getattr(user, 'is_super_admin', False):
        return True
    try:
        info = user.get_position_info()
        return bool(info and info.is_admin)
    except Exception:
        return False


def _parse_bool(value, default=False):
    if value is None:
        return default
    return str(value).lower() in ('1', 'true', 'yes')


@wiki_bp.route('/pages', methods=['GET'])
@jwt_required()
def list_pages():
    """页面目录（不含正文），用于左侧导航树。支持 q 关键字搜索。"""
    q = (request.args.get('q') or '').strip()
    query = WikiPage.query
    if q:
        like = f'%{q}%'
        query = query.filter(or_(WikiPage.title.like(like), WikiPage.department.like(like)))
    pages = query.order_by(WikiPage.department.asc(), WikiPage.title.asc()).all()
    return jsonify({
        'success': True,
        'count': len(pages),
        'pages': [p.to_dict(include_content=False) for p in pages]
    })


@wiki_bp.route('/overview', methods=['GET'])
@jwt_required()
def overview():
    """一次性返回目录元信息：部门分组 + 全部页面标题 + 首页 slug。"""
    pages = WikiPage.query.order_by(WikiPage.department.asc(), WikiPage.title.asc()).all()
    departments = {}
    all_pages = []
    home_slug = None
    for p in pages:
        dept = p.department or '未分类'
        display = p.display_name or p.title
        departments.setdefault(dept, []).append({'title': p.title, 'display': display, 'slug': p.slug})
        all_pages.append({'title': p.title, 'display': display, 'slug': p.slug, 'department': dept})
        if p.is_home:
            home_slug = p.slug
    return jsonify({
        'success': True,
        'meta': {
            'siteName': '晨晓科技',
            'source': 'http://172.18.36.5/WIKI/index.php/首页',
            'pageCount': len(pages),
            'homeSlug': home_slug or '首页',
        },
        'departments': departments,
        'pages': all_pages,
    })


@wiki_bp.route('/page/<path:slug>', methods=['GET'])
@jwt_required()
def get_page(slug):
    """获取单个页面（含正文）。slug 为 URL 编码后的标题。"""
    from urllib.parse import unquote
    title = unquote(slug)
    page = WikiPage.query.filter(
        or_(WikiPage.slug == slug, WikiPage.slug == title, WikiPage.title == title)
    ).first()
    if not page:
        return jsonify({'success': False, 'error': '页面不存在'}), 404
    page.view_count = (page.view_count or 0) + 1
    db.session.commit()
    return jsonify({'success': True, 'page': page.to_dict(include_content=True)})


@wiki_bp.route('/page', methods=['POST'])
@jwt_required()
def create_page():
    """新建页面。title 必填且唯一。"""
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or '').strip()
    if not title:
        return jsonify({'success': False, 'error': '标题不能为空'}), 400
    if WikiPage.query.filter_by(title=title).first():
        return jsonify({'success': False, 'error': '同名页面已存在'}), 409

    from urllib.parse import quote
    user = _current_user()
    page = WikiPage(
        title=title,
        slug=quote(title, safe=''),
        content=data.get('content') or '',
        department=(data.get('department') or '').strip(),
        is_home=1 if _parse_bool(data.get('is_home')) else 0,
        created_by=user.id if user else None,
        updated_by=user.id if user else None,
    )
    db.session.add(page)
    db.session.commit()
    return jsonify({'success': True, 'page': page.to_dict(include_content=True)}), 201


@wiki_bp.route('/page/<path:slug>', methods=['PUT'])
@jwt_required()
def update_page(slug):
    """编辑页面：可修改标题、正文、部门。"""
    from urllib.parse import unquote, quote
    title_key = unquote(slug)
    page = WikiPage.query.filter(
        or_(WikiPage.slug == slug, WikiPage.slug == title_key, WikiPage.title == title_key)
    ).first()
    if not page:
        return jsonify({'success': False, 'error': '页面不存在'}), 404

    data = request.get_json(silent=True) or {}
    new_title = (data.get('title') or '').strip() or page.title
    if new_title != page.title and WikiPage.query.filter_by(title=new_title).first():
        return jsonify({'success': False, 'error': '同名页面已存在'}), 409

    page.title = new_title
    page.slug = quote(new_title, safe='')
    if 'content' in data:
        page.content = data.get('content') or ''
    if 'department' in data:
        page.department = (data.get('department') or '').strip()
    if 'is_home' in data:
        page.is_home = 1 if _parse_bool(data.get('is_home')) else 0
    editor = _current_user()
    page.updated_by = editor.id if editor else None
    page.updated_at = naive_now()
    db.session.commit()
    return jsonify({'success': True, 'page': page.to_dict(include_content=True)})


@wiki_bp.route('/page/<path:slug>', methods=['DELETE'])
@jwt_required()
def delete_page(slug):
    """删除页面（仅管理员）。"""
    from urllib.parse import unquote
    if not _is_admin():
        return jsonify({'success': False, 'error': '仅管理员可删除页面'}), 403
    title_key = unquote(slug)
    page = WikiPage.query.filter(
        or_(WikiPage.slug == slug, WikiPage.slug == title_key, WikiPage.title == title_key)
    ).first()
    if not page:
        return jsonify({'success': False, 'error': '页面不存在'}), 404
    db.session.delete(page)
    db.session.commit()
    return jsonify({'success': True})


@wiki_bp.route('/search', methods=['GET'])
@jwt_required()
def search_pages():
    """全文搜索：标题与正文匹配，返回带摘要的结果。"""
    q = (request.args.get('q') or '').strip()
    if not q:
        return jsonify({'success': True, 'count': 0, 'results': []})
    like = f'%{q}%'
    pages = WikiPage.query.filter(
        or_(WikiPage.title.like(like), WikiPage.display_name.like(like), WikiPage.content.like(like))
    ).limit(200).all()
    import re
    results = []
    for p in pages:
        text = re.sub(r'<[^>]+>', ' ', p.content or '')
        text = re.sub(r'\s+', ' ', text).strip()
        idx = text.lower().find(q.lower())
        snippet = text[max(0, idx - 60): idx + 120] if idx >= 0 else text[:180]
        results.append({
            'title': p.title,
            'display': p.display_name or p.title,
            'slug': p.slug,
            'department': p.department or '',
            'snippet': snippet,
        })
    return jsonify({'success': True, 'count': len(results), 'results': results})
