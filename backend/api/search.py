"""
全文搜索模块
支持跨资源类型的统一搜索
"""
from flask import Blueprint, request, jsonify
from flask_restful import Api, Resource
from flask_jwt_extended import jwt_required, get_jwt_identity
from utils.api_response import clamp_pagination
from sqlalchemy import or_, and_, func, text
from datetime import datetime
from utils.time_utils import to_utc_iso

search_bp = Blueprint('search', __name__, url_prefix='/search')
search_api = Api(search_bp)

import json
import os
import time
import threading

_HISTORY_LOCK = threading.Lock()
_HISTORY_FILE = os.path.abspath(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'instance', 'search_history.json'
))


def _load_search_history():
    try:
        with open(_HISTORY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save_search_history(data):
    os.makedirs(os.path.dirname(_HISTORY_FILE), exist_ok=True)
    with open(_HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    try:
        os.chmod(_HISTORY_FILE, 0o600)
    except OSError:
        pass

class GlobalSearchResource(Resource):
    """全局搜索 API"""
    
    method_decorators = {'get': [jwt_required()]}
    
    def get(self):
        """跨资源类型搜索"""
        from enhanced_app import db, Bug, Project, User, Material, Contract
        
        # 查询参数
        keyword = request.args.get('q', '').strip()
        types = request.args.getlist('type')  # bug, project, user, task, material, contract
        page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))

        if not keyword:
            return {
                'success': False,
                'message': '搜索关键词不能为空',
                'error': '搜索关键词不能为空'
            }, 400
        if len(keyword) > 100:
            return {
                'success': False,
                'message': '搜索关键词不能超过100个字符',
                'error': '搜索关键词不能超过100个字符'
            }, 400

        if not types:
            types = ['bug', 'project', 'user', 'task']

        # 每类最多取到当前页所需数量，避免固定取 10 条却返回错误分页
        per_type_limit = min(page * per_page, 100)
        results = []
        
        # 搜索 Bugs
        if 'bug' in types:
            bug_query = db.session.query(Bug).filter(
                or_(
                    Bug.title.ilike(f'%{keyword}%'),
                    Bug.description.ilike(f'%{keyword}%'),
                    Bug.status.ilike(f'%{keyword}%')
                )
            )
            bugs = bug_query.limit(per_type_limit).all()
            for bug in bugs:
                results.append({
                    'type': 'bug',
                    'id': bug.id,
                    'title': bug.title,
                    'description': bug.description[:100] if bug.description else None,
                    'status': str(bug.status) if bug.status else None,
                    'priority': str(bug.priority) if bug.priority else None,
                    'severity': str(bug.severity) if bug.severity else None,
                    'url': f'/bugs/{bug.id}',
                    'created_at': to_utc_iso(bug.created_at) if bug.created_at else None
                })
        
        # 搜索 Projects
        if 'project' in types:
            project_query = db.session.query(Project).filter(
                or_(
                    Project.name.ilike(f'%{keyword}%'),
                    Project.code.ilike(f'%{keyword}%'),
                    Project.description.ilike(f'%{keyword}%')
                )
            )
            projects = project_query.limit(per_type_limit).all()
            for project in projects:
                results.append({
                    'type': 'project',
                    'id': project.id,
                    'title': project.name,
                    'code': project.code,
                    'description': project.description[:100] if project.description else None,
                    'status': str(project.status) if project.status else None,
                    'url': f'/projects/{project.id}',
                    'created_at': to_utc_iso(project.created_at) if project.created_at else None
                })
        
        # 搜索 Users
        if 'user' in types:
            user_query = db.session.query(User).filter(
                or_(
                    User.username.ilike(f'%{keyword}%'),
                    User.email.ilike(f'%{keyword}%'),
                    User.first_name.ilike(f'%{keyword}%'),
                    User.last_name.ilike(f'%{keyword}%'),
                    User.department.ilike(f'%{keyword}%')
                )
            )
            users = user_query.limit(per_type_limit).all()
            for user in users:
                results.append({
                    'type': 'user',
                    'id': user.id,
                    'title': user.username,
                    'name': f"{user.first_name or ''} {user.last_name or ''}".strip() or user.username,
                    'email': user.email,
                    'department': user.department,
                    'role': user.role,
                    'url': f'/users/{user.id}',
                    'avatar': user.avatar
                })
        
        # 搜索 Materials
        if 'material' in types:
            try:
                material_query = db.session.query(Material).filter(
                    or_(
                        Material.name.ilike(f'%{keyword}%'),
                        Material.code.ilike(f'%{keyword}%'),
                        Material.spec.ilike(f'%{keyword}%')
                    )
                )
                materials = material_query.limit(per_type_limit).all()
                for material in materials:
                    results.append({
                        'type': 'material',
                        'id': material.id,
                        'title': material.name,
                        'code': material.code,
                        'specification': material.spec,
                        'category': material.category,
                        'url': f'/materials/{material.id}',
                        'created_at': to_utc_iso(material.created_at) if material.created_at else None
                    })
            except:
                pass  # Material 模型字段可能不同
        
        # 搜索 Contracts
        if 'contract' in types:
            try:
                contract_query = db.session.query(Contract).filter(
                    or_(
                        Contract.title.ilike(f'%{keyword}%'),
                        Contract.contract_no.ilike(f'%{keyword}%'),
                        Contract.party_a_name.ilike(f'%{keyword}%'),
                        Contract.party_b_name.ilike(f'%{keyword}%')
                    )
                )
                contracts = contract_query.limit(per_type_limit).all()
                for contract in contracts:
                    results.append({
                        'type': 'contract',
                        'id': contract.id,
                        'title': contract.title,
                        'contract_no': contract.contract_no,
                        'status': str(contract.status) if contract.status else None,
                        'total_amount': contract.total_amount,
                        'url': f'/contracts/{contract.id}',
                        'created_at': to_utc_iso(contract.created_at) if contract.created_at else None
                    })
            except:
                pass
        
        # 按相关性排序（简单的：标题匹配优先）
        def sort_key(item):
            title = item.get('title', '') or ''
            if keyword.lower() in title.lower():
                return 0
            return 1
        
        results.sort(key=sort_key)
        
        # 分页
        start = (page - 1) * per_page
        end = start + per_page
        paginated_results = results[start:end]
        
        total = len(results)
        return {
            'keyword': keyword,
            'types': types,
            'results': paginated_results,
            'total': total,
            'page': page,
            'per_page': per_page,
            'pages': (total + per_page - 1) // per_page
        }

