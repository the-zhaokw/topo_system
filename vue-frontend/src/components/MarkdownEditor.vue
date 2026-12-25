<template>
  <div class="md-editor" :class="{ 'md-editor-preview-only': previewOnly }">
    <div v-if="!previewOnly" class="md-toolbar">
      <el-button-group>
        <el-tooltip content="粗体 **文本**" placement="top">
          <el-button size="small" @click="wrap('**', '**', '粗体')"><b>B</b></el-button>
        </el-tooltip>
        <el-tooltip content="斜体 *文本*" placement="top">
          <el-button size="small" @click="wrap('*', '*', '斜体')"><i>I</i></el-button>
        </el-tooltip>
        <el-tooltip content="标题 # 标题" placement="top">
          <el-button size="small" @click="prefixLine('## ')">H2</el-button>
        </el-tooltip>
        <el-tooltip content="无序列表 - 列表项" placement="top">
          <el-button size="small" @click="prefixLine('- ')">列表</el-button>
        </el-tooltip>
        <el-tooltip content="引用 > 内容" placement="top">
          <el-button size="small" @click="prefixLine('> ')">引用</el-button>
        </el-tooltip>
        <el-tooltip content="行内代码 `code`" placement="top">
          <el-button size="small" @click="wrap('`', '`', 'code')">代码</el-button>
        </el-tooltip>
        <el-tooltip content="代码块 ```" placement="top">
          <el-button size="small" @click="wrap('\n```\n', '\n```\n', '代码块')">块</el-button>
        </el-tooltip>
        <el-tooltip content="链接 [文字](地址)" placement="top">
          <el-button size="small" @click="wrap('[', '](https://)', '链接文字')">链接</el-button>
        </el-tooltip>
      </el-button-group>

      <el-radio-group v-model="mode" size="small" class="md-mode">
        <el-radio-button label="edit">编辑(MD)</el-radio-button>
        <el-radio-button label="preview">预览</el-radio-button>
      </el-radio-group>
    </div>

    <el-input
      v-show="!previewOnly && mode === 'edit'"
      ref="inputRef"
      :model-value="modelValue"
      type="textarea"
      :rows="rows"
      :placeholder="placeholder"
      :maxlength="maxlength"
      :show-word-limit="showWordLimit && !previewOnly"
      :disabled="previewOnly"
      class="md-source"
      @update:model-value="emit('update:modelValue', $event)" />

    <div v-show="!previewOnly && mode === 'preview'" class="md-preview" v-html="rendered"></div>

    <div v-if="previewOnly" class="md-preview md-preview-standalone" v-html="rendered"></div>
  </div>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { marked } from 'marked'

const props = defineProps({
  modelValue: { type: String, default: '' },
  rows: { type: Number, default: 8 },
  placeholder: { type: String, default: '支持 Markdown 格式，例如：# 标题、**粗体**、- 列表' },
  maxlength: { type: Number, default: null },
  showWordLimit: { type: Boolean, default: false },
  previewOnly: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const mode = ref('edit')
const inputRef = ref(null)

const sanitize = (html) => {
  if (typeof window === 'undefined' || !window.DOMParser) return html
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html')
  doc.querySelectorAll('script, style, iframe, object, embed, link, meta').forEach((node) => node.remove())
  doc.querySelectorAll('*').forEach((node) => {
    Array.from(node.attributes).forEach((attr) => {
      const name = attr.name.toLowerCase()
      const value = attr.value.trim().toLowerCase()
      const unsafeUrl = value.startsWith('javascript:') || value.startsWith('data:text/html')
      if (name.startsWith('on') || ((name === 'href' || name === 'src') && unsafeUrl)) {
        node.removeAttribute(attr.name)
      }
    })
  })
  return doc.body.innerHTML
}

const rendered = computed(() => {
  if (!props.modelValue) return '<p class="md-empty">暂无内容</p>'
  return sanitize(marked.parse(props.modelValue, { gfm: true, breaks: true }))
})

const sourceEl = () => inputRef.value?.textarea || null

const wrap = async (before, after, placeholder) => {
  const el = sourceEl()
  if (!el) return
  const start = el.selectionStart ?? 0
  const end = el.selectionEnd ?? 0
  const selected = props.modelValue.slice(start, end) || placeholder
  const next = props.modelValue.slice(0, start) + before + selected + after + props.modelValue.slice(end)
  emit('update:modelValue', next)
  await nextTick()
  el.focus()
  el.setSelectionRange(start + before.length, start + before.length + selected.length)
}

const prefixLine = async (prefix) => {
  const el = sourceEl()
  if (!el) return
  const start = el.selectionStart ?? 0
  const lineStart = props.modelValue.lastIndexOf('\n', start - 1) + 1
  const next = props.modelValue.slice(0, lineStart) + prefix + props.modelValue.slice(lineStart)
  emit('update:modelValue', next)
  await nextTick()
  el.focus()
  el.setSelectionRange(start + prefix.length, start + prefix.length)
}
</script>

<style scoped>
.md-editor {
  width: 100%;
}

.md-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.md-mode {
  margin-left: auto;
}

.md-source :deep(textarea) {
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 13px;
  line-height: 1.7;
}

.md-preview {
  min-height: 190px;
  max-height: 420px;
  overflow-y: auto;
  padding: 14px 18px;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  background: #fff;
  color: #303133;
  font-size: 14px;
  line-height: 1.75;
  word-break: break-word;
}

.md-preview-standalone {
  max-height: none !important;
  overflow-y: visible !important;
}

.md-preview :deep(h1),
.md-preview :deep(h2),
.md-preview :deep(h3),
.md-preview :deep(h4) {
  margin: 14px 0 8px;
  font-weight: 650;
  color: #1f2937;
  line-height: 1.4;
}

.md-preview :deep(h1) { font-size: 20px; }
.md-preview :deep(h2) { font-size: 17px; }
.md-preview :deep(h3) { font-size: 15px; }

.md-preview :deep(p) { margin: 8px 0; }

.md-preview :deep(ul),
.md-preview :deep(ol) {
  margin: 8px 0;
  padding-left: 22px;
}

.md-preview :deep(blockquote) {
  margin: 10px 0;
  padding: 6px 12px;
  border-left: 4px solid #409eff;
  background: #f5f8ff;
  color: #4b5563;
}

.md-preview :deep(code) {
  padding: 2px 5px;
  border-radius: 4px;
  background: #f3f4f6;
  color: #c2410c;
  font-size: 12px;
}

.md-preview :deep(pre) {
  margin: 10px 0;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  overflow-x: auto;
  background: #ffffff;
  color: #000000;
}

.md-preview :deep(pre code) {
  padding: 0;
  background: transparent;
  color: inherit;
}

.md-preview :deep(table) {
  width: 100%;
  margin: 10px 0;
  border-collapse: collapse;
}

.md-preview :deep(th),
.md-preview :deep(td) {
  padding: 6px 8px;
  border: 1px solid #e5e7eb;
}

.md-preview :deep(th) {
  background: #f8fafc;
}

.md-preview :deep(img) {
  max-width: 100%;
}

.md-preview :deep(.md-empty) {
  color: #a8abb2;
}

@media (max-width: 768px) {
  .md-mode { margin-left: 0; }
  .md-preview { max-height: 320px; }
}
</style>
