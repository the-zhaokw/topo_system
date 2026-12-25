/**
 * 职位/权限判断工具函数（UI 层）
 *
 * 重要：前端判断仅用于展示优化，真正的鉴权在后端。
 * 权限判定优先使用后端下发的权威字段（is_admin / custom_permissions /
 * position_permissions），职位名称仅作为旧数据的兼容 fallback，
 * 且不再使用子串匹配（避免「副经理」等名称造成的 UI 层提权）。
 */

const hasPerm = (user, code) => {
  if (!user) return false
  const cp = user.custom_permissions || {}
  if (Array.isArray(cp.denied) && cp.denied.includes(code)) return false
  if (Array.isArray(cp.allowed) && cp.allowed.includes(code)) return true
  if (Array.isArray(user.position_permissions) && user.position_permissions.includes(code)) return true
  return false
}

/** 精确匹配职位名（不使用子串） */
const positionIn = (user, names) => !!user && names.includes(user.position)

/** 是否为系统/管理员（后端权威字段优先，仅精确匹配系统管理员职位兜底） */
export const isAdmin = (user) => {
  if (!user) return false
  if (user.is_super_admin || user.is_admin || user.is_system_admin) return true
  return positionIn(user, ['系统管理员', '超级管理员'])
}

/** 是否为部门经理（职位名精确匹配，不再用 includes('经理')） */
export const isDepartmentManager = (user) => {
  if (!user) return false
  return positionIn(user, ['部门经理', '部门负责人'])
}

/** 是否为项目经理 */
export const isProjectManager = (user) => {
  if (!user) return false
  return positionIn(user, ['项目经理'])
}

/** 是否为测试工程师 */
export const isTester = (user) => {
  if (!user) return false
  return positionIn(user, ['测试工程师'])
}

/** 是否为软件工程师 */
export const isDeveloper = (user) => {
  if (!user) return false
  return positionIn(user, ['软件工程师'])
}

/** 是否为开发者或管理者 */
export const isDeveloperOrManager = (user) => {
  if (!user) return false
  if (isAdmin(user) || isProjectManager(user) || isDepartmentManager(user)) return true
  return positionIn(user, ['软件工程师', '测试工程师'])
}

/** 是否具有管理权限（管理员或明确的经理职位） */
export const hasManagementPermission = (user) => {
  if (!user) return false
  if (user.is_super_admin || user.is_admin) return true
  return isAdmin(user) || isProjectManager(user) || isDepartmentManager(user) ||
         positionIn(user, ['人事专员'])
}

/** 获取用户的职位名称 */
export const getPositionName = (user) => user ? (user.position || '') : ''

/** 是否为系统管理员（与后端 is_system_admin 口径对齐） */
export const isSystemAdmin = (user) => {
  if (!user) return false
  return !!(user.is_super_admin || user.is_admin || user.is_system_admin) ||
         positionIn(user, ['系统管理员', '超级管理员'])
}

/** 职位分类 */
export const PositionCategory = {
  MANAGEMENT: ['系统管理员', '总经理', '项目经理', '部门经理', '部门负责人', '人事专员', '管理员'],
  ENGINEERING: ['软件工程师', '测试工程师', '开发工程师', '前端工程师', '后端工程师', '全栈工程师'],
  GENERAL: ['普通用户', '实习生', '外包人员', '兼职人员']
}

/** 检查用户是否属于管理职位（精确匹配） */
export const isManagementPosition = (user) => !!user && PositionCategory.MANAGEMENT.includes(user.position)

/** 检查用户是否属于工程技术职位（精确匹配） */
export const isEngineeringPosition = (user) => !!user && PositionCategory.ENGINEERING.includes(user.position)

/** 统一权限码判断出口，供各视图按需调用，避免各自散落判断 */
export const checkPermission = hasPerm
