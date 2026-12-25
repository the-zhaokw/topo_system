# -*- coding: utf-8 -*-
"""数据范围（Scope）执行层。

设计原则
--------
1. 权限码回答「能不能做」，scope 回答「能对哪些行做」。缺一不可。
2. scope 只会从授权里**收窄**，不会因为职位名、角色名被放大。
3. 判定顺序与 check_permission 一致：
      平台管理员 → ALL
      custom.denied → 无权限（None）
      custom.allowed → 取职位默认范围（无职位则 SELF），不放大到 ALL
      职位 grants → code@scope（缺省用 positions.scope）
      其余 → None
4. 任何无法判定归属的情况一律降为最窄（空集），绝不降为 ALL。

scope 由窄到宽：SELF < ASSIGNED < PROJECT < DEPT < ALL
"""

import logging

from sqlalchemy import or_

logger = logging.getLogger(__name__)

SCOPES = ('ALL', 'DEPT', 'PROJECT', 'ASSIGNED', 'SELF')
SCOPE_RANK = {'SELF': 0, 'ASSIGNED': 1, 'PROJECT': 2, 'DEPT': 3, 'ALL': 4}

# 「只看自己的」范围：需要额外按归属列过滤
_OWN_SCOPES = ('SELF', 'ASSIGNED')
# 「项目内」范围：按项目成员过滤
_PROJECT_SCOPES = ('PROJECT',)


def _models():
    from enhanced_app import db, Project, ProjectMember, User
    return db, Project, ProjectMember, User


def _custom_perms(user):
    try:
        perms = user.get_custom_permissions() or {}
    except Exception:
        return {}, {}
    allowed = set(perms.get('allowed') or [])
    denied = set(perms.get('denied') or [])
    return allowed, denied


def _position_default_scope(user):
    info = user.get_position_info() if hasattr(user, 'get_position_info') else None
    if not info:
        return None
    scope = (getattr(info, 'scope', None) or 'SELF').upper()
    return scope if scope in SCOPE_RANK else 'SELF'


def effective_scope(user, code):
    """返回该用户对某权限码的有效范围；无权限返回 None。"""
    if user is None:
        return None

    if getattr(user, 'is_super_admin', False) or getattr(user, 'is_admin', False):
        return 'ALL'

    allowed, denied = _custom_perms(user)
    if code in denied:
        return None

    default_scope = _position_default_scope(user)

    info = user.get_position_info() if hasattr(user, 'get_position_info') else None
    granted_scope = None
    if info:
        try:
            from utils.grants import parse_grants, resolve_scope
            grants = parse_grants(info.permissions, default_scope or 'SELF')
            granted_scope = resolve_scope(grants, code)
        except Exception as exc:  # 配置脏数据不应导致 500
            logger.warning('解析职位授权失败 user=%s code=%s: %s',
                           getattr(user, 'id', None), code, exc)

    if code in allowed:
        # 显式授予的权限码不带范围信息：
        # - 职位里已有同码授权 → 沿用职位的显式范围（不能被 allowed 收窄）
        # - 否则用职位默认范围；无职位用户（dt_ 同步账号）降为 SELF
        return granted_scope or default_scope or 'SELF'

    return granted_scope


def _member_project_ids(user):
    """我参与 / 我负责的项目 id 集合（PROJECT / ASSIGNED / SELF 的边界）。"""
    db, Project, ProjectMember, _ = _models()
    uid = getattr(user, 'id', None)
    if not uid:
        return []
    rows = db.session.query(ProjectMember.project_id).filter(
        ProjectMember.user_id == uid
    ).all()
    ids = {r[0] for r in rows}
    rows = db.session.query(Project.id).filter(
        or_(Project.owner_id == uid, Project.manager_id == uid)
    ).all()
    ids.update(r[0] for r in rows)
    return sorted(ids)


def _department_project_ids(user):
    """本部门可见的项目 id 集合（DEPT 的边界）。

    项目本身没有 department 字段，以「项目成员所属部门」「负责人所属部门」
    反推项目归属；无法反推的项目不对部门经理开放。
    """
    db, Project, ProjectMember, User = _models()
    dept = (getattr(user, 'department', None) or '').strip()
    if not dept:
        return []
    ids = set()
    rows = db.session.query(ProjectMember.project_id).join(
        User, User.id == ProjectMember.user_id
    ).filter(User.department == dept).all()
    ids.update(r[0] for r in rows)
    rows = db.session.query(Project.id).join(
        User, User.id == Project.owner_id
    ).filter(User.department == dept).all()
    ids.update(r[0] for r in rows)
    rows = db.session.query(Project.id).join(
        User, User.id == Project.manager_id
    ).filter(User.department == dept).all()
    ids.update(r[0] for r in rows)
    return sorted(ids)


def visible_project_ids(user, scope):
    """scope 对应的可见项目 id 列表；ALL 返回 None（不限制）。"""
    if scope == 'ALL':
        return None
    if scope == 'DEPT':
        return _department_project_ids(user)
    return _member_project_ids(user)


def apply_project_scope(query, project_col, user, code, own_cols=()):
    """按 scope 收窄查询。

    project_col: 目标表的项目外键列，如 Bug.project_id
    own_cols:    「自己的」判定列，如 (Bug.reported_by, Bug.assigned_to)；
                 仅 SELF/ASSIGNED 生效，用于在成员项目内进一步收窄。
    """
    scope = effective_scope(user, code)
    if scope is None:
        return query.filter(False)

    if scope == 'ALL':
        return query

    ids = visible_project_ids(user, scope)

    project_cond = project_col.in_(ids) if ids else None

    if scope in _OWN_SCOPES and own_cols:
        # SELF / ASSIGNED 只看归属记录；不能把项目条件并用 or_ 叠上去，
        # 否则「只看自己」会退化成「看整个项目」。
        return query.filter(or_(*[col == getattr(user, 'id', None) for col in own_cols]))

    if project_cond is None:
        # 没有任何可见项目：返回空集，绝不退化为全量
        return query.filter(False)

    return query.filter(project_cond)


def can_access_project(user, code, project_id):
    """当前用户能否在指定项目上行使该权限码。"""
    scope = effective_scope(user, code)
    if scope is None:
        return False
    if scope == 'ALL':
        return True
    if scope == 'DEPT':
        ids = _department_project_ids(user)
    else:
        ids = _member_project_ids(user)
    try:
        return int(project_id) in ids
    except (TypeError, ValueError):
        return False


def can_access_record(user, code, project_id=None, owner_ids=()):
    """记录级判定：项目范围 + 可选的归属列（SELF/ASSIGNED）。"""
    scope = effective_scope(user, code)
    if scope is None:
        return False
    if scope == 'ALL':
        return True

    uid = getattr(user, 'id', None)
    if scope in _OWN_SCOPES:
        # SELF / ASSIGNED 只放行归属自己的记录，不能回退到项目范围，
        # 否则「只看自己」会退化为「看整个项目」，与 apply_project_scope 口径冲突。
        # 命中 owner 时直接放行，也保证记录不再关联项目时本人仍可查看。
        if not owner_ids or uid is None:
            return False
        return uid in {o for o in owner_ids if o is not None}

    if project_id is None:
        return False
    return can_access_project(user, code, project_id)
