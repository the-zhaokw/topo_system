<template>
  <div class="wiki-page">
    <!-- 页面头部（与系统玻璃拟态风格一致） -->
    <div class="page-header animate-fade-in-down">
      <div class="header-bg-decoration">
        <div class="gradient-orb orb-1"></div>
        <div class="gradient-orb orb-2"></div>
      </div>
      <div class="header-content">
        <div class="header-title">
          <div class="title-icon-wrapper">
            <el-icon :size="26"><Reading /></el-icon>
          </div>
          <div class="title-text">
            <h1>WIKI 知识文档</h1>
            <p class="subtitle">可自由编辑的企业知识文库 · 已迁移 {{ totalPages }} 篇文档</p>
          </div>
        </div>
        <div class="header-actions">
          <el-button class="btn-secondary" :icon="Refresh" @click="reloadOverview">刷新目录</el-button>
          <el-button class="btn-gradient" type="primary" :icon="Plus" @click="openCreate">新建页面</el-button>
        </div>
      </div>
    </div>

    <!-- 统计卡片 -->
    <div class="stats-row animate-fade-in-up delay-100">
      <el-row :gutter="16">
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-primary">
            <div class="stat-icon-wrapper"><el-icon class="stat-icon" :size="24"><Document /></el-icon></div>
            <div class="stat-content"><div class="stat-value">{{ totalPages }}</div><div class="stat-label">文档总数</div></div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-success">
            <div class="stat-icon-wrapper"><el-icon class="stat-icon" :size="24"><FolderOpened /></el-icon></div>
            <div class="stat-content"><div class="stat-value">{{ departmentCount }}</div><div class="stat-label">部门分类</div></div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-glass">
            <div class="stat-icon-wrapper"><el-icon class="stat-icon" :size="24"><View /></el-icon></div>
            <div class="stat-content"><div class="stat-value">{{ totalViews }}</div><div class="stat-label">累计浏览</div></div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-pending">
            <div class="stat-icon-wrapper"><el-icon class="stat-icon" :size="24"><EditPen /></el-icon></div>
            <div class="stat-content"><div class="stat-value">自由编辑</div><div class="stat-label">内容可维护</div></div>
          </div>
        </el-col>
      </el-row>
    </div>

    <div class="wiki-body animate-fade-in-up delay-200">
      <!-- 左侧目录导航 -->
      <aside class="wiki-sidebar">
        <div class="wiki-sidebar-head">
          <span class="wiki-sidebar-title">目录导航</span>
          <el-tag size="small" type="info" effect="light">{{ totalPages }} 页</el-tag>
        </div>
        <div class="wiki-search">
          <el-input v-model="searchQuery" placeholder="搜索标题或正文..." clearable>
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
        </div>

        <!-- 搜索结果 -->
        <div v-if="searchQuery" class="wiki-search-results">
          <div v-if="searchLoading" class="wiki-empty-search">搜索中...</div>
          <template v-else>
            <div
              v-for="item in searchResults"
              :key="item.slug"
              class="wiki-search-item"
              :class="{ active: currentSlug === item.slug }"
              @click="openPage(item.slug)"
            >
              <div class="wiki-search-item-title">{{ item.display || item.title }}</div>
              <div v-if="item.snippet" class="wiki-search-item-snippet">{{ item.snippet }}</div>
            </div>
            <div v-if="searchResults.length === 0" class="wiki-empty-search">未找到匹配页面</div>
          </template>
        </div>

        <!-- 目录树 -->
        <el-tree
          v-else
          :data="treeData"
          node-key="id"
          :default-expanded-keys="defaultExpanded"
          :current-node-key="currentNodeKey"
          :expand-on-click-node="false"
          highlight-current
          @node-click="handleNodeClick"
        >
          <template #default="{ node, data }">
            <span class="wiki-tree-node" :title="data.label">
              <el-icon v-if="data.isDept || data.isGroup"><Folder /></el-icon>
              <el-icon v-else-if="data.isHome"><House /></el-icon>
              <el-icon v-else><Document /></el-icon>
              <span>{{ data.label }}</span>
            </span>
          </template>
        </el-tree>
      </aside>

      <!-- 右侧内容区 -->
      <main class="wiki-content">
        <div class="wiki-content-card glass-card">
          <div class="wiki-breadcrumb">
            <el-breadcrumb separator="/">
              <el-breadcrumb-item @click="goHome" class="wiki-crumb-link">WIKI 首页</el-breadcrumb-item>
              <el-breadcrumb-item v-if="currentDepartment">{{ currentDepartment }}</el-breadcrumb-item>
              <el-breadcrumb-item v-if="!isHome">{{ currentTitle }}</el-breadcrumb-item>
            </el-breadcrumb>
          </div>

          <div class="wiki-article-header">
            <h2 class="wiki-article-title">{{ currentTitle }}</h2>
            <div class="wiki-article-meta">
              <el-tag size="small" effect="plain" type="info">
                <el-icon><LocationInformation /></el-icon> 本地可编辑
              </el-tag>
              <el-tag v-if="currentDepartment" size="small" effect="light" type="success">{{ currentDepartment }}</el-tag>
              <span v-if="currentPageInfo" class="wiki-source-note">更新于 {{ formatTime(currentPageInfo.updated_at) }}</span>
            </div>
          </div>

          <div class="wiki-action-bar">
            <el-button size="small" :icon="EditPen" @click="openEdit">编辑页面</el-button>
            <el-button size="small" :icon="Delete" type="danger" plain @click="handleDelete">删除</el-button>
          </div>

          <el-divider />

          <div v-if="pageLoading" class="wiki-loading">
            <el-icon class="is-loading"><Loading /></el-icon>
            <span>正在加载文档...</span>
          </div>

          <div v-else-if="pageNotFound" class="wiki-not-found">
            <el-empty description="该页面不存在或已被删除">
              <el-button type="primary" @click="goHome">返回 WIKI 首页</el-button>
            </el-empty>
          </div>

          <!-- WIKI 正文 -->
          <div
            v-else
            class="wiki-article-body"
            v-html="currentHtml"
            @click="handleContentClick"
          ></div>

          <div class="wiki-footer-note">
            <el-icon><InfoFilled /></el-icon>
            <span>数据已从原企业 WIKI 迁移至本地，可在此直接编辑维护；点击文档内链接可在系统内跳转浏览。</span>
          </div>
        </div>
      </main>
    </div>

    <!-- 编辑 / 新建 对话框（复用系统富文本编辑器） -->
    <el-dialog
      v-model="editDialogVisible"
      :title="isEditing ? '编辑页面' : '新建页面'"
      width="860px"
      top="3vh"
      destroy-on-close
    >
      <el-form :model="editForm" label-width="72px">
        <el-row :gutter="16">
          <el-col :span="14">
            <el-form-item label="标题" required>
              <el-input v-model="editForm.title" placeholder="页面标题" />
            </el-form-item>
          </el-col>
          <el-col :span="10">
            <el-form-item label="部门">
              <el-input v-model="editForm.department" placeholder="如：硬件 / 软件（可留空）" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="正文">
          <div class="wiki-editor-actions">
            <el-button size="small" :icon="Link" @click="openInternalLink">插入 WIKI 内链</el-button>
            <span class="wiki-editor-tip">默认链接到当前页面，输入其他页面名可自动切换目标</span>
          </div>
          <RichTextEditor ref="editorRef" v-model="editForm.content" placeholder="在此编辑文档内容..." :rows="14" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saveLoading" @click="savePage">保存</el-button>
      </template>
    </el-dialog>

    <!-- 插入 WIKI 内链对话框（自动识别，无需手动选择） -->
    <el-dialog v-model="linkDialogVisible" title="插入 WIKI 内链" width="480px" append-to-body>
      <el-form label-width="72px">
        <el-form-item label="显示文字">
          <el-input v-model="linkForm.text" placeholder="输入页面名或选中文字" />
        </el-form-item>
        <el-form-item label="目标页面">
          <div v-if="autoMatchedPage" class="wiki-auto-match-result">
            <el-icon><Link /></el-icon>
            <span class="wiki-auto-match-name">{{ autoMatchedPage.display || autoMatchedPage.title }}</span>
            <span v-if="(autoMatchedPage.display || autoMatchedPage.title) !== autoMatchedPage.title" class="wiki-auto-match-en">{{ autoMatchedPage.title }}</span>
            <el-tag size="small" type="success" effect="light">已自动识别</el-tag>
          </div>
          <div v-else class="wiki-auto-match-empty">
            <el-icon><InfoFilled /></el-icon>
            <span>未找到匹配的 WIKI 页面</span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="linkDialogVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!autoMatchedPage" @click="insertInternalLink">插入链接</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/services/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import RichTextEditor from '@/components/common/RichTextEditor.vue'
