<template>
  <div class="rt-rich-text">
    <div ref="contentRef" v-html="safeHtml"></div>
    <Teleport to="body">
      <div v-if="previewVisible" class="rt-preview-overlay" @click.self="closePreview">
        <div class="rt-preview-header">
          <span>图片预览</span>
          <div class="rt-preview-tools">
            <el-button size="small" @click="previewScale = Math.max(0.5, previewScale - 0.25)">缩小</el-button>
            <span class="rt-preview-scale">{{ Math.round(previewScale * 100) }}%</span>
            <el-button size="small" @click="previewScale = Math.min(4, previewScale + 0.25)">放大</el-button>
            <el-button size="small" @click="previewScale = 1">适应</el-button>
            <el-button size="small" type="danger" plain @click="closePreview">关闭</el-button>
          </div>
        </div>
        <div class="rt-preview-stage" @wheel.prevent="onWheel">
          <img
            v-if="previewSrc"
            :src="previewSrc"
            alt="预览图片"
            :style="{ transform: `scale(${previewScale})` }" />
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  html: { type: String, default: '' },
})

const contentRef = ref(null)
const previewVisible = ref(false)
const previewSrc = ref('')
const previewScale = ref(1)
const listeners = []

const closePreview = () => {
  previewVisible.value = false
  previewScale.value = 1
}
const onWheel = (event) => {
  const next = previewScale.value + (event.deltaY < 0 ? 0.15 : -0.15)
  previewScale.value = Math.min(4, Math.max(0.5, next))
}

const sanitize = (html) => {
  if (typeof window === 'undefined' || !window.DOMParser) return html
  const doc = new DOMParser().parseFromString(`<div>${html || ''}</div>`, 'text/html')
  doc.querySelectorAll('script, style, iframe, object, embed, link, meta').forEach((node) => node.remove())
  doc.querySelectorAll('*').forEach((node) => {
    Array.from(node.attributes).forEach((attr) => {
      const name = attr.name.toLowerCase()
      const value = attr.value.trim().toLowerCase()
      const unsafe = value.startsWith('javascript:') || value.startsWith('data:text/html')
      if (name.startsWith('on') || ((name === 'href' || name === 'src') && unsafe)) {
        node.removeAttribute(attr.name)
      }
    })
  })
  return doc.body.innerHTML
}

const safeHtml = computed(() => sanitize(props.html))

const storageKey = (src) => `rt-image-width:${src}`

const decorateImages = async () => {
  await nextTick()
  const root = contentRef.value
  if (!root) return

  root.querySelectorAll('img').forEach((img) => {
    if (img.dataset.rtDecorated === '1') return
    img.dataset.rtDecorated = '1'

    let wrapper = img.parentElement
    const alreadyWrapped = !!wrapper && ['rte-img-wrap', 'rt-image-wrap'].some((name) => wrapper.classList.contains(name))
    if (!alreadyWrapped) {
      wrapper = document.createElement('div')
      wrapper.className = 'rt-image-wrap'
      img.parentNode.insertBefore(wrapper, img)
      wrapper.appendChild(img)
    }
    wrapper.classList.add('rt-image-wrap')
    wrapper.removeAttribute('contenteditable')
    wrapper.querySelectorAll('.rte-resize-handle, .rt-resize-handle').forEach((node) => node.remove())

    const handle = document.createElement('span')
    handle.className = 'rt-resize-handle'
    handle.title = '拖拽调整图片大小'
    wrapper.appendChild(handle)

    const saved = Number(localStorage.getItem(storageKey(img.src)) || 0)
    const embeddedWidth = parseInt(img.style.width, 10) || 0
    const maxWidth = Math.max(160, root.clientWidth || 600)
    const applyInitialWidth = () => {
      const preferred = saved > 0 ? saved : embeddedWidth > 0 ? embeddedWidth : Math.min(img.naturalWidth || 320, maxWidth)
      wrapper.style.width = `${Math.min(Math.max(120, preferred), maxWidth)}px`
    }
    if (img.complete && img.naturalWidth) {
      applyInitialWidth()
    } else {
      img.addEventListener('load', applyInitialWidth, { once: true })
    }
    img.style.width = '100%'

    const openPreview = () => {
      previewSrc.value = img.src
      previewVisible.value = true
    }
    img.addEventListener('click', openPreview)
    img.style.cursor = 'zoom-in'
    listeners.push({ target: img, type: 'click', handler: openPreview })

    const onMove = (event) => {
      const width = Math.min(maxWidth, Math.max(120, startWidth + event.clientX - startX))
      wrapper.style.width = `${width}px`
    }
    const onUp = () => {
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
      localStorage.setItem(storageKey(img.src), wrapper.style.width.replace('px', ''))
    }
    let startX = 0
    let startWidth = 0
    const onDown = (event) => {
      event.preventDefault()
      event.stopPropagation()
      startX = event.clientX
      startWidth = wrapper.getBoundingClientRect().width
      document.addEventListener('mousemove', onMove)
      document.addEventListener('mouseup', onUp)
    }
    handle.addEventListener('mousedown', onDown)
    listeners.push({ target: handle, type: 'mousedown', handler: onDown })
  })
}

watch(() => props.html, decorateImages)
onMounted(decorateImages)
onBeforeUnmount(() => {
  listeners.forEach(({ target, type, handler }) => target.removeEventListener(type, handler))
})
</script>

<style>
.rt-rich-text {
  font-size: 14px;
  line-height: 1.7;
  color: #334155;
  word-break: break-word;
}

.rt-rich-text img {
  max-width: 100%;
}

.rt-image-wrap {
  position: relative;
  display: inline-block;
  max-width: 100%;
  margin: 8px 0;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  overflow: visible;
  background: #fff;
}

.rt-image-wrap img {
  display: block;
  width: 100%;
  height: auto;
  border-radius: 7px;
}

.rt-resize-handle {
  position: absolute;
  right: -6px;
  bottom: -6px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: #409eff;
  border: 2px solid #fff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.25);
  cursor: nwse-resize;
}

.rt-preview-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  flex-direction: column;
  background: rgba(15, 23, 42, 0.94);
}

.rt-preview-header {
  flex: 0 0 48px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 20px;
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  border-bottom: 1px solid rgba(255, 255, 255, 0.14);
}

.rt-preview-tools {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rt-preview-scale {
  min-width: 46px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.rt-preview-stage {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: auto;
  padding: 16px;
}

.rt-preview-stage img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 4px;
  transform-origin: center center;
  transition: transform 0.15s ease;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.45);
}
</style>
