"""
PDF导出HTML解析修复模块
使用BeautifulSoup进行更可靠的HTML解析
"""
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle, Image, HRFlowable
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.units import cm
from reportlab.lib.styles import ParagraphStyle
import re
import html
import logging

logger = logging.getLogger(__name__)


def html_to_pdf_elements(content, chinese_font, styles, article_id=None, max_width=None):
    """将HTML内容转换为PDF元素列表"""
    logger.info(f"=== PDF导出开始 ===")
    logger.info(f"内容长度: {len(content) if content else 0}")

    if not content:
        logger.warning("内容为空")
        return []

    # 记录原始内容的前500字符用于调试
    logger.info(f"原始内容前500字符: {content[:500]}")

    try:
        from bs4 import BeautifulSoup
        has_bs4 = True
        logger.info("使用BeautifulSoup解析")
    except ImportError:
        has_bs4 = False
        logger.warning("BeautifulSoup未安装，使用备用解析方法")

    if has_bs4:
        result = _parse_with_bs4(content, chinese_font, styles, max_width)
    else:
        result = _parse_with_regex(content, chinese_font, styles)

    logger.info(f"生成的PDF元素数量: {len(result)}")
    logger.info(f"=== PDF导出结束 ===")
    return result


def _parse_with_bs4(content, chinese_font, styles, max_width=None):
    """使用BeautifulSoup解析HTML"""
    from bs4 import BeautifulSoup, NavigableString
    from flask import request
    from io import BytesIO
    import urllib.request

    max_width = max_width or 17 * cm
    soup = BeautifulSoup(content, 'html.parser')

    # 定义样式（keepWithNext 避免标题落在页尾；CJK 自动换行让表格不溢出）
    h1_style = ParagraphStyle(
        'H1', parent=styles['Heading1'], fontName=chinese_font, fontSize=18,
        textColor=colors.HexColor('#1f3864'), spaceBefore=16, spaceAfter=10,
        alignment=TA_LEFT, keepWithNext=True, wordWrap='CJK'
    )
    h2_style = ParagraphStyle(
        'H2', parent=styles['Heading2'], fontName=chinese_font, fontSize=15,
        textColor=colors.HexColor('#1f3864'), spaceBefore=14, spaceAfter=8,
        alignment=TA_LEFT, keepWithNext=True, wordWrap='CJK'
    )
    h3_style = ParagraphStyle(
        'H3', parent=styles['Heading3'], fontName=chinese_font, fontSize=13,
        textColor=colors.HexColor('#2e5496'), spaceBefore=12, spaceAfter=6,
        alignment=TA_LEFT, keepWithNext=True, wordWrap='CJK'
    )
    normal_style = ParagraphStyle(
        'Normal', parent=styles['Normal'], fontName=chinese_font, fontSize=10.5,
        leading=17, spaceAfter=7, alignment=TA_LEFT, wordWrap='CJK'
    )
    list_style = ParagraphStyle(
        'List', parent=styles['Normal'], fontName=chinese_font, fontSize=10.5,
        leading=16, leftIndent=22, bulletIndent=8, spaceBefore=2, spaceAfter=4,
        alignment=TA_LEFT, wordWrap='CJK'
    )
    quote_style = ParagraphStyle(
        'Quote', parent=styles['Normal'], fontName=chinese_font, fontSize=10,
        leading=16, leftIndent=10, rightIndent=6, spaceBefore=4, spaceAfter=4,
        textColor=colors.HexColor('#345068'), wordWrap='CJK'
    )
    code_style = ParagraphStyle(
        'Code', parent=styles['Code'], fontName='Courier', fontSize=9,
        leading=13, backColor=colors.HexColor('#f4f6f8'), leftIndent=10,
        rightIndent=10, borderPadding=5, spaceBefore=6, spaceAfter=6,
        textColor=colors.HexColor('#7a1fa2'), wordWrap='CJK'
    )
    cell_style = ParagraphStyle(
        'Cell', parent=styles['Normal'], fontName=chinese_font, fontSize=8.5,
        leading=12, wordWrap='CJK', textColor=colors.black
    )
    cell_head_style = ParagraphStyle(
        'CellHead', parent=cell_style, fontSize=9, leading=12,
        textColor=colors.white
    )

    elements = []

    def clean_text(text):
        """清理文本，处理emoji和特殊字符"""
        if not text:
            return ''
        # 解码HTML实体
        text = html.unescape(text)

        # 替换常见的emoji为文字描述
        emoji_replacements = {
            '☑️': '[完成] ',
            '✅': '[完成] ',
            '☐': '[ ] ',
            '□': '[ ] ',
            '📋': '[文档] ',
            '📞': '[电话] ',
            '📱': '[手机] ',
            '💻': '[电脑] ',
            '🔧': '[工具] ',
            '⚙️': '[设置] ',
            '📊': '[图表] ',
            '📈': '[上升] ',
            '📉': '[下降] ',
            '✨': '[亮点] ',
            '🌟': '[星标] ',
            '⭐': '[星星] ',
            '🔴': '[红] ',
            '🟢': '[绿] ',
            '🔵': '[蓝] ',
            '🟡': '[黄] ',
            '⚠️': '[警告] ',
            '❌': '[错误] ',
            '✔️': '[对勾] ',
            '✓': '[对勾] ',
            '→': '-> ',
            '←': '<- ',
            '⇒': '=> ',
            '•': '* ',  # 项目符号替换为星号
        }

        for emoji, replacement in emoji_replacements.items():
            text = text.replace(emoji, replacement)

        # 规范化空白，但保留换行
        lines = text.split('\n')
        lines = [' '.join(line.split()) for line in lines]
        text = '\n'.join(lines)
        return text.strip()

    def para_text(text):
        """普通文本转 reportlab Paragraph 可安全解析的标记文本。"""
        return html.escape(text or '', quote=False).replace('\n', '<br/>')

    def inline_text(s):
        """保留行内空格的文本节点，做实体转义与 Emoji 替换。"""
        raw = str(s)
        lead = ' ' if raw != raw.lstrip() else ''
        trail = ' ' if raw != raw.rstrip() else ''
        core = clean_text(raw)
        return lead + html.escape(core, quote=False).replace('\n', '<br/>') + trail

    def inline_markup(node):
        """把 HTML 行内标签转换为 reportlab Paragraph 支持的标记。"""
        if isinstance(node, NavigableString):
            return inline_text(node)
        parts = []
        for child in node.children:
            if isinstance(child, NavigableString):
                parts.append(inline_text(child))
                continue
            name = child.name
            if name in ('script', 'style'):
                continue
            if name == 'br':
                parts.append('<br/>')
            elif name in ('strong', 'b'):
                parts.append('<b>' + inline_markup(child) + '</b>')
            elif name in ('em', 'i'):
                parts.append('<i>' + inline_markup(child) + '</i>')
            elif name == 'code':
                code_inner = inline_markup(child)
                # Courier 不含中文字形，行内代码含中文时改用中文字体，避免方框乱码
                face = chinese_font if re.search(r'[^\x00-\x7F]', code_inner) else 'Courier'
                parts.append(f'<font face="{face}" size="8.5" color="#7a1fa2">{code_inner}</font>')
            elif name == 'a':
                href = child.get('href', '')
                label = inline_markup(child) or html.escape(href, quote=False)
                parts.append(f'<link href="{html.escape(href, quote=True)}">{label}</link>' if href else label)
            elif name == 'input' and child.get('type') == 'checkbox':
                parts.append('[x] ' if child.has_attr('checked') else '[ ] ')
            else:
                parts.append(inline_markup(child))
        return ''.join(parts)

    def li_direct_markup(li):
        """列表项自身内容（排除嵌套列表），保留行内格式。"""
        parts = []
        for child in li.children:
            if isinstance(child, NavigableString):
                parts.append(inline_text(child))
            elif getattr(child, 'name', None) not in ('ul', 'ol'):
                parts.append(inline_markup(child))
        return ''.join(parts).strip()

    # 兜底：正文未转成 HTML（纯文本/Markdown）时按空行分段，避免正文整体丢失
    if not re.search(
        r'<(p|div|h[1-6]|ul|ol|table|pre|blockquote|img|br|hr|article|section|main)\b[^>]*>',
        content, re.I
    ):
        for block in re.split(r'\n\s*\n', content.strip()):
            block = clean_text(block)
            if block:
                elements.append(Paragraph(para_text(block), normal_style))
        return elements

    def process_element(element):
        """递归处理元素"""
        nonlocal elements

        if element is None:
            return

        # 跳过script和style
        if element.name in ['script', 'style', 'nav']:
            return

        # 跳过纯文本节点（由父元素处理）
        if isinstance(element, NavigableString):
            return

        # 获取元素的纯文本内容
        text = clean_text(element.get_text(separator='\n', strip=True))

        # 处理标题（保留行内格式，标题不与正文分离）
        if element.name == 'h1':
            markup = inline_markup(element)
            if markup:
                elements.append(Paragraph(markup, h1_style))
        elif element.name == 'h2':
            markup = inline_markup(element)
            if markup:
                elements.append(Paragraph(markup, h2_style))
        elif element.name in ['h3', 'h4', 'h5', 'h6']:
            markup = inline_markup(element)
            if markup:
                elements.append(Paragraph(markup, h3_style))

        # 处理段落（保留加粗、行内代码、链接）
        elif element.name == 'p':
            markup = inline_markup(element)
            if markup:
                elements.append(Paragraph(markup, normal_style))

        # 引用块：整体包成浅蓝底 + 左侧色条，贴近网页预览
        elif element.name == 'blockquote':
            outer = elements
            elements = []
            for child in element.children:
                process_element(child)
            inner = elements
            elements = outer
            if inner:
                quote_table = Table([[inner]], colWidths=[max_width])
                quote_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#eef5fc')),
                    ('LINEBEFORE', (0, 0), (0, -1), 3, colors.HexColor('#409eff')),
                    ('LEFTPADDING', (0, 0), (-1, -1), 10),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                elements.append(quote_table)
                elements.append(Spacer(1, 0.2 * cm))

        # 分隔线
        elif element.name == 'hr':
            elements.append(HRFlowable(
                width='100%', thickness=0.6, color=colors.HexColor('#d0d7de'),
                spaceBefore=6, spaceAfter=8
            ))

        # 处理div（如果包含文本但没有其他块级子元素）
        elif element.name == 'div':
            has_block_children = any(
                child.name in ['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
                               'ul', 'ol', 'table', 'pre', 'blockquote']
                for child in element.children if hasattr(child, 'name')
            )
            if not has_block_children:
                markup = inline_markup(element)
                if markup:
                    elements.append(Paragraph(markup, normal_style))

        # 无序列表
        elif element.name == 'ul':
            items = element.find_all('li', recursive=False)
            for li in items:
                markup = li_direct_markup(li)
                if markup:
                    # SimHei 不含 U+2022，圆点会显示成方框；用中点代替
                    elements.append(Paragraph('· ' + markup, list_style))
                for child in li.find_all(['ul', 'ol'], recursive=False):
                    process_element(child)
            elements.append(Spacer(1, 0.1 * cm))

        # 有序列表
        elif element.name == 'ol':
            items = element.find_all('li', recursive=False)
            for idx, li in enumerate(items, 1):
                markup = li_direct_markup(li)
                if markup:
                    elements.append(Paragraph(f'{idx}. ' + markup, list_style))
                for child in li.find_all(['ul', 'ol'], recursive=False):
                    process_element(child)
            elements.append(Spacer(1, 0.1 * cm))

        # 代码块：等宽字体 + 浅灰底，保留换行
        elif element.name == 'pre':
            markup = inline_markup(element)
            if markup:
                markup = re.sub(r'(<br/>)+$', '', markup)
                elements.append(Paragraph(markup, code_style))
                elements.append(Spacer(1, 0.2 * cm))

        # 表格：单元格用 Paragraph 自动换行，按可用宽度分配列宽，避免溢出页面
        elif element.name == 'table':
            rows = []
            for tr in element.find_all('tr'):
                row = []
                for cell in tr.find_all(['td', 'th']):
                    row.append((inline_markup(cell), cell.name == 'th'))
                if row:
                    rows.append(row)

            if rows:
                col_count = max(len(row) for row in rows)
                weights = []
                for c in range(col_count):
                    plain = [re.sub(r'<[^>]+>', '', row[c][0]) for row in rows if c < len(row)]
                    weights.append(max(8.0, sum(len(x) for x in plain) / max(1, len(plain))))
                total = sum(weights)
                col_widths = [max_width * w / total for w in weights]

                data = []
                for r_idx, row in enumerate(rows):
                    cells = []
                    for c in range(col_count):
                        markup, is_head = row[c] if c < len(row) else ('', False)
                        style = cell_head_style if (r_idx == 0 or is_head) else cell_style
                        cells.append(Paragraph(markup or ' ', style))
                    data.append(cells)

                table = Table(data, colWidths=col_widths, repeatRows=1, hAlign='LEFT')
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2f6fbf')),
                    ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#b7c4d2')),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 5),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                    ('TOPPADDING', (0, 0), (-1, -1), 4),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1),
                     [colors.white, colors.HexColor('#f7f9fc')]),
                ]))
                elements.append(Spacer(1, 0.2 * cm))
                elements.append(table)
                elements.append(Spacer(1, 0.2 * cm))

        # 处理图片
        elif element.name == 'img':
            src = element.get('src', '')
            if src and not src.startswith('data:'):
                logger.info(f"添加图片: {src}")
                try:
                    img_url = src
                    if not img_url.startswith(('http://', 'https://')):
                        base_url = request.host_url.rstrip('/') if hasattr(request, 'host_url') else ''
                        if img_url.startswith('/'):
                            img_url = base_url + img_url
                        else:
                            img_url = base_url + '/' + img_url

                    req = urllib.request.Request(img_url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req, timeout=10) as response:
                        img_data = response.read()

                    img_buffer = BytesIO(img_data)
                    img_max_width, img_max_height = 14 * cm, 10 * cm

                    from PIL import Image as PILImage
                    with PILImage.open(img_buffer) as pil_img:
                        w, h = pil_img.size
                        ratio = min(img_max_width / w, img_max_height / h, 1.0)
                        new_w, new_h = w * ratio, h * ratio

                    img_buffer.seek(0)
                    img = Image(img_buffer, width=new_w, height=new_h)
                    elements.append(Spacer(1, 0.2*cm))
                    elements.append(img)
                    elements.append(Spacer(1, 0.2*cm))
                except Exception as e:
                    logger.warning(f"图片加载失败: {e}")

        # 递归处理子元素（对于容器元素）
        if element.name in ['article', 'section', 'main', 'body', 'html', 'div']:
            for child in element.children:
                if hasattr(child, 'name') or isinstance(child, NavigableString):
                    process_element(child)

    # 处理body或直接使用soup
    body = soup.find('body')
    if body:
        logger.info("从body标签开始解析")
        for child in body.children:
            process_element(child)
    else:
        logger.info("直接解析soup内容")
        for child in soup.children:
            process_element(child)

    return elements