import {
  Reading, Search, Document, Folder, FolderOpened, House, Refresh, Plus,
  LocationInformation, InfoFilled, Loading, EditPen, Delete, View, Link
} from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()
const HOME = '首页'

const overview = ref(null)
const overviewLoading = ref(true)
const pageLoading = ref(false)
const pageNotFound = ref(false)
const currentHtml = ref('')
const currentPageInfo = ref(null)
const searchQuery = ref('')
const searchResults = ref([])
const searchLoading = ref(false)

const editDialogVisible = ref(false)
const isEditing = ref(false)
const saveLoading = ref(false)
const editForm = ref({ slug: '', title: '', department: '', content: '' })
const editorRef = ref(null)
const linkDialogVisible = ref(false)
const linkForm = ref({ text: '' })

const totalPages = computed(() => overview.value?.meta?.pageCount || 0)
const pages = computed(() => overview.value?.pages || [])
const departments = computed(() => overview.value?.departments || {})
const departmentCount = computed(() => {
  const names = Object.keys(departments.value).filter(d => d && d !== '未分类')
  return names.length || 1
})
const totalViews = computed(() => pages.value.reduce((sum, p) => sum + (p.view_count || 0), 0))

// 路由参数统一使用明文标题，API 返回的 slug 是编码形式，仅用于 API 请求
const currentSlug = computed(() => route.params.slug || '')
const isHome = computed(() => !currentSlug.value || currentSlug.value === HOME)
const currentPageMeta = computed(() => pages.value.find(x => x.title === currentSlug.value))
const currentTitle = computed(() => {
  if (isHome.value) return '晨晓科技 · 首页'
  return currentPageMeta.value?.display || currentSlug.value
})
const currentDepartment = computed(() => currentPageMeta.value?.department || '')

