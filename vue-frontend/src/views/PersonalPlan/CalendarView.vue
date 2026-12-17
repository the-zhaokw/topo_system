<template>
  <div class="calendar-view">
    <div class="calendar-header">
      <el-button @click="prevDay" icon="ArrowLeft" circle />
      <el-date-picker
        v-model="selectedDate"
        type="date"
        placeholder="选择日期"
        format="YYYY-MM-DD"
        value-format="YYYY-MM-DD"
        @change="handleDateChange"
      />
      <el-button @click="nextDay" icon="ArrowRight" circle />
      <el-button @click="goToToday" size="small">今天</el-button>
    </div>

    <div class="calendar-body">
      <div class="time-gutter">
        <div v-for="hour in 24" :key="hour" class="time-slot">
          {{ String(hour - 1).padStart(2, '0') }}:00
        </div>
      </div>
      <div class="events-area">
        <div v-for="hour in 24" :key="hour" class="hour-row">
          <div class="hour-line" />
        </div>
        <div
          v-for="event in events"
          :key="event.id"
          class="event-block"
          :style="getEventStyle(event)"
          @click="handleEventClick(event)"
        >
          <div class="event-title">{{ event.title }}</div>
          <div class="event-time" v-if="event.time">{{ event.time }}</div>
        </div>
      </div>
    </div>

    <div class="time-blocks">
      <h4>今日时间块</h4>
      <div class="blocks-list" v-if="blocks.length > 0">
        <div v-for="block in blocks" :key="block.id" class="block-item">
          <div class="block-time">{{ block.start_time }}</div>
          <div class="block-content">
            <div class="block-title">{{ block.title }}</div>
            <el-tag v-if="block.is_habit" size="small" type="success">习惯</el-tag>
          </div>
          <el-tag :type="getPriorityType(block.priority)" size="small">
            {{ getPriorityText(block.priority) }}
          </el-tag>
        </div>
      </div>
      <el-empty v-else description="暂无时间块" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import { apiService } from '@/services/api'
import { formatLocalCalendarDate, todayCalendarDate } from '@/utils/dateUtils'

const props = defineProps({
  events: {
    type: Array,
    default: () => []
  },
  selectedDate: {
    type: String,
    default: ''
  }
})

const emit = defineEmits(['refresh', 'select-date', 'create-block'])

const router = useRouter()
const blocks = ref([])
const localEvents = ref([])
const events = computed(() => props.events.length ? props.events : localEvents.value)

const selectedDate = ref(props.selectedDate || todayCalendarDate())
watch(() => props.selectedDate, value => {
  if (value && value !== selectedDate.value) selectedDate.value = value
})
const currentDate = computed(() => selectedDate.value || todayCalendarDate())

const changeDay = (offset) => {
  const date = new Date(`${selectedDate.value}T00:00:00`)
  date.setDate(date.getDate() + offset)
  selectedDate.value = formatLocalCalendarDate(date)
  emit('select-date', selectedDate.value)
}

const prevDay = () => changeDay(-1)
const nextDay = () => changeDay(1)

const goToToday = () => {
  selectedDate.value = todayCalendarDate()
  emit('select-date', selectedDate.value)
}

const handleDateChange = (date) => {
  if (!date) return
  selectedDate.value = date
  emit('select-date', date)
}

const getEventStyle = (event) => {
  if (!event.time) return {}

  const [hours, minutes] = event.time.split(':').map(Number)
  const top = (hours * 60 + minutes) * (60 / 60)
  const duration = event.duration || 30

  return {
    top: `${top}px`,
    height: `${duration}px`,
    backgroundColor: event.color || '#409eff'
  }
}

const handleEventClick = (event) => {
  router.push({ path: '/personal-plan/plans', query: { task_id: event.id } })
}

const loadDay = async (date) => {
  try {
    const [eventData, blockData] = await Promise.all([
      apiService.personalPlan.getCalendarEvents({ date_from: date, date_to: date }),
      apiService.personalPlan.getTimeBlocks(date)
    ])
    localEvents.value = Array.isArray(eventData) ? eventData : (eventData?.events || [])
    blocks.value = Array.isArray(blockData) ? blockData : (blockData?.blocks || [])
  } catch (error) {
    console.error('加载个人日程失败:', error)
    localEvents.value = []
    blocks.value = []
  }
}

watch(currentDate, date => loadDay(date), { immediate: true })

const getPriorityType = (priority) => {
  const types = {
    urgent: 'danger',
    high: 'warning',
    medium: 'primary',
    low: 'info'
  }
  return types[priority] || 'info'
}

const getPriorityText = (priority) => {
  const texts = {
    urgent: '紧急',
    high: '高',
    medium: '中',
    low: '低'
  }
  return texts[priority] || '中'
}
</script>

<style scoped>
.calendar-view {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.calendar-header {
  display: flex;
  align-items: center;
  gap: 12px;
}

.calendar-body {
  display: flex;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  overflow: hidden;
  height: 600px;
}

.time-gutter {
  width: 60px;
  background: #f5f7fa;
  border-right: 1px solid #e4e7ed;
  flex-shrink: 0;
}

.time-slot {
  height: 60px;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 4px;
  font-size: 12px;
  color: #909399;
  border-bottom: 1px solid #e4e7ed;
}

.events-area {
  flex: 1;
  position: relative;
}

.hour-row {
  height: 60px;
  border-bottom: 1px solid #e4e7ed;
}

.hour-line {
  border-top: 1px dashed #e4e7ed;
  height: 1px;
}

.event-block {
  position: absolute;
  left: 4px;
  right: 4px;
  border-radius: 4px;
  padding: 4px 8px;
  color: white;
  font-size: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: all 0.2s;
}

.event-block:hover {
  opacity: 0.9;
  transform: scale(1.02);
}

.event-title {
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.event-time {
  font-size: 10px;
  opacity: 0.8;
}

.time-blocks {
  background: #f5f7fa;
  border-radius: 8px;
  padding: 16px;
}

.time-blocks h4 {
  margin: 0 0 12px 0;
  font-size: 14px;
  color: #303133;
}

.blocks-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.block-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  background: white;
  border-radius: 6px;
}

.block-time {
  font-size: 14px;
  font-weight: 500;
  color: #409eff;
  width: 50px;
}

.block-content {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
}

.block-title {
  font-size: 14px;
  color: #303133;
}

@media screen and (max-width: 768px) {
  .calendar-body {
    height: 400px;
    overflow-x: auto;
  }

  .time-gutter {
    width: 50px;
  }

  .time-slot {
    font-size: 10px;
  }
}
</style>