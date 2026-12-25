<template>
  <div class="permission-wrapper">
    <slot v-if="hasPermission" />
    <slot v-else-if="fallback" name="fallback" />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useUserStore } from '@/stores/user'

const props = defineProps({
  roles: {
    type: Array,
    default: () => []
  },
  permission: {
    type: String,
    default: null
  },
  requireAll: {
    type: Boolean,
    default: false
  },
  fallbackSlot: {
    type: Boolean,
    default: false
  }
})

const userStore = useUserStore()

const hasPermission = computed(() => {
  if (props.roles.length === 0 && !props.permission) {
    return true
  }

  const user = userStore.currentUser
  if (!user) return false
  // 与 stores/user.js 的权限判断保持一致：超管/管理员放行
  if (userStore.isSuperAdmin) return true

  // role 现在由 position 承担；若后端仍返回 role 则兼容判断
  const userRole = user.role || user.position || ''
  if (props.roles.length > 0) {
    const matched = props.roles.some(role => role === userRole || role === user.role)
    return props.requireAll ? matched && props.roles.every(role => role === userRole || role === user.role) : matched
  }

  return props.permission ? userStore.hasPermission(props.permission) : true
})

const fallback = computed(() => props.fallbackSlot)
</script>

<style scoped>
.permission-wrapper {
  width: 100%;
}
</style>