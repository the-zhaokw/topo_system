import api from './api.js'

/**
 * 项目研发管理 - Kanban 看板服务
 */
const rdKanbanService = {
  /** 获取某项目所有 Kanban 卡片及列定义 */
  list: (projectId, params = {}) => api.get(`/rd-kanban/${projectId}`, { params }),

  /** 新建卡片 */
  create: (payload) => api.post('/rd-kanban', payload),

  /** 更新卡片 */
  update: (id, payload) => api.put(`/rd-kanban/${id}`, payload),

  /** 删除卡片 */
  remove: (id) => api.delete(`/rd-kanban/${id}`),

  /** 批量更新排序/换列 */
  sort: (moves) => api.put('/rd-kanban/sort', { moves }),

  /** 修改卡片序号（同列内重排序） */
  reorder: (itemId, targetSeq) => api.put(`/rd-kanban/${itemId}/reorder`, { target_seq: targetSeq }),

  /** 获取卡片详情（item + comments + attachments） */
  detail: (itemId) => api.get(`/rd-kanban/${itemId}/detail`),

  // 评论
  listComments: (itemId) => api.get(`/rd-kanban/${itemId}/comments`),
  addComment: (itemId, payload) => api.post(`/rd-kanban/${itemId}/comments`, payload),
  updateComment: (commentId, payload) => api.put(`/rd-kanban/comments/${commentId}`, payload),
  deleteComment: (commentId) => api.delete(`/rd-kanban/comments/${commentId}`),
  reactComment: (commentId, emoji) => api.post(`/rd-kanban/comments/${commentId}/react`, { emoji }),

  // 附件
  listAttachments: (itemId) => api.get(`/rd-kanban/${itemId}/attachments`),
  uploadAttachment: (itemId, formData) =>
    api.post(`/rd-kanban/${itemId}/attachments`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  deleteAttachment: (attId) => api.delete(`/rd-kanban/attachments/${attId}`),
  attachmentDownloadUrl: (attId) => `/api/rd-kanban/attachments/${attId}/download`,
  attachmentRawUrl: (attId) => `/api/rd-kanban/attachments/${attId}/raw`,
  getAttachmentRaw: (attId) => api.get(`/rd-kanban/attachments/${attId}/raw`),

  // 统计与汇总
  stats: (projectId) => api.get(`/rd-kanban/${projectId}/stats`),
  weeklySummary: (projectId, params = {}) => {
    const query = {}
    if (params.start_date && params.end_date) {
      query.start_date = params.start_date
      query.end_date = params.end_date
    } else {
      query.days = params.days || 7
    }
    return api.get(`/rd-kanban/${projectId}/weekly-summary`, { params: query })
  },
  issueStats: (projectId) => api.get(`/rd-kanban/${projectId}/issue-stats`),

  // 客户问题
  resolveIssue: (itemId) => api.post(`/rd-kanban/${itemId}/resolve`),
  reopenIssue: (itemId) => api.post(`/rd-kanban/${itemId}/reopen`),

  // 关联需求 / Bug / 测试用例
  listLinks: (itemId) => api.get(`/rd-kanban/${itemId}/links`),
  addLink: (itemId, payload) => api.post(`/rd-kanban/${itemId}/links`, payload),
  removeLink: (linkId) => api.delete(`/rd-kanban/links/${linkId}`),
  linkCandidates: (projectId, params = {}) =>
    api.get(`/rd-kanban/${projectId}/link-candidates`, { params }),

  // 自动化：周报发布 / SLA 扫描
  publishWeekly: (projectId, payload = {}) =>
    api.post(`/rd-kanban/${projectId}/weekly-summary/publish`, payload),
  scanSla: (projectId, payload = {}) =>
    api.post(`/rd-kanban/${projectId}/sla/scan`, payload),
}

export default rdKanbanService

