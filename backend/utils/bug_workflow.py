"""Bug 工作流统一配置。

使用字符串状态而非 enhanced_app 中的枚举，避免与模型模块产生循环导入。
所有状态写入接口都应通过本模块校验并落地状态字段。
"""

from utils.time_utils import now_china

BUG_STATUS_LABELS = {
    'new': '新建',
    'assigned': '已分配',
    'in_progress': '进行中',
    'fixed': '已修复',
    'resolved': '已解决',
    'verified': '已验证',
    'closed': '已关闭',
    'reopened': '重新打开',
    'rejected': '已拒绝',
    'open': '打开',
}

VALID_BUG_STATUSES = tuple(BUG_STATUS_LABELS.keys())

REQUIRED_FIELD_LABELS = {
    'resolution': '修复说明',
    'reopen_reason': '重新打开原因',
    'reject_reason': '拒绝原因',
    'verification_notes': '验证说明',
    'assigned_to': '解决者',
}

TRANSITION_BUTTON_TYPES = {
    'new': 'info',
    'assigned': 'primary',
    'in_progress': 'primary',
    'fixed': 'warning',
    'resolved': 'success',
    'verified': 'success',
    'closed': 'success',
    'reopened': 'warning',
    'rejected': 'danger',
    'open': 'info',
}

ACTION_BY_TARGET_STATUS = {
    'assigned': 'assign_bug',
    'in_progress': 'update_bug',
    'fixed': 'update_bug',
    'resolved': 'resolve_bug',
    'verified': 'verify_bug',
    'closed': 'close_bug',
    'reopened': 'reopen_bug',
    'rejected': 'reject_bug',
    'new': 'update_bug',
    'open': 'update_bug',
}

# 复用现有权限码，避免引入需要数据迁移的新权限码。
PERMISSION_BY_TARGET_STATUS = {
    'assigned': 'bug:assign',
    'in_progress': 'bug:edit',
    'fixed': 'bug:edit',
    'resolved': 'bug:resolve',
    'verified': 'bug:resolve',
    'closed': 'bug:close',
    'reopened': 'bug:reopen',
    'rejected': 'bug:edit',
    'new': 'bug:edit',
    'open': 'bug:edit',
}

STATUS_PERMISSION_CODES = tuple(sorted(set(PERMISSION_BY_TARGET_STATUS.values())))

# 流转配置：所有合法 from -> to 转换都在这里维护。
TRANSITIONS = {
    # 新建/打开状态的缺陷尚未指定解决者，只允许先「分配处理」；
    # 「开始处理」「拒绝」都需要先有明确的责任人，因此在分配后才开放。
    'new': [
        {'to': 'assigned', 'label': '分配处理', 'required_fields': ['assigned_to']},
    ],
    'open': [
        {'to': 'assigned', 'label': '分配处理', 'required_fields': ['assigned_to']},
    ],
    'assigned': [
        {'to': 'in_progress', 'label': '开始处理'},
        {'to': 'resolved', 'label': '标记解决', 'required_fields': ['resolution']},
        {'to': 'rejected', 'label': '拒绝', 'required_fields': ['reject_reason']},
    ],
    'in_progress': [
        {'to': 'resolved', 'label': '标记解决', 'required_fields': ['resolution']},
        {'to': 'assigned', 'label': '重新分配'},
    ],
    'fixed': [
        {'to': 'verified', 'label': '验证通过', 'required_fields': ['verification_notes']},
        {'to': 'resolved', 'label': '标记解决', 'required_fields': ['resolution']},
        {'to': 'reopened', 'label': '验证失败', 'required_fields': ['reopen_reason']},
    ],
    # 已解决的下一步固定为验证通过，不再直接关闭或重开
    'resolved': [
        {'to': 'verified', 'label': '验证通过', 'required_fields': ['verification_notes']},
    ],
    # 已验证代表验证已通过，下一步只允许关闭；如需返工，应在 fixed/resolved 阶段打回
    'verified': [
        {'to': 'closed', 'label': '关闭'},
    ],
    'closed': [
        {'to': 'reopened', 'label': '重新打开', 'required_fields': ['reopen_reason']},
    ],
    'reopened': [
        {'to': 'assigned', 'label': '重新分配'},
        {'to': 'in_progress', 'label': '开始处理'},
        {'to': 'resolved', 'label': '标记解决', 'required_fields': ['resolution']},
    ],
    'rejected': [
        {'to': 'new', 'label': '恢复为新缺陷', 'required_fields': ['reopen_reason']},
    ],
}


def normalize_status(value):
    """将状态值规范化为小写字符串。"""
    if value is None:
        return ''
    return str(value).strip().lower()


def get_status_label(status):
    """返回状态中文名称。"""
    return BUG_STATUS_LABELS.get(normalize_status(status), str(status or ''))


def get_action_for_status(status):
    """返回目标状态对应的活动类型，用于前端时间线展示。"""
    return ACTION_BY_TARGET_STATUS.get(normalize_status(status), 'update_bug')


def get_permission_for_status(status):
    """返回目标状态对应的权限码。"""
    return PERMISSION_BY_TARGET_STATUS.get(normalize_status(status))


