"""
工作日志API - 个人工作台计划功能
"""
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from utils.time_utils import to_utc_iso, now_china, parse_iso_date
from utils.api_response import clamp_pagination, error_response
import json
import logging

logger = logging.getLogger(__name__)

work_logs_bp = Blueprint('work_logs', __name__, url_prefix='/work-logs')

def get_models():
    from enhanced_app import User, Activity, WorkLog, db
    return User, Activity, WorkLog, db

def log_activity(action, description, target_type, target_id, user_id):
    """记录活动日志"""
    from enhanced_app import Activity, db
    activity = Activity(
        action=action,
        description=description,
        performed_by=user_id,
        target_type=target_type,
        target_id=target_id
    )
    db.session.add(activity)
    db.session.commit()


def _is_admin_user(user):
    """与知识库 check_admin 保持一致的平台管理员判定"""
    if not user:
        return False
    if hasattr(user, 'is_system_admin'):
        return bool(user.is_system_admin())
    return bool(getattr(user, 'is_super_admin', False) or getattr(user, 'is_admin', False))


def _get_visible_articles_query(db, user_id, is_admin):
    """候选文章查询：与知识库列表的数据级隔离保持一致（私有文章仅作者和管理员可见）"""
    from enhanced_app import KnowledgeArticle
    from sqlalchemy import or_
    query = KnowledgeArticle.query
    if not is_admin:
        query = query.filter(or_(
            KnowledgeArticle.is_public == 1,
            KnowledgeArticle.author_id == user_id
        ))
    return query


def _normalize_article_id(article_id, db, user_id, is_admin):
    """校验关联文章 ID，返回 (article_id, error_message)"""
    if article_id in (None, '', 0, '0'):
        return None, None
    try:
        article_id = int(article_id)
    except (ValueError, TypeError):
        return None, '关联文章 ID 无效'
    article = _get_visible_articles_query(db, user_id, is_admin).filter_by(id=article_id).first()
    if not article:
        return None, '关联文章不存在或无权限访问'
    return article_id, None


@work_logs_bp.route('/article-candidates', methods=['GET'])
@jwt_required()
def get_article_candidates():
    """获取工作日志可关联的知识库文章候选列表"""
    from enhanced_app import KnowledgeArticle
    User, _, _, db = get_models()

    user_id = get_jwt_identity()
    current_user = db.session.get(User, int(user_id))
    is_admin = _is_admin_user(current_user)
    keyword = (request.args.get('keyword') or '').strip()
    query = _get_visible_articles_query(db, int(user_id), is_admin)
    if keyword:
        query = query.filter(KnowledgeArticle.title.ilike(f'%{keyword}%'))
    articles = query.order_by(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id.desc()).limit(500).all()
    return jsonify({
        'articles': [
            {
                'id': art.id,
                'title': art.title,
                'status': art.status,
                'category_name': art.category.name if art.category else None,
                'author_name': art.author_name or (art.author.username if art.author else None)
            }
            for art in articles
        ]
    }), 200