// 默认全部收缩
const defaultExpanded = []

// 目录树：首页 + 部门分组（默认收缩，点击展开）
const treeData = computed(() => {
  if (!overview.value) return []
  const nodes = [{ id: 'home', label: '首页', isHome: true, slug: HOME }]

  const deptOrder = ['硬件', '软件', '逻辑', '供应链', '测试']
  const deptNames = [
    ...deptOrder.filter(d => departments.value[d]),
    ...Object.keys(departments.value).filter(d => !deptOrder.includes(d) && d !== '未分类')
  ]
  for (const dept of deptNames) {
    const items = departments.value[dept] || []
    nodes.push({
      id: `dept-${dept}`,
      label: `${dept} (${items.length})`,
      isDept: true,
      children: items.map((it, i) => ({ id: `dept-${dept}-${i}`, label: it.display || it.title, slug: it.title, title: it.title }))
    })
  }
  return nodes
})

const currentNodeKey = computed(() => currentSlug.value ? null : 'home')

function formatTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  return d.toLocaleString('zh-CN', { hour12: false })
}

async function loadOverview() {
  overviewLoading.value = true
  try {
    const data = await api.get('/wiki/overview')
    if (data.success) overview.value = data
    else ElMessage.error(data.error || '加载目录失败')
  } catch (err) {
    console.error('[Wiki] overview error:', err)
    ElMessage.error('加载 WIKI 目录失败')
  } finally {
    overviewLoading.value = false
  }
}

function reloadOverview() {
  loadOverview().then(() => loadPage(currentSlug.value))
}

async function loadPage(title) {
  pageLoading.value = true
  pageNotFound.value = false
  try {
    const target = title || HOME
    // 路由参数是明文标题；调用 API 时编码一次（后端按 title 匹配）
    const data = await api.get(`/wiki/page/${encodeURIComponent(target)}`)
    if (data.success) {
      currentHtml.value = data.page.content || ''
      currentPageInfo.value = data.page
      pageNotFound.value = false
    } else {
      currentHtml.value = ''
      currentPageInfo.value = null
      pageNotFound.value = true
    }
  } catch (err) {
    if (err.response?.status === 404) {
      currentHtml.value = ''
      currentPageInfo.value = null
      pageNotFound.value = true
    } else {
      console.error('[Wiki] load page error:', err)
      currentHtml.value = '<p style="color:#ef4444">页面加载失败，请稍后重试。</p>'
    }
  } finally {
    pageLoading.value = false
  }
}