def _parse_with_regex(content, chinese_font, styles):
    """备用：使用正则表达式解析HTML"""
    elements = []

    normal_style = ParagraphStyle(
        'Normal', parent=styles['Normal'], fontName=chinese_font, fontSize=11,
        leading=18, spaceAfter=8, alignment=TA_LEFT
    )

    # 移除script和style
    content = re.sub(r'<script[^>]*>.*?</script>', '', content, flags=re.DOTALL | re.IGNORECASE)
    content = re.sub(r'<style[^>]*>.*?</style>', '', content, flags=re.DOTALL | re.IGNORECASE)

    # 简单的段落分割
    # 先处理块级标签
    content = re.sub(r'</(p|div|h[1-6]|ul|ol|table|pre)>', r'\n\n', content, flags=re.IGNORECASE)
    content = re.sub(r'<(p|div)[^>]*>', '', content, flags=re.IGNORECASE)
    content = re.sub(r'</(p|div)>', '', content, flags=re.IGNORECASE)

    # 处理标题
    for i in range(1, 7):
        content = re.sub(rf'<h{i}[^>]*>(.*?)</h{i}>', r'\n\n【标题】\1\n\n', content, flags=re.DOTALL | re.IGNORECASE)

    # 处理列表
    content = re.sub(r'<li[^>]*>(.*?)</li>', r'\n• \1', content, flags=re.DOTALL | re.IGNORECASE)
    content = re.sub(r'<ul[^>]*>.*?</ul>', lambda m: m.group(0).replace('<li>', '\n• ').replace('</li>', ''), content, flags=re.DOTALL | re.IGNORECASE)

    # 清理其他标签
    content = re.sub(r'<[^>]+>', '', content)

    # 解码HTML实体
    content = html.unescape(content)

    # 分割段落
    paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]

    for para in paragraphs:
        if para.startswith('【标题】'):
            para = para.replace('【标题】', '')
        elements.append(Paragraph(para, normal_style))

    return elements