@work_logs_bp.route('/', methods=['GET'])
@jwt_required()
def get_work_logs():
    """获取工作日志列表
    - 项目日志视图（传入project_id）：显示该项目下所有人的日志
    - 个人工作日志视图（不传project_id）：只显示当前登录用户的日志
    - 部门经理：可查看本部门所有员工的日志
    """
    User, Activity, WorkLog, db = get_models()
    from enhanced_app import ProjectLog

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    user_role = current_user.role if current_user else None

    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))
    log_date = request.args.get('log_date')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    start_dt = parse_iso_date(start_date) if start_date else None
    end_dt = parse_iso_date(end_date) if end_date else None
    work_type = request.args.get('work_type')
    status = request.args.get('status')
    project_id = request.args.get('project_id', type=int)
    user_id = request.args.get('user_id', type=int)
    sort_by = (request.args.get('sort_by') or '').strip()
    sort_order = (request.args.get('sort_order') or 'desc').strip().lower()

    is_department_manager = user_role == 'department_manager' if user_role else False

    if project_id:
        # === 项目日志视图：显示该项目下所有人的日志 ===
        work_query = WorkLog.query.filter(WorkLog.project_id == project_id)
    elif is_department_manager:
        # === 部门经理个人视图：本部门所有员工的日志 ===
        department_users = User.query.filter_by(department=current_user.department).with_entities(User.id).all()
        department_user_ids = [u.id for u in department_users]
        if user_id and user_id in department_user_ids:
            work_query = WorkLog.query.filter(WorkLog.user_id == user_id)
        else:
            work_query = WorkLog.query.filter(WorkLog.user_id.in_(department_user_ids))
    else:
        # === 个人工作日志视图：只显示当前登录用户的 ===
        work_query = WorkLog.query.filter(WorkLog.user_id == int(current_user_id))

    if log_date:
        work_query = work_query.filter(WorkLog.log_date >= parse_iso_date(log_date))
    if start_dt:
        work_query = work_query.filter(WorkLog.log_date >= start_dt.date())
    if end_dt:
        work_query = work_query.filter(WorkLog.log_date <= end_dt.date())
    if work_type:
        work_query = work_query.filter(WorkLog.work_type == work_type)
    if status:
        work_query = work_query.filter(WorkLog.status == status)

    work_logs = work_query.order_by(WorkLog.log_date.desc(), WorkLog.created_at.desc()).all()
    all_logs = []
    for log in work_logs:
        log_dict = log.to_dict()
        log_dict['log_source'] = 'work_log'
        all_logs.append(log_dict)

    # === 查询项目日志（合并显示） ===
    if project_id:
        # 项目日志视图：显示该项目的所有项目日志
        project_query = ProjectLog.query.filter(ProjectLog.project_id == project_id)
    else:
        # 个人工作日志视图：只显示当前登录用户的项目日志
        project_query = ProjectLog.query.filter(ProjectLog.created_by == int(current_user_id))

    if log_date:
        project_query = project_query.filter(ProjectLog.logged_at >= parse_iso_date(log_date))
    if start_dt:
        project_query = project_query.filter(ProjectLog.logged_at >= start_dt)
    if end_dt:
        project_query = project_query.filter(ProjectLog.logged_at < end_dt + timedelta(days=1))
    if work_type:
        project_query = project_query.filter(ProjectLog.log_type == work_type)
    if status:
        if status == 'completed':
            project_query = project_query.filter(ProjectLog.status.in_(['published', 'archived']))
        elif status == 'draft':
            project_query = project_query.filter(ProjectLog.status == 'draft')

    project_logs = project_query.order_by(ProjectLog.created_at.desc()).all()
    for log in project_logs:
        log_dict = log.to_dict()
        log_dict['log_source'] = 'project_log'
        log_dict['project_log_id'] = log.id
        log_dict['user_id'] = log.created_by
        log_dict['user_name'] = log_dict.get('creator_name', '')
        log_dict['log_date'] = to_utc_iso(log.logged_at) if log.logged_at else (log.created_at.isoformat() if log.created_at else None)
        log_dict['work_type'] = log.log_type
        log_dict['hours_spent'] = 0
        if log.status in ('published', 'archived'):
            log_dict['status'] = 'completed'
        all_logs.append(log_dict)

    # 合并后排序：默认按日期和创建时间；支持按 ID 顺序/倒序（服务端排序，保证跨页一致）
    if sort_by == 'id' and sort_order in ('asc', 'desc'):
        all_logs.sort(
            key=lambda x: (int(x.get('id') or 0), 0 if x.get('log_source') == 'work_log' else 1),
            reverse=(sort_order == 'desc')
        )
    else:
        all_logs.sort(key=lambda x: (x.get('log_date') or '', x.get('created_at') or ''), reverse=(sort_order != 'asc'))

    # 内存分页
    total = len(all_logs)
    start = (page - 1) * per_page
    end = start + per_page
    paginated_logs = all_logs[start:end]

    return jsonify({
        'logs': paginated_logs,
        'total': total,
        'page': page,
        'pages': (total + per_page - 1) // per_page if per_page > 0 else 1,
        'per_page': per_page
    }), 200

