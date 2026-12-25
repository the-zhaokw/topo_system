#!/usr/bin/env python3
"""
知识库系统API
提供文档管理、知识沉淀、全文搜索功能
增强版：支持分类树、多级分类、文章状态、批量操作、权限控制
"""

from flask import Blueprint, request, jsonify, send_file, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from werkzeug.utils import secure_filename
from datetime import datetime
from utils.time_utils import to_utc_iso, naive_now, parse_iso_date
from utils.api_response import clamp_pagination
from sqlalchemy import or_, func, desc
from sqlalchemy.orm import joinedload, subqueryload
from enhanced_app import db, KnowledgeCategory, KnowledgeArticle, KnowledgeAttachment, KnowledgeComment, KnowledgeFavorite, KnowledgeReadRecord, KnowledgeShare, KnowledgeVersion, KnowledgeLink, article_tags, User
import os
import uuid
import logging
import json
import re

# 导入PDF导出HTML解析器
try:
    from .knowledge_pdf_fix import html_to_pdf_elements
except ImportError:
    # 如果相对导入失败，尝试绝对导入
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from knowledge_pdf_fix import html_to_pdf_elements

logger = logging.getLogger(__name__)
knowledge_bp = Blueprint('knowledge', __name__, url_prefix='/knowledge')


def _markdown_to_html_for_pdf(content):
    """知识库正文以 Markdown 存储；导出 PDF 前统一转成 HTML。

    已是 HTML 的内容原样返回；Markdown 用 markdown 库转换（extra 含表格、
    代码块，sane_lists 处理嵌套列表，nl2br 对齐前端 marked 的换行行为）。
    """
    if not content:
        return ''
    if re.search(r'<(p|div|h[1-6]|ul|ol|table|pre|blockquote|img|br|hr|article|section|main)\b[^>]*>', content, re.I):
        return content
    try:
        import markdown
        return markdown.markdown(
            content,
            extensions=['extra', 'sane_lists', 'nl2br']
        )
    except ImportError:
        logger.warning('markdown 库未安装，PDF 导出将使用原始正文（可能导致正文为空）')
        return content


def _docx_eastasia(element, font_name):
    """设置 Word 中文字体，避免中文回退成默认字体。"""
    from docx.oxml.ns import qn
    try:
        rpr = element.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()
        for attr in ('w:eastAsia', 'w:ascii', 'w:hAnsi'):
            rfonts.set(qn(attr), font_name)
    except Exception:
        pass


def _docx_shade(element, fill):
    """给段落或表格单元格加背景色。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    if getattr(element, 'tag', '').endswith('}tc'):
        pr = element.get_or_add_tcPr()
    else:
        pr = element.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:fill'), fill)
    pr.append(shd)


def _docx_border(element, edge, color, size='12'):
    """给段落或单元格加单边框（引用块/分隔线用）。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    is_cell = getattr(element, 'tag', '').endswith('}tc')
    pr = element.get_or_add_tcPr() if is_cell else element.get_or_add_pPr()
    bdr_tag = 'w:tcBdr' if is_cell else 'w:pBdr'
    bdr = pr.find(qn(bdr_tag))
    if bdr is None:
        bdr = OxmlElement(bdr_tag)
        pr.append(bdr)
    line = OxmlElement(f'w:{edge}')
    line.set(qn('w:val'), 'single')
    line.set(qn('w:sz'), size)
    line.set(qn('w:space'), '6')
    line.set(qn('w:color'), color)
    bdr.append(line)


def _render_markdown_into_docx(content, doc, title='', meta=''):
    """把 Markdown 正文渲染成与 PDF 一致的 Word 结构（标题/列表/引用/表格/代码）。"""
    from bs4 import BeautifulSoup, NavigableString
    from docx.shared import Pt, RGBColor, Inches
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    cn_font = '微软雅黑'
    normal = doc.styles['Normal']
    normal.font.name = cn_font
    normal.font.size = Pt(10.5)
    _docx_eastasia(normal.element, cn_font)
    for name in ('Title', 'Heading 1', 'Heading 2', 'Heading 3', 'Heading 4'):
        try:
            style = doc.styles[name]
            style.font.name = cn_font
            _docx_eastasia(style.element, cn_font)
        except KeyError:
            pass

    if title:
        p = doc.add_heading(title, 0)
        _docx_eastasia(p.runs[0]._element if p.runs else p._p, cn_font)
    if meta:
        p = doc.add_paragraph()
        r = p.add_run(meta)
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x77, 0x77, 0x77)
        _docx_eastasia(r._element, cn_font)

    soup = BeautifulSoup(_markdown_to_html_for_pdf(content), 'html.parser')

    def add_inline(paragraph, node, bold=False, italic=False, code=False, href=None):
        if isinstance(node, NavigableString):
            text = str(node)
            if not text:
                return
            run = paragraph.add_run(text.replace('\n', ' '))
            run.bold = bold
            run.italic = italic
            face = 'Consolas' if code else cn_font
            run.font.name = face
            _docx_eastasia(run._element, face)
            if code:
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(0x7a, 0x1f, 0xa2)
                rpr = run._element.get_or_add_rPr()
                shd = OxmlElement('w:shd')
                shd.set(qn('w:val'), 'clear')
                shd.set(qn('w:fill'), 'F4F6F8')
                rpr.append(shd)
            if href:
                r_id = paragraph.part.relate_to(href, RT.HYPERLINK, is_external=True)
                link = OxmlElement('w:hyperlink')
                link.set(qn('r:id'), r_id)
                run._element.addprevious(link)
                link.append(run._element)
            return

        for child in node.children:
            if isinstance(child, NavigableString):
                add_inline(paragraph, child, bold, italic, code, href)
                continue
            name = child.name
            if name in ('script', 'style'):
                continue
            if name == 'br':
                paragraph.add_run().add_break()
            elif name in ('strong', 'b'):
                add_inline(paragraph, child, True, italic, code, href)
            elif name in ('em', 'i'):
                add_inline(paragraph, child, bold, True, code, href)
            elif name == 'code':
                add_inline(paragraph, child, bold, italic, True, href)
            elif name == 'a':
                add_inline(paragraph, child, bold, italic, code, child.get('href', ''))
            elif name == 'input' and child.get('type') == 'checkbox':
                paragraph.add_run('[x] ' if child.has_attr('checked') else '[ ] ')
            else:
                add_inline(paragraph, child, bold, italic, code, href)

    def render_list(node, level=0):
        base = 'List Bullet' if node.name == 'ul' else 'List Number'
        style = base if level == 0 else f'{base} {min(level + 1, 3)}'
        for li in node.find_all('li', recursive=False):
            p = doc.add_paragraph(style=style)
            for child in li.children:
                if isinstance(child, NavigableString):
                    add_inline(p, child)
                elif getattr(child, 'name', None) not in ('ul', 'ol'):
                    add_inline(p, child)
            for sub in li.find_all(['ul', 'ol'], recursive=False):
                render_list(sub, level + 1)

    def render_table(node):
        rows = []
        for tr in node.find_all('tr'):
            row = []
            for cell in tr.find_all(['td', 'th']):
                row.append((cell.get_text(' ', strip=True), cell.name == 'th'))
            if row:
                rows.append(row)
        if not rows:
            return
        col_count = max(len(row) for row in rows)
        weights = []
        for c in range(col_count):
            lens = [len(row[c][0]) for row in rows if c < len(row)]
            weights.append(max(8, sum(lens) / max(1, len(lens))))
        total = sum(weights)
        table = doc.add_table(rows=len(rows), cols=col_count)
        table.style = 'Table Grid'
        table.autofit = False
        widths = [Inches(6.5 * w / total) for w in weights]
        for r_idx, row in enumerate(rows):
            for c in range(col_count):
                text, is_head = row[c] if c < len(row) else ('', False)
                cell = table.cell(r_idx, c)
                cell.width = widths[c]
                p = cell.paragraphs[0]
                run = p.add_run(text)
                run.font.size = Pt(8.5)
                _docx_eastasia(run._element, cn_font)
                if r_idx == 0 or is_head:
                    run.bold = True
                    run.font.color.rgb = RGBColor(0xff, 0xff, 0xff)
                    _docx_shade(cell._tc, '2F6FBF')

    def render_node(node):
        if isinstance(node, NavigableString):
            text = str(node).strip()
            if text:
                add_inline(doc.add_paragraph(), node)
            return
        name = node.name
        if name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            p = doc.add_heading(level=min(int(name[1]), 4))
            add_inline(p, node)
        elif name == 'p':
            if not node.get_text(strip=True) and not node.find('img'):
                return
            p = doc.add_paragraph()
            add_inline(p, node)
        elif name in ('ul', 'ol'):
            render_list(node)
        elif name == 'blockquote':
            p = doc.add_paragraph()
            _docx_shade(p._p, 'EEF5FC')
            _docx_border(p._p, 'left', '409EFF', '18')
            p.paragraph_format.left_indent = Inches(0.15)
            for i, line in enumerate(node.get_text('\n', strip=True).split('\n')):
                if i:
                    p.add_run().add_break()
                run = p.add_run(line)
                run.font.size = Pt(10)
                _docx_eastasia(run._element, cn_font)
        elif name == 'pre':
            p = doc.add_paragraph()
            _docx_shade(p._p, 'F4F6F8')
            p.paragraph_format.left_indent = Inches(0.15)
            for line in node.get_text('\n', strip=True).split('\n'):
                run = p.add_run(line)
                run.font.name = 'Consolas'
                run.font.size = Pt(9)
                _docx_eastasia(run._element, 'Consolas')
                p.add_run().add_break()
        elif name == 'table':
            render_table(node)
            doc.add_paragraph()
        elif name == 'hr':
            p = doc.add_paragraph()
            _docx_border(p._p, 'bottom', 'D0D7DE', '6')
        elif name in ('div', 'article', 'section', 'main', 'body', 'html'):
            for child in node.children:
                render_node(child)

    for child in soup.children:
        render_node(child)