function openPage(value) {
  searchQuery.value = ''
  // 兼容正文内链的编码 slug 与目录树的明文标题，统一解码为明文标题
  let title = value || ''
  try { title = decodeURIComponent(title) } catch (e) { /* 保留原值 */ }
  if (!title || title === HOME) router.push({ name: 'Wiki' })
  else router.push({ name: 'WikiPage', params: { slug: title } })
}

function goHome() {
  searchQuery.value = ''
  router.push({ name: 'Wiki' })
}

function handleNodeClick(data) {
  if (data.slug) openPage(data.slug)
}

function handleContentClick(event) {
  const anchor = event.target.closest('a')
  if (!anchor) return
  const href = anchor.getAttribute('href') || ''
  if (href.startsWith('#/wiki/')) {
    event.preventDefault()
    openPage(href.slice('#/wiki/'.length))
  }
}

// 搜索（标题 + 正文）
let searchTimer = null
function doSearch() {
  const q = searchQuery.value.trim()
  if (!q) {
    searchResults.value = []
    return
  }
  searchLoading.value = true
  clearTimeout(searchTimer)
  searchTimer = setTimeout(async () => {
    try {
      const data = await api.get('/wiki/search', { params: { q } })
      if (data.success) searchResults.value = data.results || []
    } catch (err) {
      console.error('[Wiki] search error:', err)
    } finally {
      searchLoading.value = false
    }
  }, 250)
}
watch(searchQuery, doSearch)

// 编辑 / 新建 / 删除
function openCreate() {
  isEditing.value = false
  editForm.value = { slug: '', title: '', department: '', content: '' }
  editDialogVisible.value = true
}

// 根据文字自动识别目标页面：精确 > 包含 > 模糊
function autoMatchPage(text) {
  if (!text) return null
  const q = text.trim().toLowerCase()
  const list = pages.value
  // 1) 精确匹配标题/显示名
  let hit = list.find(p => (p.title || '').toLowerCase() === q || (p.display || '').toLowerCase() === q)
  if (hit) return hit
  // 2) 包含匹配
  hit = list.find(p => {
    const t = (p.title || '').toLowerCase()
    const d = (p.display || '').toLowerCase()
    return (t && (t.includes(q) || q.includes(t))) || (d && (d.includes(q) || q.includes(d)))
  })
  if (hit) return hit
  // 3) 模糊匹配：忽略空格/下划线后比较
  const norm = s => (s || '').toLowerCase().replace(/[\s_-]/g, '')
  const nq = norm(q)
  if (nq.length >= 2) {
    hit = list.find(p => norm(p.title) === nq || norm(p.display) === nq)
  }
  return hit || null
}

// 当前正在编辑的页面 —— 作为内链的默认目标
const editingPage = computed(() => pages.value.find(p => p.title === editForm.value.title) || null)

// 目标页面：输入文字能匹配到就用匹配的，否则默认当前正在编辑的页面
const autoMatchedPage = computed(() => autoMatchPage(linkForm.value.text) || editingPage.value)

function openInternalLink() {
  const selection = window.getSelection()
  const selected = selection && selection.toString().trim()
  const current = editingPage.value
  const currentName = current ? (current.display || current.title) : (editForm.value.title || HOME)
  // 默认显示文字与链接目标均为当前编辑页面，无需任何手动选择
  linkForm.value = { text: selected || currentName }
  linkDialogVisible.value = true
}

function insertInternalLink() {
  const target = autoMatchedPage.value
  if (!target) {
    ElMessage.warning('未找到匹配的 WIKI 页面')
    return
  }
  const text = linkForm.value.text.trim() || (target.display || target.title)
  // 内链使用 #/wiki/<slug> 格式，正文点击时由 handleContentClick 转为系统内跳转
  const linkHtml = `<a href="#/wiki/${target.slug}" style="color:#409EFF;text-decoration:underline;">${text}</a>`
  editForm.value.content = (editForm.value.content || '') + '\n' + linkHtml + '\n'
  linkDialogVisible.value = false
  ElMessage.success(`已插入指向「${target.display || target.title}」的内链`)
}