@work_logs_bp.route('/department', methods=['GET'])
@jwt_required()
def get_department_work_logs():
    """按员工分组返回部门工作日志；超级管理员可查看全部员工。"""
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    if not current_user:
        return jsonify({'error': '用户不存在'}), 404

    is_super_admin = bool(getattr(current_user, 'is_super_admin', False) or getattr(current_user, 'is_admin', False))
    is_department_manager = current_user.role == 'department_manager'
    if not is_department_manager and hasattr(current_user, 'is_department_manager'):
        try:
            is_department_manager = bool(current_user.is_department_manager())
        except Exception:
            is_department_manager = False
    if not is_department_manager and current_user.position:
        is_department_manager = '经理' in current_user.position or '主管' in current_user.position

    if not is_super_admin and not is_department_manager:
        return jsonify({'error': '无权限查看部门日志'}), 403

    if is_super_admin:
        users = User.query.all()
    else:
        users = User.query.filter_by(department=current_user.department).all()

    user_map = {user.id: user for user in users}
    user_ids = list(user_map.keys())
    if not user_ids:
        return jsonify({'groups': [], 'total_users': 0, 'total_logs': 0}), 200

    query = WorkLog.query.filter(WorkLog.user_id.in_(user_ids))
    log_date = request.args.get('log_date')
    work_type = request.args.get('work_type')
    status = request.args.get('status')
    keyword = (request.args.get('keyword') or '').strip()

    if log_date:
        query = query.filter(WorkLog.log_date >= parse_iso_date(log_date))
    if work_type:
        query = query.filter(WorkLog.work_type == work_type)
    if status:
        query = query.filter(WorkLog.status == status)
    if keyword:
        matched_ids = [uid for uid, user in user_map.items() if keyword in (user.username or '')]
        query = query.filter(WorkLog.user_id.in_(matched_ids or [-1]))

    logs = query.order_by(WorkLog.log_date.desc(), WorkLog.created_at.desc()).all()

    grouped = {}
    for user_id, user in user_map.items():
        grouped[user_id] = {
            'user_id': user_id,
            'user_name': user.username,
            'department': user.department or '',
            'position': user.position or '',
            'total': 0,
            'logs': []
        }
    for log in logs:
        group = grouped.get(log.user_id)
        if not group:
            continue
        log_dict = log.to_dict()
        log_dict['log_source'] = 'work_log'
        group['logs'].append(log_dict)
        group['total'] += 1

    groups = [group for group in grouped.values() if group['logs']]
    groups.sort(key=lambda item: item['user_name'] or '')

    return jsonify({
        'groups': groups,
        'total_users': len(groups),
        'total_logs': sum(group['total'] for group in groups)
    }), 200


@work_logs_bp.route('/<int:log_id>', methods=['GET'])
@jwt_required()
def get_work_log(log_id):
    """获取单个工作日志详情"""
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    user_role = current_user.role if current_user else None
    work_log = WorkLog.query.get(log_id)

    if not work_log:
        return jsonify({'error': '工作日志不存在'}), 404

    has_full_access = user_role in ['admin', 'manager', 'project_manager'] if user_role else False

    is_department_manager = user_role == 'department_manager' if user_role else False
    if is_department_manager:
        department_users = User.query.filter_by(department=current_user.department).with_entities(User.id).all()
        department_user_ids = [u.id for u in department_users]
        is_in_department = work_log.user_id in department_user_ids
    else:
        is_in_department = False

    if not has_full_access and not is_in_department and work_log.user_id != int(current_user_id):
        return jsonify({'error': '无权限查看此工作日志'}), 403

    return jsonify(work_log.to_dict()), 200

@work_logs_bp.route('/', methods=['POST'])
@jwt_required()
def create_work_log():
    """创建工作日志"""
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    data = request.get_json()

    if not data.get('title'):
        return jsonify({'error': '标题不能为空'}), 400
    if not data.get('content'):
        return jsonify({'error': '内容不能为空'}), 400
    if not data.get('log_date'):
        return jsonify({'error': '日期不能为空'}), 400

    allowed_fields = {'title', 'content', 'log_date', 'work_type', 'project_id', 'article_id', 'hours_spent', 'status'}
    filtered_data = {k: v for k, v in data.items() if k in allowed_fields}

    current_user = db.session.get(User, int(current_user_id))
    article_id, article_err = _normalize_article_id(
        filtered_data.get('article_id'), db, int(current_user_id), _is_admin_user(current_user))
    if article_err:
        return jsonify({'error': article_err}), 400

    work_log = WorkLog(
        user_id=int(current_user_id),
        title=filtered_data.get('title'),
        content=filtered_data.get('content'),
        log_date=parse_iso_date(filtered_data.get('log_date')),
        work_type=filtered_data.get('work_type', 'daily'),
        project_id=filtered_data.get('project_id'),
        article_id=article_id,
        hours_spent=filtered_data.get('hours_spent', 0.0),
        status=filtered_data.get('status', 'draft')
    )
    db.session.add(work_log)
    db.session.flush()

    # 员工新增日志后，同步给同部门经理和超级管理员“待我查看”
    try:
        from enhanced_app import Notification
        creator = db.session.get(User, int(current_user_id))
        if creator:
            recipient_ids = []
            all_users = User.query.all()
            for member in all_users:
                if member.id == int(current_user_id):
                    continue

                is_department_manager = False
                if creator.department and member.department == creator.department:
                    is_department_manager = member.role == 'department_manager'
                    if not is_department_manager and hasattr(member, 'is_department_manager'):
                        try:
                            is_department_manager = bool(member.is_department_manager())
                        except Exception:
                            is_department_manager = False

                is_super_admin = bool(getattr(member, 'is_super_admin', False)) or bool(getattr(member, 'is_admin', False))

                if (is_department_manager or is_super_admin) and member.id not in recipient_ids:
                    recipient_ids.append(member.id)

            author_name = creator.username or '部门成员'
            for recipient_id in recipient_ids:
                # 直接写库，不调用 create_notification，避免触发邮件提醒
                db.session.add(Notification(
                    user_id=recipient_id,
                    type='work_log',
                    title='新增工作日志待查看',
                    content=f'{author_name} 新增了工作日志：{work_log.title}',
                    link=f'/work-logs/{work_log.id}',
                    is_read=False,
                    created_at=now_china()
                ))
    except Exception as e:
        logger.warning(f'创建工作日志待查看通知失败: {str(e)}')

    db.session.commit()

    log_activity('create', f'创建工作日志：{work_log.title}', 'work_log', work_log.id, int(current_user_id))

    return jsonify({
        'message': '工作日志创建成功',
        'log': work_log.to_dict()
    }), 201