# ---------------------------------------------------------------------------
# 权限守卫（2026-12-11）
# 说明：知识库 40 个端点此前均为「仅 JWT」，任何登录用户都能读写/导出全库文章。
#       这里按动作映射已有权限码；外部分享链接（share_token）保持免登录放行，
#       其访问边界由 KnowledgeShare 自身的 is_active / expires_at 控制。
# ---------------------------------------------------------------------------
_KNOWLEDGE_PUBLIC_ENDPOINTS = {
    'access_shared_article',      # 外部分享链接，凭 token 访问
    'download_shared_article',    # 外部分享附件下载
}

_KNOWLEDGE_ENDPOINT_CODES = {
    # 分类
    'get_categories': 'knowledge:view',
    'get_category_tree': 'knowledge:view',
    'get_category': 'knowledge:view',
    'get_category_articles': 'knowledge:view',
    'create_category': 'knowledge:category_manage',
    'update_category': 'knowledge:category_manage',
    'archive_category': 'knowledge:category_manage',
    'delete_category': 'knowledge:category_manage',
    # 文章（读）
    'get_articles': 'knowledge:view',
    'get_my_articles': 'knowledge:view',
    'get_article': 'knowledge:view',
    'get_related_articles': 'knowledge:view',
    'search_articles': 'knowledge:view',
    'get_tags': 'knowledge:view',
    'get_article_comments': 'knowledge:view',
    # 文章（写）
    'create_article': 'knowledge:article_create',
    'update_article': 'knowledge:article_edit',
    'update_article_status': 'knowledge:article_publish',
    'toggle_article_pin': 'knowledge:article_edit',
    'delete_article': 'knowledge:article_delete',
    'batch_move_articles': 'knowledge:article_edit',
    'batch_update_status': 'knowledge:article_publish',
    'batch_delete_articles': 'knowledge:article_delete',
    'create_article_comment': 'knowledge:comment',
    'delete_article_comment': 'knowledge:comment',
    'like_article': 'knowledge:like_favorite',
    'favorite_article': 'knowledge:like_favorite',
    'unfavorite_article': 'knowledge:like_favorite',
    # 附件与导出
    'upload_file': 'knowledge:upload',
    'upload_attachment': 'knowledge:upload',
    'download_attachment': 'knowledge:download',
    'delete_attachment': 'knowledge:upload',
    'export_article': 'knowledge:export',
    # 分享管理
    'create_article_share': 'knowledge:share_manage',
    'get_article_shares': 'knowledge:share_manage',
    'delete_article_share': 'knowledge:share_manage',
    # 统计
    'get_statistics': 'knowledge:view_statistics',
    'get_stats': 'knowledge:view_statistics',
}


@knowledge_bp.before_request
def _guard_knowledge():
    """知识库端点权限码统一校验（分享链接除外）。"""
    from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
    from utils.permission_unified import check_perm

    endpoint = request.endpoint.rsplit('.', 1)[-1] if request.endpoint else ''
    if request.method == 'OPTIONS' or endpoint in _KNOWLEDGE_PUBLIC_ENDPOINTS:
        return None

    try:
        verify_jwt_in_request()
    except Exception:
        return jsonify({'error': '未登录或登录已过期'}), 401

    code = _KNOWLEDGE_ENDPOINT_CODES.get(endpoint, '__unmapped__')
    if code == '__unmapped__':
        current_app.logger.error('知识库端点未声明权限码: %s', request.endpoint)
        return jsonify({'error': '接口未声明权限'}), 403

    user = User.query.get(get_jwt_identity())
    if not user:
        return jsonify({'error': '用户不存在'}), 401
    if not check_perm(user, code):
        return jsonify({
            'error': f'缺少权限：{code}',
            'code': 'PERMISSION_DENIED',
            'required_permission': code,
        }), 403
    return None


def _safe_storage_name(original_name):
    """生成保留中文原文件名的磁盘安全文件名。

    secure_filename 会剥离所有非 ASCII 字符，导致中文名丢失；
    这里仅处理路径穿越与 Windows 非法字符，完整保留中文与常用符号。
    极端情况下（清洗后为空）回退为 原文件名 + 时间戳。
    """
    import re
    import time

    # 只取文件名部分，防止 ../../etc 之类的路径穿越
    name = os.path.basename((original_name or '').replace('\\', '/')).strip()

    # 移除 Windows 磁盘文件名非法字符及控制字符
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name)

    # Windows 不允许文件名以点或空格结尾
    name = name.rstrip('. ')

    # Windows 保留设备名（CON、PRN、AUX、NUL、COM1~9、LPT1~9），加下划线前缀规避
    stem = name.split('.')[0].upper()
    reserved = {'CON', 'PRN', 'AUX', 'NUL'} | {f'COM{i}' for i in range(1, 10)} | {f'LPT{i}' for i in range(1, 10)}
    if stem in reserved:
        name = f'_{name}'

    # 文件名过长时截断（保留扩展名），Windows 单段上限约 255 字符
    if len(name) > 200:
        base, ext = os.path.splitext(name)
        name = base[:200 - len(ext)] + ext

    # 清洗后为空（如原文件名全是非法字符），用时间戳兜底
    if not name:
        name = f'file_{int(time.time())}'

    return name


def _resolve_unique_path(target_dir, filename):
    """在指定目录下生成不冲突的文件名，重名时加 _1, _2 ... 后缀。

    返回 (actual_save_path, actual_filename)，actual_filename 是实际落盘时用的名字。
    """
    os.makedirs(target_dir, exist_ok=True)
    base, ext = os.path.splitext(filename)
    candidate = filename
    counter = 1
    while os.path.exists(os.path.join(target_dir, candidate)):
        candidate = f"{base}_{counter}{ext}"
        counter += 1
    return os.path.join(target_dir, candidate), candidate


def _sync_attachments(article, frontend_list):
    """前端传来附件列表后，与数据库对齐，增/删 KnowledgeAttachment 记录。

    前端 attachments 元素形如：{id?, filename, file_path(/uploads/knowledge/xxx.png), file_size?}
    - 有 id 且 db 中存在：保留
    - 无 id 或 id 在 db 中不存在：新增（从 file_path 推出 storage_name 和磁盘路径）
    - db 中有但前端没传 id 过来：删除
    """
    if frontend_list is None:
        return
    frontend_list = frontend_list or []

    existing = KnowledgeAttachment.query.filter_by(article_id=article.id).all()
    existing_map = {a.id: a for a in existing}

    # 先处理：前端传来的新附件 → 新增
    for att in frontend_list:
        att_id = att.get('id')
        if att_id and att_id in existing_map:
            # 已存在，保留
            continue
        # 新增
        frontend_path = att.get('file_path', '')  # 形如 /uploads/knowledge/xxx.png
        filename = att.get('filename', '')
        file_size = att.get('file_size')

        # 从 URL 推出 storage_name
        storage_name = os.path.basename(frontend_path) or _safe_storage_name(filename) or f'att_{uuid.uuid4().hex}'

        # 拼磁盘绝对路径
        upload_root = current_app.config.get(
            'UPLOAD_FOLDER',
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads')
        )
        disk_path = os.path.join(upload_root, 'knowledge', storage_name)

        if not os.path.exists(disk_path):
            # 文件已不存在，跳过
            logger.warning(f"附件磁盘文件不存在，跳过创建记录: {disk_path}")
            continue

        new_att = KnowledgeAttachment(
            article_id=article.id,
            filename=filename or storage_name,
            storage_name=storage_name,
            file_path=disk_path,
            file_size=file_size
        )
        db.session.add(new_att)

    # 前端 id 集合（仅包含真实 db id，前端 Date.now() 那种假 id 不在 existing_map 里）
    frontend_real_ids = {
        att.get('id') for att in frontend_list
        if att.get('id') and att.get('id') in existing_map
    }

    # db 有但前端没传 → 删除
    for db_id, db_att in existing_map.items():
        if db_id not in frontend_real_ids:
            try:
                if os.path.exists(db_att.file_path):
                    os.remove(db_att.file_path)
            except Exception:
                pass
            db.session.delete(db_att)


def get_audit_logger():
    """延迟获取审计日志函数"""
    from enhanced_app import create_audit_log
    return create_audit_log


def check_admin():
    """检查是否为管理员"""
    try:
        current_user_id = get_jwt_identity()
        from enhanced_app import User
        user = User.query.get(current_user_id)
        if not user:
            return False
        # 平台管理员（users 表 is_super_admin / is_admin）全域放行；
        # 职位只提供权限码与数据范围，不再产生身份短路
        return user.is_system_admin()
    except Exception:
        return False


def can_view_private_article(article):
    """私有文章（is_public=0）仅作者本人与管理员可见。"""
    if not article:
        return False
    if getattr(article, 'is_public', 1):
        return True
    if check_admin():
        return True
    current_user = get_current_user()
    return bool(current_user and article.author_id == current_user.id)


def get_current_user():
    """获取当前用户"""
    try:
        current_user_id = get_jwt_identity()
        from enhanced_app import User
        return User.query.get(current_user_id)
    except Exception:
        return None


def can_edit_category(category):
    """检查用户是否有权限编辑分类"""
    if check_admin():
        return True
    current_user_id = get_jwt_identity()
    return category.created_by == current_user_id


def can_edit_article(article):
    """检查用户是否有权限编辑文章"""
    if check_admin():
        return True
    current_user_id = get_jwt_identity()
    return article.author_id == current_user_id


def get_all_child_category_ids(category_id):
    """递归获取所有子分类ID"""
    child_ids = [category_id]
    children = KnowledgeCategory.query.filter_by(parent_id=category_id).all()
    for child in children:
        child_ids.extend(get_all_child_category_ids(child.id))
    return child_ids


def update_category_article_count(category_id):
    """更新分类的文章数量（包括子分类）"""
    category = KnowledgeCategory.query.get(category_id)
    if not category:
        return

    child_ids = get_all_child_category_ids(category_id)
    count = KnowledgeArticle.query.filter(
        KnowledgeArticle.category_id.in_(child_ids),
        KnowledgeArticle.status == 'published'
    ).count()

    category.article_count = count
    db.session.commit()