function openEdit() {
  if (isHome.value && !currentHtml.value) return
  isEditing.value = true
  editForm.value = {
    slug: currentSlug.value || HOME,
    title: isHome.value ? HOME : (currentPageMeta.value?.title || currentSlug.value),
    department: currentDepartment.value,
    content: currentHtml.value
  }
  editDialogVisible.value = true
}

async function savePage() {
  if (!editForm.value.title.trim()) {
    ElMessage.warning('请输入标题')
    return
  }
  saveLoading.value = true
  try {
    const payload = {
      title: editForm.value.title.trim(),
      department: editForm.value.department.trim(),
      content: editForm.value.content
    }
    const res = isEditing.value
      ? await api.put(`/wiki/page/${encodeURIComponent(editForm.value.title)}`, payload)
      : await api.post('/wiki/page', payload)
    if (res.success) {
      ElMessage.success(isEditing.value ? '页面已更新' : '页面已创建')
      editDialogVisible.value = false
      await loadOverview()
      const newTitle = res.page.title
      if (isEditing.value && newTitle !== currentSlug.value) openPage(newTitle)
      else await loadPage(newTitle)
    } else {
      ElMessage.error(res.error || '保存失败')
    }
  } catch (err) {
    console.error('[Wiki] save error:', err)
    ElMessage.error(err.response?.data?.error || '保存失败')
  } finally {
    saveLoading.value = false
  }
}