@work_logs_bp.route('/<int:log_id>', methods=['PUT'])
@jwt_required()
def update_work_log(log_id):
    """更新工作日志"""
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    user_role = current_user.role if current_user else None
    data = request.get_json()

    work_log = WorkLog.query.get(log_id)

    if not work_log:
        return jsonify({'error': '工作日志不存在'}), 404

    has_full_access = user_role in ['admin', 'manager', 'project_manager'] if user_role else False

    is_department_manager = user_role == 'department_manager' if user_role else False
    if is_department_manager:
        department_users = User.query.filter_by(department=current_user.department).with_entities(User.id).all()
        department_user_ids = [u.id for u in department_users]
        is_in_department = work_log.user_id in department_user_ids
    else:
        is_in_department = False

    if not has_full_access and not is_in_department and work_log.user_id != int(current_user_id):
        return jsonify({'error': '无权限修改此工作日志'}), 403

    field_changes = []

    if 'title' in data and data['title'] != work_log.title:
        field_changes.append({'field': 'title', 'old_value': work_log.title, 'new_value': data['title']})
        work_log.title = data['title']

    if 'content' in data and data['content'] != work_log.content:
        field_changes.append({'field': 'content', 'old_value': work_log.content, 'new_value': data['content']})
        work_log.content = data['content']

    if 'log_date' in data:
        new_date = parse_iso_date(data['log_date'])
        if new_date != work_log.log_date:
            field_changes.append({'field': 'log_date', 'old_value': work_log.log_date.isoformat(), 'new_value': data['log_date']})
            work_log.log_date = new_date

    if 'work_type' in data and data['work_type'] != work_log.work_type:
        field_changes.append({'field': 'work_type', 'old_value': work_log.work_type, 'new_value': data['work_type']})
        work_log.work_type = data['work_type']

    if 'project_id' in data:
        old_project = work_log.project_id
        new_project = data['project_id']
        if old_project != new_project:
            field_changes.append({'field': 'project_id', 'old_value': str(old_project) if old_project else None, 'new_value': str(new_project) if new_project else None})
            work_log.project_id = new_project

    if 'article_id' in data:
        new_article_id, article_err = _normalize_article_id(
            data['article_id'], db, int(current_user_id), _is_admin_user(current_user))
        if article_err:
            return jsonify({'error': article_err}), 400
        if work_log.article_id != new_article_id:
            field_changes.append({
                'field': 'article_id',
                'old_value': str(work_log.article_id) if work_log.article_id else None,
                'new_value': str(new_article_id) if new_article_id else None
            })
            work_log.article_id = new_article_id

    if 'hours_spent' in data and data['hours_spent'] != work_log.hours_spent:
        field_changes.append({'field': 'hours_spent', 'old_value': work_log.hours_spent, 'new_value': data['hours_spent']})
        work_log.hours_spent = data['hours_spent']

    if 'status' in data and data['status'] != work_log.status:
        field_changes.append({'field': 'status', 'old_value': work_log.status, 'new_value': data['status']})
        work_log.status = data['status']

    work_log.updated_at = now_china()

    db.session.commit()

    if field_changes:
        log_activity('update', f'更新工作日志：{work_log.title}', 'work_log', work_log.id, int(current_user_id))

    return jsonify({
        'message': '工作日志更新成功',
        'log': work_log.to_dict()
    }), 200

