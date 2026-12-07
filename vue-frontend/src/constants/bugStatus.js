// Bug 状态统一文案与流转配置，与后端 utils/bug_workflow.py 保持一致

export const BUG_STATUS_LABELS = {
  new: '新建',
  assigned: '已分配',
  in_progress: '进行中',
  fixed: '已修复',
  resolved: '已解决',
  verified: '已验证',
  closed: '已关闭',
  reopened: '重新打开',
  rejected: '已拒绝',
  open: '打开'
}

export const BUG_STATUS_TYPES = {
  new: 'info',
  assigned: 'primary',
  in_progress: 'warning',
  fixed: 'success',
  resolved: 'success',
  verified: 'success',
  closed: 'info',
  reopened: 'warning',
  rejected: 'danger',
  open: 'danger'
}

export const STATUS_OPTIONS = Object.keys(BUG_STATUS_LABELS).map(value => ({
  value,
  label: BUG_STATUS_LABELS[value]
}))

export const getBugStatusText = (status) => BUG_STATUS_LABELS[status] || status || ''

export const getBugStatusType = (status) => BUG_STATUS_TYPES[status] || 'info'

// 与后端 utils/bug_workflow.py 的目标状态权限映射保持一致
export const BUG_STATUS_PERMISSION_CODES = {
  assigned: 'bug:assign',
  in_progress: 'bug:edit',
  fixed: 'bug:edit',
  resolved: 'bug:resolve',
  verified: 'bug:resolve',
  closed: 'bug:close',
  reopened: 'bug:reopen',
  rejected: 'bug:edit',
  new: 'bug:edit',
  open: 'bug:edit'
}

export const BATCH_REQUIRED_FIELDS = {
  fixed: 'resolution',
  resolved: 'resolution',
  reopened: 'reopen_reason',
  rejected: 'reject_reason',
  verified: 'verification_notes'
}

const FALLBACK_TRANSITIONS = {
  new: [
    { to: 'assigned', label: '分配处理', type: 'primary' },
    { to: 'in_progress', label: '开始处理', type: 'primary' },
    { to: 'rejected', label: '拒绝', type: 'danger', required_fields: ['reject_reason'] }
  ],
  open: [
    { to: 'assigned', label: '分配处理', type: 'primary' },
    { to: 'in_progress', label: '开始处理', type: 'primary' },
    { to: 'rejected', label: '拒绝', type: 'danger', required_fields: ['reject_reason'] }
  ],
  assigned: [
    { to: 'in_progress', label: '开始处理', type: 'primary' },
    { to: 'resolved', label: '标记解决', type: 'success', required_fields: ['resolution'] },
    { to: 'rejected', label: '拒绝', type: 'danger', required_fields: ['reject_reason'] }
  ],
  in_progress: [
    { to: 'resolved', label: '标记解决', type: 'success', required_fields: ['resolution'] },
    { to: 'assigned', label: '重新分配', type: 'primary' }
  ],
  fixed: [
    { to: 'verified', label: '验证通过', type: 'success', required_fields: ['verification_notes'] },
    { to: 'resolved', label: '标记解决', type: 'success', required_fields: ['resolution'] },
    { to: 'reopened', label: '验证失败', type: 'warning', required_fields: ['reopen_reason'] }
  ],
  resolved: [
    { to: 'verified', label: '验证通过', type: 'success', required_fields: ['verification_notes'] },
    { to: 'closed', label: '关闭', type: 'success' },
    { to: 'reopened', label: '重新打开', type: 'warning', required_fields: ['reopen_reason'] }
  ],
  verified: [
    { to: 'closed', label: '关闭', type: 'success' },
    { to: 'reopened', label: '重新打开', type: 'warning', required_fields: ['reopen_reason'] }
  ],
  closed: [
    { to: 'reopened', label: '重新打开', type: 'warning', required_fields: ['reopen_reason'] }
  ],
  reopened: [
    { to: 'assigned', label: '重新分配', type: 'primary' },
    { to: 'in_progress', label: '开始处理', type: 'primary' },
    { to: 'resolved', label: '标记解决', type: 'success', required_fields: ['resolution'] }
  ],
  rejected: [
    { to: 'new', label: '恢复为新缺陷', type: 'info', required_fields: ['reopen_reason'] }
  ]
}

export const getFallbackTransitions = (status) => FALLBACK_TRANSITIONS[status] || []