def can_perform_status_transition(status, check_perm):
    """按目标状态对应的权限码判断当前用户是否可执行。"""
    permission = get_permission_for_status(status)
    return not permission or bool(check_perm(permission))


def get_allowed_transitions(status):
    """返回当前状态允许的流转动作，供前端动态渲染按钮。"""
    current = normalize_status(status)
    transitions = []
    for item in TRANSITIONS.get(current, []):
        transition = dict(item)
        transition['from_status'] = current
        transition['required_fields'] = list(item.get('required_fields', []))
        transition['type'] = TRANSITION_BUTTON_TYPES.get(item['to'], 'info')
        transition['status_label'] = get_status_label(item['to'])
        transitions.append(transition)
    return transitions


# 流转时需要在活动/审计记录中留痕的原因类字段
TRACE_FIELD_LABELS = {
    'resolution': '解决方案',
    'resolution_version': '解决版本',
    'reopen_reason': '重开原因',
    'reject_reason': '拒绝原因',
    'verification_notes': '验证说明',
}


def build_transition_field_changes(from_status, to_status, data=None):
    """构造统一的状态变更字段记录，避免各流转入口遗漏原因字段。"""
    changes = [{
        'field': 'status',
        'field_label': '状态',
        'old_value': normalize_status(from_status),
        'new_value': normalize_status(to_status),
    }]
    payload = data or {}
    for field, label in TRACE_FIELD_LABELS.items():
        value = payload.get(field)
        if isinstance(value, str):
            value = value.strip()
        if value not in (None, ''):
            changes.append({
                'field': field,
                'field_label': label,
                'old_value': '',
                'new_value': value,
            })
    return changes


def get_transition_reason_summary(data=None):
    """返回用于审计详情的原因摘要，保证必填原因不会丢失。"""
    payload = data or {}
    parts = []
    for field, label in TRACE_FIELD_LABELS.items():
        value = payload.get(field)
        if isinstance(value, str):
            value = value.strip()
        if value not in (None, ''):
            parts.append(f'{label}: {value}')
    return '，'.join(parts)


def validate_transition(from_status, to_status, data=None):
    """校验状态流转是否合法。返回 (是否允许, 错误信息)。"""
    current = normalize_status(from_status)
    target = normalize_status(to_status)
    payload = data or {}

    if not target:
        return False, '目标状态不能为空'
    if target not in VALID_BUG_STATUSES:
        return False, f'无效的状态值: {target}'
    if current == target:
        return True, ''

    allowed = {item['to']: item for item in TRANSITIONS.get(current, [])}
    if target not in allowed:
        allowed_text = '、'.join(get_status_label(s) for s in allowed) or '无'
        return False, f'不允许从「{get_status_label(current)}」变更为「{get_status_label(target)}」，当前允许: {allowed_text}'

    for field in allowed[target].get('required_fields', []):
        value = payload.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            label = REQUIRED_FIELD_LABELS.get(field, field)
            return False, f'变更为「{get_status_label(target)}」需要提供{label}'

    return True, ''


def apply_status_transition(bug, new_status, user_id=None, data=None):
    """统一落地状态变更及关联时间/人员字段。返回变更前状态。"""
    payload = data or {}
    target = normalize_status(new_status)
    old_status = normalize_status(bug.status)

    if old_status == target:
        return old_status

    bug.status = target
    bug.updated_at = now_china()

    if payload.get('assigned_to') not in (None, ''):
        try:
            bug.assigned_to = int(payload['assigned_to'])
        except (TypeError, ValueError):
            pass

    # 分配处理时同步登记「解决者」，分配后该用户即为责任人（可开始处理/标记解决）
    if target == 'assigned':
        resolver_id = payload.get('resolved_by') or payload.get('resolver_id')
        if resolver_id not in (None, ''):
            try:
                bug.resolved_by = int(resolver_id)
            except (TypeError, ValueError):
                pass

    if target == 'resolved':
        bug.resolved_at = now_china()
        try:
            bug.resolved_by = int(user_id) if user_id is not None else None
        except (TypeError, ValueError):
            bug.resolved_by = None
        if payload.get('resolution'):
            bug.resolution = payload['resolution']
        if payload.get('resolution_version'):
            bug.resolution_version = payload['resolution_version']
        if not bug.verifier_id:
            bug.verifier_id = bug.reported_by
    elif target == 'verified':
        bug.verified_at = now_china()
        try:
            bug.verified_by = int(user_id) if user_id is not None else None
        except (TypeError, ValueError):
            bug.verified_by = None
        if payload.get('verification_notes') and not bug.resolution:
            bug.resolution = payload['verification_notes']
    elif target == 'closed':
        if not bug.closed_at:
            bug.closed_at = now_china()
    elif target == 'reopened':
        bug.reopened_count = (bug.reopened_count or 0) + 1
        bug.resolved_at = None
        bug.resolved_by = None
        bug.closed_at = None
        bug.verified_at = None
        bug.verified_by = None
    elif target == 'rejected' and payload.get('reject_reason'):
        bug.resolution = f"拒绝原因：{payload['reject_reason']}"

    return old_status