@work_logs_bp.route('/<int:log_id>', methods=['DELETE'])
@jwt_required()
def delete_work_log(log_id):
    """删除工作日志"""
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    user_role = current_user.role if current_user else None
    work_log = WorkLog.query.get(log_id)

    if not work_log:
        return jsonify({'error': '工作日志不存在'}), 404

    has_full_access = user_role in ['admin', 'manager', 'project_manager'] if user_role else False

    is_department_manager = user_role == 'department_manager' if user_role else False
    if is_department_manager:
        department_users = User.query.filter_by(department=current_user.department).with_entities(User.id).all()
        department_user_ids = [u.id for u in department_users]
        is_in_department = work_log.user_id in department_user_ids
    else:
        is_in_department = False

    if not has_full_access and not is_in_department and work_log.user_id != int(current_user_id):
        return jsonify({'error': '无权限删除此工作日志'}), 403

    log_title = work_log.title
    db.session.delete(work_log)
    db.session.commit()

    log_activity('delete', f'删除工作日志：{log_title}', 'work_log', log_id, int(current_user_id))

    return jsonify({'message': '工作日志删除成功'}), 200

@work_logs_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_work_log_stats():
    """获取工作日志统计
    - 项目日志视图（传入project_id）：统计该项目下所有人的日志
    - 个人工作日志视图（不传project_id）：只统计当前登录用户的日志
    - 部门经理：可查看本部门所有员工日志的统计
    """
    User, Activity, WorkLog, db = get_models()

    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    user_role = current_user.role if current_user else None
    project_id = request.args.get('project_id', type=int)
    user_id = request.args.get('user_id', type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    start_dt = parse_iso_date(start_date) if start_date else None
    end_dt = parse_iso_date(end_date) if end_date else None

    is_department_manager = user_role == 'department_manager' if user_role else False

    if project_id:
        # === 项目日志视图：统计该项目下所有人的日志 ===
        query_filter = WorkLog.query.filter(WorkLog.project_id == project_id)
    elif is_department_manager:
        # === 部门经理个人视图 ===
        department_users = User.query.filter_by(department=current_user.department).with_entities(User.id).all()
        department_user_ids = [u.id for u in department_users]
        if user_id and user_id in department_user_ids:
            query_filter = WorkLog.query.filter(WorkLog.user_id == user_id)
        else:
            query_filter = WorkLog.query.filter(WorkLog.user_id.in_(department_user_ids))
    else:
        # === 个人工作日志视图：只统计当前登录用户的 ===
        query_filter = WorkLog.query.filter(WorkLog.user_id == int(current_user_id))

    if start_dt:
        query_filter = query_filter.filter(WorkLog.log_date >= start_dt.date())
    if end_dt:
        query_filter = query_filter.filter(WorkLog.log_date <= end_dt.date())

    total_logs = query_filter.count()
    draft_logs = query_filter.filter(WorkLog.status == 'draft').count()
    completed_logs = query_filter.filter(WorkLog.status == 'completed').count()
    total_hours = db.session.query(db.func.sum(WorkLog.hours_spent)).select_from(WorkLog).where(
        query_filter.whereclause
    ).scalar() or 0

    # === 合并项目日志统计 ===
    from enhanced_app import ProjectLog
    if project_id:
        p_query = ProjectLog.query.filter(ProjectLog.project_id == project_id)
    else:
        p_query = ProjectLog.query.filter(ProjectLog.created_by == int(current_user_id))

    if start_dt:
        p_query = p_query.filter(ProjectLog.logged_at >= start_dt)
    if end_dt:
        p_query = p_query.filter(ProjectLog.logged_at < end_dt + timedelta(days=1))

    total_logs += p_query.count()
    draft_logs += p_query.filter(ProjectLog.status == 'draft').count()
    completed_logs += p_query.filter(ProjectLog.status.in_(['published', 'archived'])).count()

    return jsonify({
        'total_logs': total_logs,
        'draft_logs': draft_logs,
        'completed_logs': completed_logs,
        'total_hours': float(total_hours)
    }), 200