class SearchSuggestionsResource(Resource):
    """搜索建议 API"""
    
    method_decorators = {'get': [jwt_required()]}
    
    def get(self):
        """根据输入提供搜索建议"""
        from enhanced_app import db, Bug, Project, User
        
        keyword = request.args.get('q', '').strip()
        limit = request.args.get('limit', 10, type=int)
        limit = max(1, min(limit or 10, 20))

        if not keyword or len(keyword) < 2 or len(keyword) > 50:
            return {'suggestions': []}
        
        suggestions = []
        
        # Bug 标题建议
        bugs = db.session.query(Bug).filter(
            Bug.title.ilike(f'%{keyword}%')
        ).limit(limit).all()
        for bug in bugs:
            suggestions.append({
                'type': 'bug',
                'text': bug.title,
                'id': bug.id,
                'url': f'/bugs/{bug.id}'
            })
        
        # 项目名称建议
        projects = db.session.query(Project).filter(
            Project.name.ilike(f'%{keyword}%')
        ).limit(limit).all()
        for project in projects:
            suggestions.append({
                'type': 'project',
                'text': project.name,
                'id': project.id,
                'url': f'/projects/{project.id}'
            })
        
        # 用户名建议
        users = db.session.query(User).filter(
            or_(
                User.username.ilike(f'%{keyword}%'),
                User.first_name.ilike(f'%{keyword}%'),
                User.last_name.ilike(f'%{keyword}%')
            )
        ).limit(limit).all()
        for user in users:
            name = f"{user.first_name or ''} {user.last_name or ''}".strip() or user.username
            suggestions.append({
                'type': 'user',
                'text': name,
                'id': user.id,
                'url': f'/users/{user.id}'
            })
        
        return {'suggestions': suggestions[:limit]}

class SearchHistoryResource(Resource):
    """搜索历史 API"""
    
    method_decorators = {'get': [jwt_required()], 'post': [jwt_required()]}
    
    def get(self):
        """获取当前用户的搜索历史（最多 20 条）"""
        user_id = str(get_jwt_identity())
        with _HISTORY_LOCK:
            history = _load_search_history().get(user_id, [])
        return {'history': history}

    def post(self):
        """保存搜索历史（去重，最多保留 20 条）"""
        data = request.get_json(silent=True) or {}
        keyword = str(data.get('keyword') or '').strip()
        if not keyword:
            return {'error': '关键词不能为空'}, 400
        if len(keyword) > 100:
            keyword = keyword[:100]

        user_id = str(get_jwt_identity())
        item = {'keyword': keyword, 'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
        with _HISTORY_LOCK:
            all_history = _load_search_history()
            user_history = [h for h in all_history.get(user_id, []) if h.get('keyword') != keyword]
            user_history.insert(0, item)
            all_history[user_id] = user_history[:20]
            _save_search_history(all_history)
        return {'message': '搜索历史已保存', 'history': user_history[:20]}, 201

# 注册路由
search_api.add_resource(GlobalSearchResource, '/')
search_api.add_resource(SearchSuggestionsResource, '/suggestions')
search_api.add_resource(SearchHistoryResource, '/history')