# ==================== 分类管理 ====================
@knowledge_bp.route('/categories', methods=['GET'])
@jwt_required()
def get_categories():
    """获取分类列表（树状结构）"""
    try:
        include_archived = request.args.get('include_archived', 'false').lower() == 'true'
        flat = request.args.get('flat', 'false').lower() == 'true'

        if flat:
            query = KnowledgeCategory.query
            if not include_archived:
                query = query.filter_by(is_archived=0)
            categories = query.order_by(KnowledgeCategory.sort_order, KnowledgeCategory.name).all()
            return jsonify({
                'success': True,
                'data': [cat.to_dict(include_children=False) for cat in categories]
            })
        else:
            root_categories = KnowledgeCategory.query.filter_by(parent_id=None)
            if not include_archived:
                root_categories = root_categories.filter_by(is_archived=0)
            root_categories = root_categories.order_by(KnowledgeCategory.sort_order, KnowledgeCategory.name).all()

            def build_tree(cat):
                children = KnowledgeCategory.query.filter_by(parent_id=cat.id)
                if not include_archived:
                    children = children.filter_by(is_archived=0)
                children = children.order_by(KnowledgeCategory.sort_order, KnowledgeCategory.name).all()

                cat_dict = cat.to_dict(include_children=False)
                if children:
                    cat_dict['children'] = [build_tree(child) for child in children]
                else:
                    cat_dict['children'] = []
                return cat_dict

            tree = [build_tree(cat) for cat in root_categories]
            return jsonify({
                'success': True,
                'data': tree
            })
    except Exception as e:
        logger.error(f"获取分类错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/tree', methods=['GET'])
@jwt_required()
def get_category_tree():
    """获取分类树（带文章数量统计）"""
    try:
        include_archived = request.args.get('include_archived', 'false').lower() == 'true'

        def get_article_count_for_category(cat_id):
            child_ids = get_all_child_category_ids(cat_id)
            query = KnowledgeArticle.query.filter(
                KnowledgeArticle.category_id.in_(child_ids),
                KnowledgeArticle.status == 'published'
            )
            return query.count()

        def build_tree_with_count(cat):
            children = KnowledgeCategory.query.filter_by(parent_id=cat.id)
            if not include_archived:
                children = children.filter_by(is_archived=0)
            children = children.order_by(KnowledgeCategory.sort_order, KnowledgeCategory.name).all()

            cat_dict = cat.to_dict(include_children=False, include_article_count=False)
            cat_dict['article_count'] = get_article_count_for_category(cat.id)

            if children:
                cat_dict['children'] = [build_tree_with_count(child) for child in children]
            else:
                cat_dict['children'] = []
            return cat_dict

        root_categories = KnowledgeCategory.query.filter_by(parent_id=None)
        if not include_archived:
            root_categories = root_categories.filter_by(is_archived=0)
        root_categories = root_categories.order_by(KnowledgeCategory.sort_order, KnowledgeCategory.name).all()

        tree = [build_tree_with_count(cat) for cat in root_categories]
        return jsonify({
            'success': True,
            'data': tree
        })
    except Exception as e:
        logger.error(f"获取分类树错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories', methods=['POST'])
@jwt_required()
def create_category():
    """创建分类"""
    try:
        data = request.get_json()
        current_user_id = get_jwt_identity()

        if not data.get('name', '').strip():
            return jsonify({'success': False, 'error': '分类名称不能为空'}), 400

        parent_id = data.get('parent_id')
        if parent_id:
            parent = KnowledgeCategory.query.get(parent_id)
            if not parent:
                return jsonify({'success': False, 'error': '父分类不存在'}), 400
            level = 1
            p = parent
            while p.parent_id:
                level += 1
                p = p.parent
            if level >= 3:
                return jsonify({'success': False, 'error': '分类层级不能超过3级'}), 400

        max_order = db.session.query(func.max(KnowledgeCategory.sort_order)).filter_by(parent_id=parent_id).scalar() or 0

        category = KnowledgeCategory(
            name=data['name'].strip(),
            description=data.get('description', ''),
            parent_id=parent_id,
            sort_order=data.get('sort_order', max_order + 1),
            created_by=current_user_id
        )
        db.session.add(category)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='create', resource_type='knowledge_category', resource_id=category.id, details=f'创建分类: {category.name}', request=request)

        return jsonify({
            'success': True,
            'message': '分类创建成功',
            'data': {'id': category.id}
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"创建分类错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/<int:cat_id>', methods=['GET'])
@jwt_required()
def get_category(cat_id):
    """获取单个分类详情"""
    try:
        category = KnowledgeCategory.query.get(cat_id)
        if not category:
            return jsonify({'success': False, 'error': '分类不存在'}), 404

        child_ids = get_all_child_category_ids(cat_id)
        article_count = KnowledgeArticle.query.filter(
            KnowledgeArticle.category_id.in_(child_ids),
            KnowledgeArticle.status == 'published'
        ).count()

        result = category.to_dict()
        result['article_count'] = article_count
        return jsonify({
            'success': True,
            'data': result
        })
    except Exception as e:
        logger.error(f"获取分类详情错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/<int:cat_id>', methods=['PUT'])
@jwt_required()
def update_category(cat_id):
    """更新分类"""
    try:
        category = KnowledgeCategory.query.get(cat_id)
        if not category:
            return jsonify({'success': False, 'error': '分类不存在'}), 404

        if not can_edit_category(category):
            return jsonify({'success': False, 'error': '无权限编辑此分类'}), 403

        data = request.get_json()

        if 'name' in data:
            if not data['name'].strip():
                return jsonify({'success': False, 'error': '分类名称不能为空'}), 400
            category.name = data['name'].strip()
        if 'description' in data:
            category.description = data['description']
        if 'sort_order' in data:
            category.sort_order = data['sort_order']

        if 'parent_id' in data:
            new_parent_id = data['parent_id']
            if new_parent_id != category.id:
                if new_parent_id:
                    new_parent = KnowledgeCategory.query.get(new_parent_id)
                    if not new_parent:
                        return jsonify({'success': False, 'error': '父分类不存在'}), 400
                    level = 0
                    p = new_parent
                    while p.parent_id:
                        level += 1
                        p = p.parent
                    check_cat = category
                    while check_cat.parent_id:
                        level += 1
                        check_cat = check_cat.parent
                    if level >= 3:
                        return jsonify({'success': False, 'error': '移动后分类层级将超过3级'}), 400

                    child_ids = get_all_child_category_ids(category.id)
                    if new_parent_id in child_ids:
                        return jsonify({'success': False, 'error': '不能将分类移动到其子分类下'}), 400

                category.parent_id = new_parent_id

        db.session.commit()
        update_category_article_count(category.id)

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_category', resource_id=cat_id, details=f'更新分类: {category.name}', request=request)

        return jsonify({
            'success': True,
            'message': '分类更新成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新分类错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/<int:cat_id>/archive', methods=['POST'])
@jwt_required()
def archive_category(cat_id):
    """归档分类"""
    try:
        category = KnowledgeCategory.query.get(cat_id)
        if not category:
            return jsonify({'success': False, 'error': '分类不存在'}), 404

        if not can_edit_category(category):
            return jsonify({'success': False, 'error': '无权限操作此分类'}), 403

        category.is_archived = 1 if not category.is_archived else 0
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_category', resource_id=cat_id, details=f'归档分类: {category.name}', request=request)

        return jsonify({
            'success': True,
            'message': '分类归档成功' if category.is_archived else '分类已恢复'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"归档分类错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/<int:cat_id>', methods=['DELETE'])
@jwt_required()
def delete_category(cat_id):
    """删除分类"""
    try:
        category = KnowledgeCategory.query.get(cat_id)
        if not category:
            return jsonify({'success': False, 'error': '分类不存在'}), 404

        if not can_edit_category(category):
            return jsonify({'success': False, 'error': '无权限删除此分类'}), 403

        data = request.get_json() or {}
        action = data.get('action', 'delete')

        child_ids = get_all_child_category_ids(cat_id)
        articles = KnowledgeArticle.query.filter(KnowledgeArticle.category_id.in_(child_ids)).all()

        if articles:
            if action == 'migrate' and data.get('target_category_id'):
                target_category = KnowledgeCategory.query.get(data['target_category_id'])
                if not target_category:
                    return jsonify({'success': False, 'error': '目标分类不存在'}), 400
                for article in articles:
                    article.category_id = data['target_category_id']
            else:
                for article in articles:
                    article.category_id = None

        for child in category.children:
            child.parent_id = category.parent_id

        db.session.delete(category)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='delete', resource_type='knowledge_category', resource_id=cat_id, details=f'删除分类: {category.name}', request=request)

        if category.parent_id:
            update_category_article_count(category.parent_id)

        return jsonify({
            'success': True,
            'message': '分类删除成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除分类错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/categories/<int:cat_id>/articles', methods=['GET'])
@jwt_required()
def get_category_articles(cat_id):
    """获取分类下的所有文章（包含子分类）"""
    try:
        category = KnowledgeCategory.query.get(cat_id)
        if not category:
            return jsonify({'success': False, 'error': '分类不存在'}), 404

        child_ids = get_all_child_category_ids(cat_id)
        page, per_page = clamp_pagination(
            request.args.get('page'), request.args.get('per_page'), default_per_page=20)
        sort_by = request.args.get('sort_by', 'newest')
        status = request.args.get('status', 'published')

        query = KnowledgeArticle.query.filter(KnowledgeArticle.category_id.in_(child_ids))

        if status != 'all':
            query = query.filter_by(status=status)

        if sort_by == 'newest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())
        elif sort_by == 'oldest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.created_at.asc())
        elif sort_by == 'title':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.title)
        elif sort_by == 'views':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.view_count.desc())
        else:
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())

        total = query.count()
        articles = query.offset((page - 1) * per_page).limit(per_page).all()
        
        from sqlalchemy import func
        comment_counts = db.session.query(
            KnowledgeComment.article_id, func.count(KnowledgeComment.id).label('count')
        ).group_by(KnowledgeComment.article_id).all()
        comment_count_map = {count.article_id: count.count for count in comment_counts}

        return jsonify({
            'success': True,
            'data': {
                'articles': [art.to_dict(comment_count=comment_count_map.get(art.id, 0)) for art in articles],
                'total': total,
                'page': page,
                'per_page': per_page,
                'category': category.to_dict()
            }
        })
    except Exception as e:
        logger.error(f"获取分类文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 文章管理 ====================
@knowledge_bp.route('/articles', methods=['GET'])
@jwt_required()
def get_articles():
    """获取文章列表"""
    try:
        category_id = request.args.get('category_id', type=int)
        keyword = request.args.get('keyword')
        tag = request.args.get('tag')
        status = request.args.get('status')
        sort_by = request.args.get('sort_by', 'newest')
        page, per_page = clamp_pagination(
            request.args.get('page'), request.args.get('per_page'), default_per_page=20)
        favorites = request.args.get('favorites', 'false').lower() == 'true'
        is_pinned = request.args.get('is_pinned', 'false').lower() == 'true'

        query = KnowledgeArticle.query.options(
            joinedload(KnowledgeArticle.author),
            joinedload(KnowledgeArticle.category)
        )

        # 数据级隔离：私有文章仅作者本人和管理员可见
        if not check_admin():
            viewer_id = get_jwt_identity()
            query = query.filter(
                or_(
                    KnowledgeArticle.is_public == 1,
                    KnowledgeArticle.author_id == viewer_id
                )
            )

        if category_id:
            child_ids = get_all_child_category_ids(category_id)
            query = query.filter(KnowledgeArticle.category_id.in_(child_ids))
        if keyword:
            query = query.filter(
                or_(
                    KnowledgeArticle.title.ilike(f'%{keyword}%'),
                    KnowledgeArticle.content.ilike(f'%{keyword}%'),
                    KnowledgeArticle.summary.ilike(f'%{keyword}%')
                )
            )
        if tag:
            query = query.filter(KnowledgeArticle.tags.ilike(f'%"{tag}"%'))
        if status:
            query = query.filter_by(status=status)
        
        # 筛选置顶文章
        if is_pinned:
            query = query.filter_by(is_pinned=True)
        
        # 筛选收藏的文章：使用 SQL 子查询，避免先取出全部收藏 ID
        if favorites:
            current_user_id = get_jwt_identity()
            favorite_article_ids = db.session.query(KnowledgeFavorite.article_id).filter_by(user_id=current_user_id)
            query = query.filter(KnowledgeArticle.id.in_(favorite_article_ids))

        if sort_by == 'newest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())
        elif sort_by == 'oldest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.created_at.asc())
        elif sort_by == 'title':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.title)
        elif sort_by == 'views':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.view_count.desc())
        else:
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())

        total = query.count()
        articles = query.offset((page - 1) * per_page).limit(per_page).all()
        
        from sqlalchemy import func
        comment_counts = db.session.query(
            KnowledgeComment.article_id, func.count(KnowledgeComment.id).label('count')
        ).group_by(KnowledgeComment.article_id).all()
        comment_count_map = {count.article_id: count.count for count in comment_counts}
        
        current_user_id = get_jwt_identity()
        favorite_article_ids = set()
        if current_user_id:
            favorites = KnowledgeFavorite.query.filter_by(user_id=current_user_id).all()
            favorite_article_ids = {f.article_id for f in favorites}
        
        articles_data = []
        for art in articles:
            art_dict = art.to_dict(comment_count=comment_count_map.get(art.id, 0))
            art_dict['is_favorited'] = art.id in favorite_article_ids
            articles_data.append(art_dict)

        return jsonify({
            'success': True,
            'data': {
                'articles': articles_data,
                'total': total,
                'page': page,
                'per_page': per_page
            }
        })
    except Exception as e:
        logger.error(f"获取文章列表错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/my', methods=['GET'])
@jwt_required()
def get_my_articles():
    """获取当前用户的文章"""
    try:
        current_user_id = get_jwt_identity()
        sort_by = request.args.get('sort_by', 'newest')
        page, per_page = clamp_pagination(
            request.args.get('page'), request.args.get('per_page'), default_per_page=20)
        status = request.args.get('status')

        query = KnowledgeArticle.query.filter_by(author_id=current_user_id)

        if status:
            query = query.filter_by(status=status)

        if sort_by == 'newest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())
        elif sort_by == 'oldest':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.created_at.asc())
        elif sort_by == 'title':
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.title)
        else:
            query = query.order_by(KnowledgeArticle.is_pinned.desc(), KnowledgeArticle.updated_at.desc())

        total = query.count()
        articles = query.offset((page - 1) * per_page).limit(per_page).all()
        
        from sqlalchemy import func
        comment_counts = db.session.query(
            KnowledgeComment.article_id, func.count(KnowledgeComment.id).label('count')
        ).group_by(KnowledgeComment.article_id).all()
        comment_count_map = {count.article_id: count.count for count in comment_counts}

        return jsonify({
            'success': True,
            'data': {
                'articles': [art.to_dict(comment_count=comment_count_map.get(art.id, 0)) for art in articles],
                'total': total,
                'page': page,
                'per_page': per_page
            }
        })
    except Exception as e:
        logger.error(f"获取我的文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles', methods=['POST'])
@jwt_required()
def create_article():
    """创建文章"""
    try:
        data = request.get_json()
        current_user_id = get_jwt_identity()
        user = get_current_user()

        if not data.get('title', '').strip():
            return jsonify({'success': False, 'error': '文章标题不能为空'}), 400
        if not data.get('content', '').strip():
            return jsonify({'success': False, 'error': '文章内容不能为空'}), 400

        category_id = data.get('category_id')
        if category_id:
            category = KnowledgeCategory.query.get(category_id)
            if not category:
                return jsonify({'success': False, 'error': '分类不存在'}), 400
            if category.children:
                return jsonify({'success': False, 'error': '文章只能属于叶节点分类'}), 400

        request_author_id = data.get('author_id')
        if request_author_id is not None:
            try:
                request_author_id = int(request_author_id)
            except (ValueError, TypeError):
                request_author_id = None
        
        if request_author_id is not None and check_admin():
            request_author = User.query.get(request_author_id)
            if request_author:
                final_author_id = request_author_id
                final_author_name = request_author.username
            else:
                final_author_id = current_user_id
                final_author_name = user.username if user else '未知'
        elif request_author_id is None and check_admin():
            final_author_id = None
            final_author_name = None
        else:
            final_author_id = current_user_id
            final_author_name = user.username if user else '未知'

        article = KnowledgeArticle(
            title=data['title'].strip(),
            content=data['content'],
            summary=data.get('summary', data['content'][:200] + '...' if len(data['content']) > 200 else data['content']),
            cover_image=data.get('cover_image'),
            category_id=category_id,
            tags=json.dumps(data.get('tags', []), ensure_ascii=False),
            author_id=final_author_id,
            author_name=final_author_name,
            status=data.get('status', 'draft')
        )
        db.session.add(article)
        # 同步附件
        _sync_attachments(article, data.get('attachments'))
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='create', resource_type='knowledge_article', resource_id=article.id, details=f'创建文章: {article.title}', request=request)

        if article.status == 'published' and article.category_id:
            update_category_article_count(article.category_id)

        return jsonify({
            'success': True,
            'message': '文章创建成功',
            'data': {'id': article.id}
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"创建文章错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 文章详细操作路由（必须在通用路由之前） ====================
@knowledge_bp.route('/articles/<int:art_id>/comments', methods=['GET'])
@jwt_required()
def get_article_comments(art_id):
    """获取文章评论列表"""
    import traceback
    try:
        logger.info(f"开始获取文章 {art_id} 的评论")
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        page, per_page = clamp_pagination(
            request.args.get('page'), request.args.get('per_page'), default_per_page=20)

        query = KnowledgeComment.query.options(
            joinedload(KnowledgeComment.user)
        ).filter_by(
            article_id=art_id,
            parent_id=None
        ).order_by(KnowledgeComment.created_at.desc())
        
        total = query.count()
        comments_query = query.offset((page - 1) * per_page).limit(per_page)

        comments = []
        for comment in comments_query:
            replies_list = KnowledgeComment.query.options(
                joinedload(KnowledgeComment.user)
            ).filter_by(
                parent_id=comment.id
            ).order_by(KnowledgeComment.created_at.asc()).all()
            
            comment_dict = {
                'id': comment.id,
                'article_id': comment.article_id,
                'user_id': comment.user_id,
                'user_name': comment.user.username if comment and comment.user else '未知',
                'user_avatar': comment.user.avatar if comment and comment.user else None,
                'content': comment.content,
                'block_id': comment.block_id,
                'parent_id': comment.parent_id,
                'is_resolved': bool(comment.is_resolved),
                'created_at': to_utc_iso(comment.created_at) if comment.created_at else None,
                'updated_at': to_utc_iso(comment.updated_at) if comment.updated_at else None,
                'replies': []
            }
            for reply in replies_list:
                comment_dict['replies'].append({
                    'id': reply.id,
                    'article_id': reply.article_id,
                    'user_id': reply.user_id,
                    'user_name': reply.user.username if reply and reply.user else '未知',
                    'user_avatar': reply.user.avatar if reply and reply.user else None,
                    'content': reply.content,
                    'block_id': reply.block_id,
                    'parent_id': reply.parent_id,
                    'is_resolved': bool(reply.is_resolved),
                    'created_at': to_utc_iso(reply.created_at) if reply.created_at else None,
                    'updated_at': to_utc_iso(reply.updated_at) if reply.updated_at else None
                })
            comments.append(comment_dict)

        total_pages = (total + per_page - 1) // per_page if per_page > 0 else 1
        logger.info(f"成功获取文章 {art_id} 的评论，共 {len(comments)} 条")
        return jsonify({
            'success': True,
            'data': {
                'comments': comments,
                'total': total,
                'pages': total_pages,
                'current_page': page
            }
        })
    except Exception as e:
        logger.error(f"获取评论错误：{str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/comments', methods=['POST'])
@jwt_required()
def create_article_comment(art_id):
    """发表评论"""
    import traceback
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        current_user_id = get_jwt_identity()
        data = request.get_json()

        content = data.get('content', '').strip()
        if not content:
            return jsonify({'success': False, 'error': '评论内容不能为空'}), 400

        block_id = data.get('block_id')
        parent_id = data.get('parent_id')

        if parent_id:
            parent_comment = KnowledgeComment.query.get(parent_id)
            if not parent_comment or parent_comment.article_id != art_id:
                return jsonify({'success': False, 'error': '父评论不存在'}), 400

        comment = KnowledgeComment(
            article_id=art_id,
            user_id=current_user_id,
            content=content,
            block_id=block_id,
            parent_id=parent_id
        )
        db.session.add(comment)
        db.session.commit()

        # Refresh to get the user relationship
        db.session.refresh(comment)

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='create', resource_type='knowledge_comment', resource_id=comment.id, details=f'发表评论于文章ID: {art_id}', request=request)

        return jsonify({
            'success': True,
            'message': '评论成功',
            'data': {
                'id': comment.id,
                'article_id': comment.article_id,
                'user_id': comment.user_id,
                'user_name': comment.user.username if comment and comment.user else '未知',
                'user_avatar': comment.user.avatar if comment and comment.user else None,
                'content': comment.content,
                'block_id': comment.block_id,
                'parent_id': comment.parent_id,
                'is_resolved': bool(comment.is_resolved),
                'created_at': to_utc_iso(comment.created_at) if comment.created_at else None
            }
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"发表评论错误：{str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/comments/<int:comment_id>', methods=['DELETE'])
@jwt_required()
def delete_article_comment(art_id, comment_id):
    """删除评论"""
    try:
        current_user_id = get_jwt_identity()
        is_admin = check_admin()

        comment = KnowledgeComment.query.filter_by(id=comment_id, article_id=art_id).first()
        if not comment:
            return jsonify({'success': False, 'error': '评论不存在'}), 404

        if comment.user_id != current_user_id and not is_admin:
            return jsonify({'success': False, 'error': '无权限删除此评论'}), 403

        if comment.replies:
            comment.content = '[已删除]'
            comment.is_resolved = True
        else:
            db.session.delete(comment)

        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='delete', resource_type='knowledge_comment', resource_id=comment_id, details=f'删除评论于文章ID: {art_id}', request=request)

        return jsonify({
            'success': True,
            'message': '删除成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除评论错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/related', methods=['GET'])
@jwt_required()
def get_related_articles(art_id):
    """获取相关文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        limit = request.args.get('limit', 5, type=int)

        query = KnowledgeArticle.query.filter(
            KnowledgeArticle.id != art_id,
            KnowledgeArticle.status == 'published'
        )

        if article.category_id:
            query = query.filter_by(category_id=article.category_id)

        articles = query.order_by(KnowledgeArticle.view_count.desc()).limit(limit).all()
        
        from sqlalchemy import func
        comment_counts = db.session.query(
            KnowledgeComment.article_id, func.count(KnowledgeComment.id).label('count')
        ).group_by(KnowledgeComment.article_id).all()
        comment_count_map = {count.article_id: count.count for count in comment_counts}

        return jsonify({
            'success': True,
            'data': {
                'items': [art.to_dict(comment_count=comment_count_map.get(art.id, 0)) for art in articles]
            }
        })
    except Exception as e:
        logger.error(f"获取相关文章错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500





@knowledge_bp.route('/articles/<int:art_id>/export/<export_type>', methods=['GET'])
@jwt_required()
def export_article(art_id, export_type):
    """导出文章为 PDF 或 DOCX"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if export_type not in ['pdf', 'docx']:
            return jsonify({'success': False, 'error': '不支持的导出格式'}), 400

        from flask import make_response
        import io

        if export_type == 'pdf':
            try:
                from io import BytesIO
                from reportlab.lib.pagesizes import A4
                from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
                from reportlab.lib.units import cm
                from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
                from reportlab.lib import colors
                from reportlab.lib.enums import TA_LEFT, TA_CENTER
                from reportlab.pdfbase import pdfmetrics
                from reportlab.pdfbase.ttfonts import TTFont
                import platform
                import re

                buffer = BytesIO()
                doc = SimpleDocTemplate(
                    buffer,
                    pagesize=A4,
                    leftMargin=2*cm,
                    rightMargin=2*cm,
                    topMargin=2*cm,
                    bottomMargin=2*cm
                )

                chinese_font = 'Helvetica'
                system_name = platform.system()

                if system_name == 'Windows':
                    font_paths = [
                        (r'C:\Windows\Fonts\simhei.ttf', 'SimHei'),
                        (r'C:\Windows\Fonts\msyh.ttc', 'Microsoft YaHei'),
                        (r'C:\Windows\Fonts\simsun.ttc', 'SimSun'),
                    ]
                elif system_name == 'Darwin':
                    font_paths = [
                        ('/System/Library/Fonts/STHeiti Light.ttc', 'STHeiti'),
                        ('/System/Library/Fonts/PingFang.ttc', 'PingFang'),
                    ]
                else:
                    font_paths = [
                        ('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', 'WenQuanYi'),
                        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 'NotoSansCJK'),
                    ]

                for font_path, font_name in font_paths:
                    if os.path.exists(font_path):
                        try:
                            pdfmetrics.registerFont(TTFont(font_name, font_path))
                            chinese_font = font_name
                            logger.info(f"成功注册中文字体: {font_name}")
                            break
                        except Exception as e:
                            logger.warning(f"注册字体失败 {font_path}: {e}")
                            continue

                styles = getSampleStyleSheet()

                meta_style = ParagraphStyle(
                    'CustomMeta',
                    parent=styles['Normal'],
                    fontName=chinese_font,
                    fontSize=10,
                    textColor=colors.grey,
                    spaceAfter=12
                )

                story = []

                try:
                    category_name = article.category.name if article.category else '未分类'
                except Exception:
                    category_name = '未分类'

                story.append(Paragraph(article.title, ParagraphStyle(
                    'ArticleTitle',
                    parent=styles['Heading1'],
                    fontName=chinese_font,
                    fontSize=20,
                    textColor=colors.black,
                    spaceAfter=8,
                    alignment=TA_LEFT
                )))

                meta_text = f"作者：{article.author_name or '未知'} | 分类：{category_name} | 创建时间：{article.created_at.strftime('%Y-%m-%d %H:%M:%S') if article.created_at else '未知'}"
                story.append(Paragraph(meta_text, meta_style))
                story.append(Spacer(1, 0.5*cm))

                content = article.content or ''
                html_content = _markdown_to_html_for_pdf(content)

                # 17cm ≈ A4 宽度减去左右各 2cm 页边距，表格/引用按此宽度排版
                story.extend(html_to_pdf_elements(
                    html_content, chinese_font, styles,
                    max_width=A4[0] - 4 * cm
                ))

                doc.build(story)
                buffer.seek(0)

                response = make_response(buffer.read())
                response.headers['Content-Type'] = 'application/pdf'
                from urllib.parse import quote
                safe_filename = quote(article.title, safe='')
                response.headers['Content-Disposition'] = f'attachment; filename={safe_filename}.pdf'
                return response
            except ImportError as ie:
                logger.error(f"PDF 导出库未安装：{ie}")
                import traceback
                tb_str = traceback.format_exc()
                logger.error(tb_str)
                print(f"[PDF EXPORT ERROR] ImportError: {ie}")
                print(f"[PDF EXPORT ERROR] Traceback: {tb_str}")
                return jsonify({'success': False, 'error': f'PDF 导出功能未安装必要的库: {str(ie)}'}), 500
            except Exception as pdf_error:
                logger.error(f"PDF 生成失败：{pdf_error}")
                import traceback
                logger.error(traceback.format_exc())
                return jsonify({'success': False, 'error': f'PDF 生成失败：{str(pdf_error)}'}), 500

        elif export_type == 'docx':
            from io import BytesIO
            try:
                from docx import Document

                try:
                    category_name = article.category.name if article.category else '未分类'
                except Exception:
                    category_name = '未分类'
                meta_text = (
                    f"作者：{article.author_name or '未知'} | 分类：{category_name} | "
                    f"创建时间：{article.created_at.strftime('%Y-%m-%d %H:%M:%S') if article.created_at else '未知'}"
                )

                doc = Document()
                doc.core_properties.title = article.title
                doc.core_properties.author = article.author_name or ''
                # 与 PDF 使用同一套 Markdown 解析结果，渲染为真正的 Word 结构
                _render_markdown_into_docx(
                    article.content or '', doc,
                    title=article.title, meta=meta_text
                )

                buffer = BytesIO()
                doc.save(buffer)
                buffer.seek(0)

                response = make_response(buffer.read())
                response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                from urllib.parse import quote
                safe_filename = quote(article.title, safe='')
                response.headers['Content-Disposition'] = f'attachment; filename={safe_filename}.docx'
                return response
            except ImportError:
                return jsonify({'success': False, 'error': '导出功能未安装 python-docx 库'}), 500

    except Exception as e:
        logger.error(f"导出文章错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload_file():
    """通用文件上传（用于文章封面、附件等，无需预先创建文章）

    请求字段：file（multipart 文件）
    返回：{ success, url, data: { url, filename } }
    文件保存至 UPLOAD_FOLDER/knowledge/，URL 形如 /uploads/knowledge/<filename>
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': '没有上传文件'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': '文件名为空'}), 400

    try:
        # 上传根目录：优先使用 app 配置，回退到项目根 uploads/
        upload_folder = current_app.config.get(
            'UPLOAD_FOLDER',
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads')
        )
        upload_dir = os.path.join(upload_folder, 'knowledge')
        os.makedirs(upload_dir, exist_ok=True)

        # 磁盘物理文件名 = 用户上传时的原文件名（保留中文），重名时自动加 _1, _2 后缀
        safe_name = _safe_storage_name(file.filename)
        file_path, storage_name = _resolve_unique_path(upload_dir, safe_name)
        file.save(file_path)

        # 返回相对路径，由 enhanced_app 的 /uploads/<path> 路由提供静态访问
        url = f"/uploads/knowledge/{storage_name}"

        return jsonify({
            'success': True,
            'message': '文件上传成功',
            'url': url,
            'data': {
                'url': url,
                'filename': file.filename,   # 用户上传的原名字（下载时用）
                'file_size': os.path.getsize(file_path)
            }
        })
    except Exception as e:
        logger.error(f"知识库文件上传错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/attachments', methods=['POST'])
@jwt_required()
def upload_attachment(art_id):
    """上传附件"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限上传附件到此文章'}), 403

        if 'file' not in request.files:
            return jsonify({'success': False, 'error': '没有上传文件'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'error': '文件名为空'}), 400

        # 使用与通用上传一致的 upload_dir（读 app config，回退到默认）
        upload_folder = current_app.config.get(
            'UPLOAD_FOLDER',
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'uploads')
        )
        upload_dir = os.path.join(upload_folder, 'knowledge')

        # 磁盘物理文件名 = 用户上传时的原文件名（保留中文），重名时自动加 _1, _2 后缀
        safe_name = _safe_storage_name(file.filename)
        file_path, storage_name = _resolve_unique_path(upload_dir, safe_name)
        file.save(file_path)

        attachment = KnowledgeAttachment(
            article_id=art_id,
            filename=file.filename,   # 用户上传的原名字（下载时用）
            storage_name=storage_name,  # 磁盘实际文件名
            file_path=file_path,
            file_size=os.path.getsize(file_path)
        )
        db.session.add(attachment)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='create', resource_type='knowledge_article', resource_id=art_id, details=f'上传附件: {attachment.filename}', request=request)

        return jsonify({
            'success': True,
            'message': '文件上传成功',
            'data': {
                'id': attachment.id,
                'filename': attachment.filename,
                'file_size': attachment.file_size
            }
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"上传附件错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/attachments/<int:att_id>', methods=['GET'])
@jwt_required()
def download_attachment(art_id, att_id):
    """下载或内联预览附件（inline=1 时浏览器内打开）"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        attachment = KnowledgeAttachment.query.filter_by(id=att_id, article_id=art_id).first()
        if not attachment:
            return jsonify({'success': False, 'error': '附件不存在'}), 404

        if not os.path.exists(attachment.file_path):
            return jsonify({'success': False, 'error': '文件不存在'}), 404

        # inline=1 时浏览器内联预览（适用于图片、PDF 等），否则强制下载
        inline = request.args.get('inline', '0') == '1'
        return send_file(
            attachment.file_path,
            as_attachment=not inline,
            download_name=attachment.filename if not inline else None
        )
    except Exception as e:
        logger.error(f"下载附件错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/attachments/<int:att_id>', methods=['DELETE'])
@jwt_required()
def delete_attachment(art_id, att_id):
    """删除附件"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限删除此附件'}), 403

        attachment = KnowledgeAttachment.query.filter_by(id=att_id, article_id=art_id).first()
        if not attachment:
            return jsonify({'success': False, 'error': '附件不存在'}), 404

        if os.path.exists(attachment.file_path):
            try:
                os.remove(attachment.file_path)
            except:
                pass

        db.session.delete(attachment)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='delete', resource_type='knowledge_article', resource_id=art_id, details=f'删除附件: {attachment.filename}', request=request)

        return jsonify({
            'success': True,
            'message': '附件删除成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除附件错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 文章通用路由（必须在最后） ====================
@knowledge_bp.route('/articles/<int:art_id>', methods=['GET'])
@jwt_required()
def get_article(art_id):
    """获取文章详情"""
    try:
        article = KnowledgeArticle.query.options(
            joinedload(KnowledgeArticle.author),
            joinedload(KnowledgeArticle.category)
        ).get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404
        if not can_view_private_article(article):
            return jsonify({'success': False, 'error': '无权访问该文章'}), 403

        article.view_count = (article.view_count or 0) + 1
        db.session.commit()
        
        current_user_id = get_jwt_identity()
        is_favorited = KnowledgeFavorite.query.filter_by(
            article_id=art_id,
            user_id=current_user_id
        ).first() is not None
        
        result = article.to_dict(include_content=True)
        result['is_favorited'] = is_favorited
        # 附加附件列表，供前端展示与预览
        result['attachments'] = [att.to_dict() for att in article.attachments]

        return jsonify({
            'success': True,
            'data': result
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"获取文章详情错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>', methods=['PUT'])
@jwt_required()
def update_article(art_id):
    """更新文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限编辑此文章'}), 403

        data = request.get_json()
        old_category_id = article.category_id
        old_status = article.status
        new_category_id = data.get('category_id')
        new_status = data.get('status', old_status)

        if new_category_id in (None, '', 0, '0'):
            new_category_id = None
        else:
            try:
                new_category_id = int(new_category_id)
            except (TypeError, ValueError):
                return jsonify({'success': False, 'error': '分类参数无效'}), 400

        if new_category_id and new_category_id != old_category_id:
            new_category = KnowledgeCategory.query.get(new_category_id)
            if not new_category:
                return jsonify({'success': False, 'error': '分类不存在'}), 400
            if new_category.children:
                return jsonify({'success': False, 'error': '文章只能属于叶节点分类'}), 400

        if 'title' in data:
            if not data['title'].strip():
                return jsonify({'success': False, 'error': '文章标题不能为空'}), 400
            article.title = data['title'].strip()
        if 'content' in data:
            if not data['content'].strip():
                return jsonify({'success': False, 'error': '文章内容不能为空'}), 400
            article.content = data['content']
        if 'summary' in data:
            article.summary = data['summary']
        if 'cover_image' in data:
            article.cover_image = data['cover_image']
        if 'category_id' in data:
            article.category_id = new_category_id
        if 'tags' in data:
            article.tags = json.dumps(data['tags'], ensure_ascii=False)
        if 'status' in data:
            article.status = data['status']
        if 'is_public' in data:
            article.is_public = 1 if data['is_public'] else 0
        
        # 处理作者信息更新
        new_author_id = data.get('author_id')
        logger.info(f"update_article: raw author_id from data = {data.get('author_id')}, parsed = {new_author_id}, is_admin = {check_admin()}")
        logger.info(f"update_article: original author_id={article.author_id}, author_name={article.author_name}")
        
        if new_author_id is not None:
            try:
                new_author_id = int(new_author_id)
            except (ValueError, TypeError):
                new_author_id = None
            
            if new_author_id is not None and check_admin():
                new_author = User.query.get(new_author_id)
                logger.info(f"update_article: new_author query result = {new_author}")
                if new_author:
                    article.author_id = new_author_id
                    article.author_name = new_author.username
                    logger.info(f"update_article: updated to author_id={article.author_id}, author_name={article.author_name}")
                else:
                    logger.warning(f"update_article: user {new_author_id} not found, keeping original author")
            elif new_author_id is None and check_admin():
                article.author_id = None
                article.author_name = None
                logger.info(f"update_article: cleared author info")
        elif check_admin():
            # 管理员编辑时，如果没有传递 author_id，保持原有作者信息不变
            logger.info(f"update_article: admin editing without author_id, keeping original author")
            pass
        else:
            # 非管理员编辑时，强制使用当前用户作为作者
            current_user_id = get_jwt_identity()
            current_user = get_current_user()
            article.author_id = current_user_id
            article.author_name = current_user.username if current_user else '未知'
            logger.info(f"update_article: non-admin user, forced author_id={article.author_id}, author_name={article.author_name}")

        # 同步附件（新增或删除）
        _sync_attachments(article, data.get('attachments'))
        db.session.commit()
        logger.info(f"update_article: after commit - author_id={article.author_id}, author_name={article.author_name}")

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=art_id, details=f'更新文章: {article.title}', request=request)

        if old_category_id:
            update_category_article_count(old_category_id)
        if new_category_id and new_category_id != old_category_id:
            update_category_article_count(new_category_id)
        elif new_status != old_status:
            if new_category_id:
                update_category_article_count(new_category_id)

        return jsonify({
            'success': True,
            'message': '文章更新成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/status', methods=['PUT'])
@jwt_required()
def update_article_status(art_id):
    """更新文章状态"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限操作此文章'}), 403

        data = request.get_json()
        new_status = data.get('status')
        if new_status not in ['draft', 'published']:
            return jsonify({'success': False, 'error': '无效的状态'}), 400

        old_status = article.status
        article.status = new_status
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=art_id, details=f'更新文章状态: {old_status} -> {new_status}', request=request)

        if article.category_id:
            if old_status != new_status:
                update_category_article_count(article.category_id)

        return jsonify({
            'success': True,
            'message': '状态更新成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新文章状态错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/pin', methods=['POST'])
@jwt_required()
def toggle_article_pin(art_id):
    """切换文章置顶状态"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限操作此文章'}), 403

        data = request.get_json()
        is_pinned = data.get('is_pinned', False)
        
        article.is_pinned = 1 if is_pinned else 0
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=art_id, details=f'文章置顶: {article.title}, is_pinned={is_pinned}', request=request)

        return jsonify({
            'success': True,
            'message': '置顶成功' if is_pinned else '取消置顶成功',
            'data': {
                'is_pinned': bool(article.is_pinned)
            }
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"置顶操作错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>', methods=['DELETE'])
@jwt_required()
def delete_article(art_id):
    """删除文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限删除此文章'}), 403

        old_category_id = article.category_id

        # 清理所有关联记录（外键约束要求先删除子记录）
        KnowledgeFavorite.query.filter_by(article_id=art_id).delete()
        KnowledgeReadRecord.query.filter_by(article_id=art_id).delete()
        KnowledgeShare.query.filter_by(article_id=art_id).delete()
        KnowledgeVersion.query.filter_by(article_id=art_id).delete()
        KnowledgeLink.query.filter(
            or_(KnowledgeLink.from_article_id == art_id, KnowledgeLink.to_article_id == art_id)
        ).delete()
        db.session.execute(
            article_tags.delete().where(article_tags.c.article_id == art_id)
        )

        attachments = KnowledgeAttachment.query.filter_by(article_id=art_id).all()
        for att in attachments:
            if os.path.exists(att.file_path):
                try:
                    os.remove(att.file_path)
                except:
                    pass
            db.session.delete(att)

        comments = KnowledgeComment.query.filter_by(article_id=art_id).all()
        for comment in comments:
            db.session.delete(comment)

        db.session.delete(article)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='delete', resource_type='knowledge_article', resource_id=art_id, details=f'删除文章: {article.title}', request=request)

        if old_category_id:
            update_category_article_count(old_category_id)

        return jsonify({
            'success': True,
            'message': '文章删除成功'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 批量操作 ====================
@knowledge_bp.route('/articles/batch/move', methods=['POST'])
@jwt_required()
def batch_move_articles():
    """批量移动文章"""
    try:
        data = request.get_json()
        article_ids = data.get('article_ids', [])
        target_category_id = data.get('target_category_id')

        if not article_ids:
            return jsonify({'success': False, 'error': '请选择要移动的文章'}), 400

        if target_category_id:
            target_category = KnowledgeCategory.query.get(target_category_id)
            if not target_category:
                return jsonify({'success': False, 'error': '目标分类不存在'}), 400
            if target_category.children:
                return jsonify({'success': False, 'error': '文章只能移动到叶节点分类'}), 400

        affected_categories = set()
        for art_id in article_ids:
            article = KnowledgeArticle.query.get(art_id)
            if article:
                if not can_edit_article(article):
                    return jsonify({'success': False, 'error': f'无权限移动文章{art_id}'}), 403
                if article.category_id:
                    affected_categories.add(article.category_id)
                article.category_id = target_category_id
                affected_categories.add(target_category_id) if target_category_id else None

        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=None, details=f'批量移动{len(article_ids)}篇文章至分类ID: {target_category_id}', request=request)

        for cat_id in affected_categories:
            if cat_id:
                update_category_article_count(cat_id)

        return jsonify({
            'success': True,
            'message': f'成功移动{len(article_ids)}篇文章'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"批量移动文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/batch/status', methods=['POST'])
@jwt_required()
def batch_update_status():
    """批量更新文章状态"""
    try:
        data = request.get_json()
        article_ids = data.get('article_ids', [])
        new_status = data.get('status')

        if not article_ids:
            return jsonify({'success': False, 'error': '请选择要更新的文章'}), 400
        if new_status not in ['draft', 'published']:
            return jsonify({'success': False, 'error': '无效的状态'}), 400

        affected_categories = set()
        for art_id in article_ids:
            article = KnowledgeArticle.query.get(art_id)
            if article:
                if not can_edit_article(article):
                    return jsonify({'success': False, 'error': f'无权限更新文章{art_id}'}), 403
                if article.category_id and article.status != new_status:
                    affected_categories.add(article.category_id)
                article.status = new_status

        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=None, details=f'批量更新{len(article_ids)}篇文章状态为: {new_status}', request=request)

        for cat_id in affected_categories:
            if cat_id:
                update_category_article_count(cat_id)

        return jsonify({
            'success': True,
            'message': f'成功更新{len(article_ids)}篇文章状态'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"批量更新状态错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/batch/delete', methods=['POST'])
@jwt_required()
def batch_delete_articles():
    """批量删除文章"""
    try:
        data = request.get_json()
        article_ids = data.get('article_ids', [])

        if not article_ids:
            return jsonify({'success': False, 'error': '请选择要删除的文章'}), 400

        affected_categories = set()
        deleted_count = 0
        for art_id in article_ids:
            article = KnowledgeArticle.query.get(art_id)
            if article:
                if not can_edit_article(article):
                    return jsonify({'success': False, 'error': f'无权限删除文章{art_id}'}), 403
                if article.category_id:
                    affected_categories.add(article.category_id)

                attachments = KnowledgeAttachment.query.filter_by(article_id=art_id).all()
                for att in attachments:
                    if os.path.exists(att.file_path):
                        try:
                            os.remove(att.file_path)
                        except:
                            pass
                    db.session.delete(att)

                comments = KnowledgeComment.query.filter_by(article_id=art_id).all()
                for comment in comments:
                    db.session.delete(comment)

                db.session.delete(article)
                deleted_count += 1

        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='delete', resource_type='knowledge_article', resource_id=None, details=f'批量删除{deleted_count}篇文章', request=request)

        for cat_id in affected_categories:
            if cat_id:
                update_category_article_count(cat_id)

        return jsonify({
            'success': True,
            'message': f'成功删除{deleted_count}篇文章'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"批量删除文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/like', methods=['POST'])
@jwt_required()
def like_article(art_id):
    """点赞文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        article.like_count = (article.like_count or 0) + 1
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=get_jwt_identity(), action='update', resource_type='knowledge_article', resource_id=art_id, details=f'点赞文章: {article.title}', request=request)

        return jsonify({
            'success': True,
            'message': '点赞成功',
            'data': {'like_count': article.like_count}
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"点赞文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/favorite', methods=['POST'])
@jwt_required()
def favorite_article(art_id):
    """收藏文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        current_user_id = get_jwt_identity()
        
        existing = KnowledgeFavorite.query.filter_by(
            article_id=art_id,
            user_id=current_user_id
        ).first()
        
        if existing:
            return jsonify({'success': False, 'error': '已经收藏过了'}), 400
        
        favorite = KnowledgeFavorite(
            article_id=art_id,
            user_id=current_user_id
        )
        db.session.add(favorite)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='create', resource_type='knowledge_article', resource_id=art_id, details=f'收藏文章: {article.title}', request=request)

        return jsonify({
            'success': True,
            'message': '收藏成功',
            'data': {'is_favorited': True}
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"收藏文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/favorite', methods=['DELETE'])
@jwt_required()
def unfavorite_article(art_id):
    """取消收藏文章"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        current_user_id = get_jwt_identity()
        
        favorite = KnowledgeFavorite.query.filter_by(
            article_id=art_id,
            user_id=current_user_id
        ).first()
        
        if not favorite:
            return jsonify({'success': False, 'error': '尚未收藏'}), 400
        
        db.session.delete(favorite)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='delete', resource_type='knowledge_article', resource_id=art_id, details=f'取消收藏文章: {article.title}', request=request)

        return jsonify({
            'success': True,
            'message': '取消收藏成功',
            'data': {'is_favorited': False}
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"取消收藏错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 全文搜索 ====================
@knowledge_bp.route('/search', methods=['GET'])
@jwt_required()
def search_articles():
    """全文搜索"""
    try:
        keyword = request.args.get('q', '')
        category_id = request.args.get('category_id', type=int)

        if not keyword:
            return jsonify({'success': False, 'error': '请输入搜索关键词'}), 400

        query = KnowledgeArticle.query.filter(
            or_(
                KnowledgeArticle.title.ilike(f'%{keyword}%'),
                KnowledgeArticle.content.ilike(f'%{keyword}%'),
                KnowledgeArticle.summary.ilike(f'%{keyword}%'),
                KnowledgeArticle.tags.ilike(f'%{keyword}%')
            )
        ).filter_by(status='published')

        if category_id:
            child_ids = get_all_child_category_ids(category_id)
            query = query.filter(KnowledgeArticle.category_id.in_(child_ids))

        articles = query.all()
        results = []
        keyword_lower = keyword.lower()
        
        from sqlalchemy import func
        comment_counts = db.session.query(
            KnowledgeComment.article_id, func.count(KnowledgeComment.id).label('count')
        ).group_by(KnowledgeComment.article_id).all()
        comment_count_map = {count.article_id: count.count for count in comment_counts}

        for art in articles:
            score = 0
            title_match = keyword_lower in art.title.lower()

            if title_match:
                score += 10
            if keyword_lower in (art.content or '').lower():
                score += 5
            if keyword_lower in (art.summary or '').lower():
                score += 3

            try:
                tags_list = json.loads(art.tags) if art.tags else []
            except json.JSONDecodeError:
                tags_list = []
            tag_match = any(keyword_lower in tag.lower() for tag in tags_list)
            if tag_match:
                score += 2

            content = art.content or ''
            snippet = content
            if keyword_lower in content.lower():
                idx = content.lower().find(keyword_lower)
                start = max(0, idx - 50)
                end = min(len(content), idx + len(keyword) + 50)
                snippet = '...' + content[start:end] + '...'

            highlighted_title = art.title.replace(keyword, f'<em>{keyword}</em>')

            results.append({
                'id': art.id,
                'title': art.title,
                'highlighted_title': highlighted_title,
                'snippet': snippet[:200],
                'category_id': art.category_id,
                'category_name': art.category.name if art.category else '未分类',
                'category_path': art.category_path if hasattr(art, 'category_path') else art.category.name if art.category else '未分类',
                'score': score,
                'author_name': art.author_name,
                'created_at': to_utc_iso(art.created_at) if art.created_at else None,
                'view_count': art.view_count,
                'comment_count': comment_count_map.get(art.id, 0)
            })

        results.sort(key=lambda x: x['score'], reverse=True)

        return jsonify({
            'success': True,
            'data': {
                'keyword': keyword,
                'total': len(results),
                'results': results[:20]
            }
        })
    except Exception as e:
        logger.error(f"搜索文章错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 标签管理 ====================
@knowledge_bp.route('/tags', methods=['GET'])
@jwt_required()
def get_tags():
    """获取所有标签"""
    try:
        articles = KnowledgeArticle.query.filter_by(status='published').all()
        tag_count = {}
        for art in articles:
            try:
                tags_list = json.loads(art.tags) if art.tags else []
            except json.JSONDecodeError:
                tags_list = []
            for tag in tags_list:
                tag_count[tag] = tag_count.get(tag, 0) + 1

        tags = [{'name': tag, 'count': count} for tag, count in tag_count.items()]
        tags.sort(key=lambda x: x['count'], reverse=True)

        return jsonify({
            'success': True,
            'data': tags
        })
    except Exception as e:
        logger.error(f"获取标签错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 统计 ====================
@knowledge_bp.route('/statistics', methods=['GET'])
@jwt_required()
def get_statistics():
    """获取知识库统计"""
    try:
        total_articles = KnowledgeArticle.query.filter_by(status='published').count()
        draft_articles = KnowledgeArticle.query.filter_by(status='draft').count()
        total_categories = KnowledgeCategory.query.filter_by(is_archived=0).count()

        articles = KnowledgeArticle.query.filter_by(status='published').all()
        total_views = sum(art.view_count or 0 for art in articles)
        total_likes = sum(art.like_count or 0 for art in articles)

        hot_articles = KnowledgeArticle.query.filter_by(status='published').order_by(KnowledgeArticle.view_count.desc()).limit(10).all()
        recent_articles = KnowledgeArticle.query.filter_by(status='published').order_by(KnowledgeArticle.updated_at.desc()).limit(10).all()

        return jsonify({
            'success': True,
            'data': {
                'total_articles': total_articles,
                'draft_articles': draft_articles,
                'total_categories': total_categories,
                'total_views': total_views,
                'total_likes': total_likes,
                'hot_articles': [{'id': art.id, 'title': art.title, 'view_count': art.view_count or 0} for art in hot_articles],
                'recent_articles': [{'id': art.id, 'title': art.title, 'updated_at': to_utc_iso(art.updated_at) if art.updated_at else None} for art in recent_articles]
            }
        })
    except Exception as e:
        logger.error(f"获取统计错误: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500



@knowledge_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    """获取知识库统计"""
    try:
        current_user_id = get_jwt_identity()
        
        total = KnowledgeArticle.query.count()
        published = KnowledgeArticle.query.filter_by(status='published').count()
        draft = KnowledgeArticle.query.filter_by(status='draft').count()
        my_articles = KnowledgeArticle.query.filter_by(author_id=current_user_id).count()
        
        # 总浏览量
        total_views = db.session.query(func.sum(KnowledgeArticle.view_count)).scalar() or 0
        
        # 我的收藏统计
        favorites_count = KnowledgeFavorite.query.filter_by(user_id=current_user_id).count()
        
        return jsonify({
            'success': True,
            'data': {
                'total': total,
                'published': published,
                'draft': draft,
                'my': my_articles,
                'favorites': favorites_count,
                'views': total_views
            }
        })
    except Exception as e:
        logger.error(f"获取统计错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ==================== 分享功能 ====================
@knowledge_bp.route('/articles/<int:art_id>/shares', methods=['POST'])
@jwt_required()
def create_article_share(art_id):
    """创建文章分享链接"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        if not can_edit_article(article):
            return jsonify({'success': False, 'error': '无权限分享此文章'}), 403

        current_user_id = get_jwt_identity()
        data = request.get_json() or {}

        import secrets
        share_token = secrets.token_urlsafe(16)

        password = data.get('password')
        expire_at = data.get('expire_at')
        allow_download = data.get('allow_download', True)

        if expire_at:
            try:
                expire_at = parse_iso_date(expire_at)
            except:
                expire_at = None

        from enhanced_app import KnowledgeShare
        share = KnowledgeShare(
            article_id=art_id,
            share_token=share_token,
            password=password,
            created_by=current_user_id,
            expire_at=expire_at,
            allow_download=allow_download
        )
        db.session.add(share)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='create', resource_type='knowledge_article', resource_id=art_id, details=f'创建文章分享链接: {article.title}', request=request)

        return jsonify({
            'success': True,
            'message': '分享链接创建成功',
            'share_url': f'/knowledge/share/{share_token}',
            'share_token': share_token,
            'has_password': bool(password)
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"创建分享链接错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/articles/<int:art_id>/shares', methods=['GET'])
@jwt_required()
def get_article_shares(art_id):
    """获取文章的分享列表"""
    try:
        article = KnowledgeArticle.query.get(art_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        current_user_id = get_jwt_identity()
        is_admin = check_admin()

        from enhanced_app import KnowledgeShare
        query = KnowledgeShare.query.filter_by(article_id=art_id)

        if not is_admin and article.author_id != current_user_id:
            query = query.filter_by(created_by=current_user_id)

        shares = query.order_by(KnowledgeShare.created_at.desc()).all()

        items = []
        for share in shares:
            items.append({
                'id': share.id,
                'share_token': share.share_token,
                'has_password': bool(share.password),
                'created_at': to_utc_iso(share.created_at) if share.created_at else None,
                'expire_at': to_utc_iso(share.expire_at) if share.expire_at else None,
                'allow_download': share.allow_download,
                'view_count': share.view_count or 0,
                'is_active': share.is_active
            })

        return jsonify({
            'success': True,
            'items': items
        })
    except Exception as e:
        logger.error(f"获取分享列表错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/enhanced/share/<string:share_token>', methods=['GET'])
def access_shared_article(share_token):
    """通过分享链接访问文章（公开访问，无需登录）"""
    try:
        from enhanced_app import KnowledgeShare
        share = KnowledgeShare.query.filter_by(share_token=share_token, is_active=True).first()

        if not share:
            return jsonify({'success': False, 'error': '分享链接不存在或已失效'}), 404

        if share.expire_at and share.expire_at < naive_now():
            return jsonify({'success': False, 'error': '分享链接已过期'}), 410

        password = request.args.get('password')
        if share.password:
            if not password or password != share.password:
                return jsonify({
                    'success': False,
                    'require_password': True,
                    'error': '需要访问密码'
                }), 403

        article = KnowledgeArticle.query.get(share.article_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        share.view_count = (share.view_count or 0) + 1
        db.session.commit()

        return jsonify({
            'success': True,
            'article': {
                'id': article.id,
                'title': article.title,
                'content': article.content,
                'author': article.author_name or '未知',
                'category': article.category.name if article.category else '未分类',
                'updated_at': to_utc_iso(article.updated_at) if article.updated_at else None
            },
            'allow_download': share.allow_download
        })
    except Exception as e:
        logger.error(f"访问分享文章错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/shares/<int:share_id>', methods=['DELETE'])
@jwt_required()
def delete_article_share(share_id):
    """删除分享链接"""
    try:
        from enhanced_app import KnowledgeShare
        share = KnowledgeShare.query.get(share_id)

        if not share:
            return jsonify({'success': False, 'error': '分享链接不存在'}), 404

        article = KnowledgeArticle.query.get(share.article_id)
        current_user_id = get_jwt_identity()
        is_admin = check_admin()

        if not is_admin and share.created_by != current_user_id:
            if not article or article.author_id != current_user_id:
                return jsonify({'success': False, 'error': '无权限删除此分享链接'}), 403

        db.session.delete(share)
        db.session.commit()

        audit_log = get_audit_logger()
        audit_log(user_id=current_user_id, action='delete', resource_type='knowledge_article', resource_id=share.article_id, details=f'删除文章分享链接: share_id={share_id}', request=request)

        return jsonify({
            'success': True,
            'message': '分享链接已删除'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除分享链接错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


@knowledge_bp.route('/enhanced/share/<string:share_token>/download', methods=['GET'])
def download_shared_article(share_token):
    """下载分享的文章（公开访问，无需登录）"""
    try:
        from enhanced_app import KnowledgeShare
        share = KnowledgeShare.query.filter_by(share_token=share_token, is_active=True).first()

        if not share:
            return jsonify({'success': False, 'error': '分享链接不存在或已失效'}), 404

        if not share.allow_download:
            return jsonify({'success': False, 'error': '此分享链接不允许下载'}), 403

        if share.expire_at and share.expire_at < naive_now():
            return jsonify({'success': False, 'error': '分享链接已过期'}), 410

        password = request.args.get('password')
        if share.password:
            if not password or password != share.password:
                return jsonify({
                    'success': False,
                    'require_password': True,
                    'error': '需要访问密码'
                }), 403

        article = KnowledgeArticle.query.get(share.article_id)
        if not article:
            return jsonify({'success': False, 'error': '文章不存在'}), 404

        from flask import make_response
        from io import BytesIO

        # 将HTML内容转换为Markdown格式
        article_content = article.content or ''
        try:
            import html2text
            h = html2text.HTML2Text()
            h.ignore_links = False
            h.ignore_images = False
            h.ignore_tables = False
            h.body_width = 0  # 不自动换行
            article_content = h.handle(article_content)
        except ImportError:
            # 如果没有html2text，使用简单的HTML标签清理
            import re
            from html import unescape
            # 移除script和style标签及其内容
            article_content = re.sub(r'<script[^>]*>.*?</script>', '', article_content, flags=re.DOTALL | re.IGNORECASE)
            article_content = re.sub(r'<style[^>]*>.*?</style>', '', article_content, flags=re.DOTALL | re.IGNORECASE)
            # 将<br>, <br/>等转换为换行
            article_content = re.sub(r'<br\s*/?>', '\n', article_content, flags=re.IGNORECASE)
            # 将<p>标签转换为段落
            article_content = re.sub(r'</p>', '\n\n', article_content, flags=re.IGNORECASE)
            article_content = re.sub(r'<p[^>]*>', '', article_content, flags=re.IGNORECASE)
            # 将标题标签转换为Markdown格式
            for i in range(6, 0, -1):
                article_content = re.sub(rf'<h{i}[^>]*>(.*?)</h{i}>', rf'{"#" * i} \1\n\n', article_content, flags=re.DOTALL | re.IGNORECASE)
            # 将<li>标签转换为列表项
            article_content = re.sub(r'<li[^>]*>(.*?)</li>', r'* \1\n', article_content, flags=re.DOTALL | re.IGNORECASE)
            article_content = re.sub(r'<ul[^>]*>|</ul>|<ol[^>]*>|</ol>', '', article_content, flags=re.IGNORECASE)
            # 移除其他HTML标签
            article_content = re.sub(r'<[^>]+>', '', article_content)
            # 解码HTML实体
            article_content = unescape(article_content)
            # 规范化空白
            article_content = re.sub(r'\n{3,}', '\n\n', article_content)
            article_content = article_content.strip()

        content = f"# {article.title}\n\n"
        content += f"作者：{article.author_name or '未知'}\n"
        content += f"分类：{article.category.name if article.category else '未分类'}\n"
        content += f"更新时间：{article.updated_at.strftime('%Y-%m-%d %H:%M:%S') if article.updated_at else '未知'}\n\n"
        content += "---\n\n"
        content += article_content

        buffer = BytesIO(content.encode('utf-8'))
        buffer.seek(0)

        response = make_response(buffer.read())
        response.headers['Content-Type'] = 'text/markdown; charset=utf-8'
        from urllib.parse import quote
        safe_filename = quote(article.title, safe='')
        # 使用 filename* 支持 UTF-8 编码的文件名（RFC 5987）
        response.headers['Content-Disposition'] = f"attachment; filename*=UTF-8''{safe_filename}.md"

        return response
    except Exception as e:
        logger.error(f"下载分享文章错误：{str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