async function handleDelete() {
  const target = currentSlug.value || HOME
  try {
    await ElMessageBox.confirm(
      `确定要删除「${currentTitle.value}」吗？此操作不可恢复。`,
      '删除页面',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
    const data = await api.delete(`/wiki/page/${encodeURIComponent(target)}`)
    if (data.success) {
      ElMessage.success('页面已删除')
      await loadOverview()
      goHome()
    } else {
      ElMessage.error(data.error || '删除失败')
    }
  } catch (err) {
    if (err !== 'cancel' && err?.message !== 'cancel') {
      console.error('[Wiki] delete error:', err)
      ElMessage.error(err.response?.data?.error || '删除失败')
    }
  }
}

onMounted(async () => {
  await loadOverview()
  await loadPage(currentSlug.value)
})

watch(() => route.params.slug, async () => {
  await loadPage(route.params.slug)
  const el = document.querySelector('.wiki-content')
  if (el) el.scrollTop = 0
})
</script>

<style scoped>
@import '@/styles/design-system.css';

.wiki-page {
  padding: 0 20px 20px;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 50%, #e2e8f0 100%);
  min-height: 100%;
}

/* 页面头部 */
.page-header {
  position: relative;
  margin: 16px 0 14px;
  padding: 12px 15px;
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  border-radius: var(--radius-lg);
  overflow: hidden;
  box-shadow: 0 20px 40px -10px rgba(56, 189, 248, 0.4);
}
.page-header::before {
  content: '';
  position: absolute; top: -50%; left: -50%; width: 200%; height: 200%;
  background: radial-gradient(ellipse at top right, rgba(255,255,255,.15) 0%, transparent 50%),
              radial-gradient(ellipse at bottom left, rgba(14,165,233,.3) 0%, transparent 50%);
  pointer-events: none;
}
.header-bg-decoration { position: absolute; inset: 0; overflow: hidden; pointer-events: none; }
.gradient-orb { position: absolute; border-radius: 50%; filter: blur(60px); opacity: .3; }
.orb-1 { width: 150px; height: 200px; background: #f093fb; top: -50px; right: 10%; animation: float 6s ease-in-out infinite; }
.orb-2 { width: 112px; height: 150px; background: #4facfe; bottom: -30px; right: 30%; animation: float 8s ease-in-out infinite reverse; }
.header-content {
  position: relative; z-index: 1; display: flex; align-items: center;
  justify-content: space-between; gap: 16px; flex-wrap: wrap;
}
.header-title { display: flex; align-items: center; gap: 14px; }
.title-icon-wrapper {
  width: 36px; height: 52px; border-radius: 14px; display: flex;
  align-items: center; justify-content: center; color: #fff;
  background: rgba(255,255,255,.2); backdrop-filter: blur(8px);
}
.title-text h1 { margin: 0; font-size: 20px; font-weight: 700; color: #fff; letter-spacing: .5px; }
.title-text .subtitle { margin: 4px 0 0; font-size: 13px; color: rgba(255,255,255,.9); }
.header-actions { display: flex; gap: 10px; }
.header-actions :deep(.el-button) { border-color: rgba(255,255,255,.6); color: #fff; background: rgba(255,255,255,.12); }
.header-actions :deep(.btn-gradient) { background: #fff; color: #0284c7; border-color: #fff; font-weight: 600; }

/* 统计卡片 */
.stats-row { margin-bottom: 9px; }
.stat-card {
  display: flex; align-items: center; gap: 14px; padding: 16px;
  border-radius: var(--radius-lg); background: #fff; box-shadow: 0 2px 12px rgba(15,60,110,.07);
}
.stat-icon-wrapper {
  width: 32px; height: 46px; border-radius: 12px; display: flex;
  align-items: center; justify-content: center; flex-shrink: 0;
}
.stat-card-primary .stat-icon-wrapper { background: #e0f2fe; color: #0284c7; }
.stat-card-success .stat-icon-wrapper { background: #d1fae5; color: #059669; }
.stat-card-glass .stat-icon-wrapper { background: #ede9fe; color: #7c3aed; }
.stat-card-pending .stat-icon-wrapper { background: #fef3c7; color: #d97706; }
.stat-value { font-size: 18px; font-weight: 700; color: #0f172a; }
.stat-label { font-size: 10px; color: #64748b; margin-top: 2px; }

/* 主体 */
.wiki-body { display: flex; gap: 16px; align-items: flex-start; }
.wiki-sidebar {
  width: 260px; flex: 0 0 260px; background: #fff; border-radius: 14px;
  padding: 16px 14px; box-shadow: 0 2px 12px rgba(15,60,110,.07);
  position: sticky; top: 12px; max-height: calc(100vh - 100px); overflow-y: auto;
}
.wiki-sidebar-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; padding: 0 4px; }
.wiki-sidebar-title { font-weight: 700; font-size: 15px; color: #0c4a6e; }
.wiki-search { margin-bottom: 12px; }
.wiki-sidebar :deep(.el-tree-node__content) { height: 32px; border-radius: 6px; margin: 1px 0; }
.wiki-sidebar :deep(.el-tree-node__content:hover) { background: #eaf4fd; }
.wiki-sidebar :deep(.el-tree-node.is-current > .el-tree-node__content) { background: #dceeff; color: #0284c7; font-weight: 600; }
.wiki-tree-node { display: flex; align-items: center; gap: 7px; font-size: 13px; overflow: hidden; white-space: nowrap; }
.wiki-tree-node span { overflow: hidden; text-overflow: ellipsis; }
.wiki-search-results { max-height: 480px; overflow-y: auto; }
.wiki-search-item { padding: 10px; border-radius: 6px; cursor: pointer; border-bottom: 1px solid #f0f4f8; }
.wiki-search-item:hover { background: #eaf4fd; }
.wiki-search-item.active { background: #dceeff; }
.wiki-search-item-title { font-size: 13px; font-weight: 600; color: #1e293b; }
.wiki-search-item-snippet { font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.5; }
.wiki-empty-search { padding: 16px; text-align: center; color: #94a3b8; font-size: 13px; }

.wiki-content { flex: 1; min-width: 0; max-height: calc(100vh - 100px); overflow-y: auto; }
.wiki-content-card {
  background: #fff; border-radius: 14px; padding: 24px 30px 30px;
  box-shadow: 0 2px 12px rgba(15,60,110,.07); min-height: 480px;
}
.wiki-breadcrumb { margin-bottom: 18px; font-size: 13px; }
.wiki-crumb-link { cursor: pointer; }
.wiki-article-header { margin-bottom: 6px; }
.wiki-article-title { margin: 0 0 10px; font-size: 24px; color: #0c4a6e; font-weight: 700; }
.wiki-article-meta { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.wiki-source-note { font-size: 12px; color: #94a3b8; }
.wiki-action-bar { display: flex; gap: 10px; margin-top: 16px; }
.wiki-loading { display: flex; align-items: center; gap: 10px; padding: 60px 0; justify-content: center; color: #64748b; font-size: 14px; }
.wiki-not-found { padding: 40px 0; }

.wiki-article-body { font-size: 14px; line-height: 1.85; color: #1e293b; padding: 8px 0; }
.wiki-article-body :deep(h1) { font-size: 26px; color: #0c4a6e; margin: 24px 0 14px; }
.wiki-article-body :deep(h2) { font-size: 19px; color: #0c4a6e; border-bottom: 2px solid #e0f0ff; padding-bottom: 6px; margin: 24px 0 12px; }
.wiki-article-body :deep(h3) { font-size: 16px; color: #155e75; margin: 20px 0 10px; }
.wiki-article-body :deep(h4), .wiki-article-body :deep(h5), .wiki-article-body :deep(h6) { font-size: 15px; color: #155e75; margin: 16px 0 8px; }
.wiki-article-body :deep(p) { margin: 10px 0; }
.wiki-article-body :deep(big) { font-size: 26px; font-weight: 700; color: #0284c7; }
.wiki-article-body :deep(ul), .wiki-article-body :deep(ol) { padding-left: 24px; margin: 10px 0; }
.wiki-article-body :deep(li) { margin: 5px 0; }
.wiki-article-body :deep(a) { color: #2563eb; text-decoration: none; }
.wiki-article-body :deep(a:hover) { color: #1e40af; text-decoration: underline; }
.wiki-article-body :deep(table) { border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 13px; }
.wiki-article-body :deep(th), .wiki-article-body :deep(td) { border: 1px solid #dbe3ec; padding: 8px 12px; text-align: left; }
.wiki-article-body :deep(th) { background: #f0f7ff; color: #0c4a6e; font-weight: 600; }
.wiki-article-body :deep(img) { max-width: 100%; height: auto; border-radius: 6px; }
.wiki-article-body :deep(pre) { background: #f6f8fa; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; overflow-x: auto; }
.wiki-article-body :deep(code) { background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 13px; }

.wiki-footer-note {
  display: flex; align-items: flex-start; gap: 8px; margin-top: 28px; padding: 12px 14px;
  background: #f4f9ff; border: 1px solid #dbeafe; border-radius: 8px;
  font-size: 12px; color: #64748b; line-height: 1.6;
}
.wiki-footer-note .el-icon { color: #3b82f6; margin-top: 2px; flex-shrink: 0; }

.wiki-editor-actions { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; }
.wiki-editor-tip { font-size: 12px; color: #94a3b8; }
.wiki-auto-match-result {
  display: flex; align-items: center; gap: 8px; width: 100%;
  padding: 8px 12px; background: #f0f9ff; border: 1px solid #bae6fd;
  border-radius: 6px; font-size: 13px; color: #0c4a6e;
}
.wiki-auto-match-result .el-icon { color: #0284c7; }
.wiki-auto-match-name { font-weight: 600; }
.wiki-auto-match-en { color: #94a3b8; font-size: 12px; }
.wiki-auto-match-result .el-tag { margin-left: auto; }
.wiki-auto-match-empty {
  display: flex; align-items: center; gap: 8px; width: 100%;
  padding: 8px 12px; background: #f8fafc; border: 1px dashed #cbd5e1;
  border-radius: 6px; font-size: 13px; color: #94a3b8;
}

@media (max-width: 900px) {
  .wiki-page { padding: 0 12px 12px; }
  .wiki-body { flex-direction: column; }
  .wiki-sidebar { width: 100%; flex: none; position: static; max-height: 300px; }
  .wiki-content { max-height: none; }
  .wiki-content-card { padding: 18px; }
  .page-header { padding: 12px 15px; }
  .title-text h1 { font-size: 18px; }
}

/* 头部按钮尺寸（全系统统一） */
.page-header :deep(.el-button) {
  height: 24px;
  padding: 0 9px;
  font-size: 10px;
}

.page-header :deep(.el-button .el-icon) {
  font-size: 12px;
}
</style>
