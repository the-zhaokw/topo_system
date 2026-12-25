<template>
  <div class="attendance-list-container">
    <!-- 页面头部 - 玻璃拟态风格 -->
    <div class="page-header animate-fade-in-down">
      <div class="header-bg-decoration">
        <div class="gradient-orb orb-1"></div>
        <div class="gradient-orb orb-2"></div>
      </div>
      <div class="header-content">
        <div class="header-title">
          <div class="title-icon-wrapper">
            <el-icon class="title-icon"><Clock /></el-icon>
          </div>
          <div class="title-text">
            <h1>考勤记录管理</h1>
            <p class="subtitle">管理员工考勤打卡记录与统计</p>
          </div>
        </div>
        <div class="header-actions">
          <el-button type="primary" @click="handlePunch" v-if="hasPunchPermission" class="btn-gradient">
            <el-icon><Timer /></el-icon>
            打卡
          </el-button>
          <el-button type="success" @click="handleImportClick" v-if="hasManagePermission" class="btn-import">
            <el-icon><Upload /></el-icon>
            导入数据
          </el-button>
          <el-button @click="handleExport" v-if="hasManagePermission" v-permission="'attendance:export'" class="btn-secondary">
            <el-icon><Download /></el-icon>
            导出数据
          </el-button>
        </div>
      </div>
    </div>

    <!-- 统计卡片 -->
    <div class="stats-row animate-fade-in-up delay-100">
      <el-row :gutter="16">
        <el-col :xs="12" :sm="6" :md="6" :lg="6">
          <div class="stat-card stat-card-attendance">
            <div class="stat-icon-wrapper stat-icon-wrapper-attendance">
              <el-icon><Calendar /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ monthlyStats.attendanceDays }}</div>
              <div class="stat-label">本月出勤天数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="6" :md="6" :lg="6">
          <div class="stat-card stat-card-late">
            <div class="stat-icon-wrapper stat-icon-wrapper-late">
              <el-icon><Warning /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ monthlyStats.lateCount }}</div>
              <div class="stat-label">迟到次数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="6" :md="6" :lg="6">
          <div class="stat-card stat-card-early">
            <div class="stat-icon-wrapper stat-icon-wrapper-early">
              <el-icon><CircleClose /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ monthlyStats.earlyLeaveCount }}</div>
              <div class="stat-label">早退次数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="6" :md="6" :lg="6">
          <div class="stat-card stat-card-missing">
            <div class="stat-icon-wrapper stat-icon-wrapper-missing">
              <el-icon><QuestionFilled /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ monthlyStats.missingCount }}</div>
              <div class="stat-label">缺卡次数</div>
            </div>
          </div>
        </el-col>
      </el-row>
    </div>

    <!-- 筛选条件 -->
    <div class="filter-section animate-fade-in-up delay-200">
      <el-card class="filter-card glass-card theme-cyan" shadow="hover">
        <template #header>
          <div class="card-header">
            <span class="card-title">
              <el-icon><Filter /></el-icon>
              筛选条件
            </span>
          </div>
        </template>
        <el-form :model="filterForm" inline class="filter-form">
          <el-form-item label="日期范围">
            <el-date-picker
              v-model="filterForm.dateRange"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
              class="date-picker"
            />
          </el-form-item>
          <el-form-item label="员工" v-if="hasManagePermission">
            <el-select
              v-model="filterForm.userId"
              placeholder="选择员工"
              clearable
              filterable
              class="filter-select"
            >
              <el-option
                v-for="user in users"
                :key="user.id"
                :label="userDisplayName(user)"
                :value="user.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="filterForm.status" placeholder="选择状态" clearable class="filter-select">
              <el-option label="正常" value="normal" />
              <el-option label="迟到" value="late" />
              <el-option label="早退" value="early_leave" />
              <el-option label="缺卡" value="missing" />
              <el-option label="加班" value="overtime" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="handleSearch" class="btn-gradient">
              <el-icon><Search /></el-icon>
              查询
            </el-button>
            <el-button @click="handleReset" class="btn-secondary">
              <el-icon><Refresh /></el-icon>
              重置
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>
    </div>

    <!-- 视图切换按钮 + 内容区域 -->
    <div class="content-section animate-fade-in-up delay-300">
      <!-- 视图切换按钮 -->
      <div class="view-toggle-bar">
        <el-radio-group v-model="activeView" class="view-toggle-group">
          <el-radio-button value="attendance">
            <el-icon><Document /></el-icon> 考勤记录列表
          </el-radio-button>
          <el-radio-button value="event">
            <el-icon><Notebook /></el-icon> 事件记录
          </el-radio-button>
        </el-radio-group>
      </div>

      <!-- 考勤记录表格 -->
      <el-card v-show="activeView === 'attendance'" class="glass-card" shadow="hover">
        <template #header>
          <div class="table-header">
            <div class="table-title">
              <el-icon><Document /></el-icon>
              <h3>考勤记录列表</h3>
              <span class="total-count">共 {{ pagination.total }} 条记录</span>
            </div>
          </div>
        </template>

        <el-table :data="attendanceRecords" v-loading="loading" stripe class="custom-table" style="width: 100%">
          <el-table-column prop="id" label="ID" width="70" align="center">
            <template #default="{ row }">
              <span class="id-badge">{{ row.id }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="user.username" label="员工" min-width="100">
            <template #default="{ row }">
              <div class="user-info">
                <div class="user-name">{{ row.user?.username || '未知用户' }}</div>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="date" label="日期" width="110" align="center">
            <template #default="{ row }">
              <span class="date-text">{{ row.date }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="shift.name" label="班次" min-width="140" align="center">
            <template #default="{ row }">
              <div class="shift-cell">
                <el-tag size="small" effect="light" :type="getShiftTagType(row.shift)" class="shift-tag">
                  {{ row.shift?.name || '正常班' }}
                </el-tag>
                <div class="shift-time" v-if="row.shift?.start_time && row.shift?.end_time">
                  <el-icon><Timer /></el-icon>
                  {{ row.shift.start_time }} - {{ row.shift.end_time }}
                </div>
                <div class="shift-time shift-time-link" v-else-if="row.user_shift_id" @click="goToShiftManagement(row)">
                  <el-icon><Promotion /></el-icon>
                  关联排班 #{{ row.user_shift_id }}
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="上班打卡" min-width="140">
            <template #default="{ row }">
              <div class="clock-info">
                <div class="clock-time" :class="{ 'text-missing': !row.clock_in_time }">
                  {{ row.clock_in_time || '未打卡' }}
                </div>
                <div v-if="row.clock_in_ip" class="clock-ip">IP: {{ row.clock_in_ip }}</div>
                <div v-if="row.late_minutes > 0" class="status-late">
                  <el-icon><Warning /></el-icon> 迟到 {{ row.late_minutes }} 分钟
                </div>
                <div v-else-if="row.clock_in_time" class="status-normal">
                  <el-icon><CircleCheck /></el-icon> 正常
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="下班打卡" min-width="140">
            <template #default="{ row }">
              <div class="clock-info">
                <div class="clock-time" :class="{ 'text-missing': !row.clock_out_time }">
                  {{ row.clock_out_time || '未打卡' }}
                </div>
                <div v-if="row.clock_out_ip" class="clock-ip">IP: {{ row.clock_out_ip }}</div>
                <div v-if="row.early_leave_minutes > 0" class="status-early">
                  <el-icon><CircleClose /></el-icon> 早退 {{ row.early_leave_minutes }} 分钟
                </div>
                <div v-else-if="row.clock_out_time && !row.early_leave_minutes" class="status-normal">
                  <el-icon><CircleCheck /></el-icon> 正常
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="work_hours" label="工作时长" width="100" align="center">
            <template #default="{ row }">
              <span class="hours-badge" :class="{ 'hours-normal': row.work_hours >= 8 }">
                {{ row.work_hours ? row.work_hours.toFixed(2) + 'h' : '-' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="overtime_hours" label="加班时长" width="100" align="center">
            <template #default="{ row }">
              <span class="overtime-badge" v-if="row.overtime_hours && row.overtime_hours > 0">
                +{{ row.overtime_hours.toFixed(2) }}h
              </span>
              <span v-else class="text-muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200" align="center" fixed="right">
            <template #default="{ row }">
              <el-button type="info" link size="small" @click="handleViewDetail(row)" class="action-btn">
                <el-icon><View /></el-icon> 查看
              </el-button>
              <template v-if="hasManagePermission">
                <el-button type="primary" link size="small" @click="handleEdit(row)" class="action-btn">
                  <el-icon><Edit /></el-icon> 编辑
                </el-button>
                <el-button type="danger" link size="small" @click="handleDelete(row)" class="action-btn">
                  <el-icon><Delete /></el-icon> 删除
                </el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>

        <!-- 分页 -->
        <div class="pagination-section">
          <el-pagination
            v-model:current-page="pagination.currentPage"
            v-model:page-size="pagination.pageSize"
            :total="pagination.total"
            :page-sizes="[10, 20, 50, 100]"
            layout="total, sizes, prev, pager, next, jumper"
            @size-change="handleSizeChange"
            @current-change="handleCurrentChange"
          />
        </div>
      </el-card>

      <!-- 事件记录表格 -->
      <el-card v-show="activeView === 'event'" class="glass-card" shadow="hover">
        <template #header>
          <div class="table-header">
            <div class="table-title">
              <el-icon class="event-title-icon"><Notebook /></el-icon>
              <h3>事件记录</h3>
              <span class="total-count">共 {{ eventRecords.length }} 条</span>
            </div>
            <el-radio-group v-model="eventFilter" size="small" class="event-radio-group">
              <el-radio-button value="all">全部({{ eventRecords.length }})</el-radio-button>
              <el-radio-button value="leave">请假({{ leaveCount }})</el-radio-button>
              <el-radio-button value="overtime">加班({{ overtimeCount }})</el-radio-button>
            </el-radio-group>
          </div>
        </template>

        <div v-loading="eventLoading" class="event-table-wrapper">
            <el-table :data="filteredEvents" stripe size="small" class="event-table" style="width: 100%" :show-overflow-tooltip="true" @row-click="handleEventClick" highlight-current-row>
              <el-table-column label="类型" width="60" align="center">
                <template #default="{ row }">
                  <span class="event-type-badge" :class="'badge-' + row.type">
                    {{ row.type === 'leave' ? '请假' : '加班' }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column prop="userName" label="员工" min-width="70" show-overflow-tooltip />
              <el-table-column label="时间" min-width="120">
                <template #default="{ row }">
                  <span class="event-time-text">{{ row.dateText }}</span>
                </template>
              </el-table-column>
              <el-table-column label="天数/时长" width="80" align="center">
                <template #default="{ row }">
                  <span v-if="row.type === 'leave' && row.days" class="event-duration">{{ row.days }}天</span>
                  <span v-else-if="row.type === 'overtime' && row.hours" class="event-duration">{{ row.hours }}h</span>
                  <span v-else class="text-muted">-</span>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="70" align="center">
                <template #default="{ row }">
                  <span class="event-status" :class="'status-' + row.status">
                    {{ formatEventStatus(row.status) }}
                  </span>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="filteredEvents.length === 0 && !eventLoading" class="event-empty">
              <el-icon><DocumentRemove /></el-icon>
              <p>暂无事件记录</p>
            </div>
          </div>
        </el-card>
    </div>

    <!-- 打卡对话框 -->
    <el-dialog v-model="punchDialogVisible" title="打卡" width="400px" class="punch-dialog-wrapper">
      <div class="punch-dialog">
        <div class="current-time">{{ currentTime }}</div>
        <div class="punch-buttons">
          <el-button type="primary" size="large" @click="handleClockIn" :disabled="hasClockedIn" class="btn-clock-in">
            <el-icon><Sunrise /></el-icon>
            上班打卡
          </el-button>
          <el-button type="success" size="large" @click="handleClockOut" :disabled="!hasClockedIn || hasClockedOut" class="btn-clock-out">
            <el-icon><Sunset /></el-icon>
            下班打卡
          </el-button>
        </div>
        <div class="today-record" v-if="todayRecord">
          <h4>今日打卡记录</h4>
          <div class="record-item">
            <span class="record-label">上班时间:</span>
            <span class="record-value" :class="{ 'text-success': todayRecord.clock_in_time }">
              {{ todayRecord.clock_in_time || '未打卡' }}
            </span>
          </div>
          <div class="record-item">
            <span class="record-label">下班时间:</span>
            <span class="record-value" :class="{ 'text-success': todayRecord.clock_out_time }">
              {{ todayRecord.clock_out_time || '未打卡' }}
            </span>
          </div>
        </div>
      </div>
    </el-dialog>

    <!-- 考勤记录详情对话框 -->
    <el-dialog v-model="detailDialogVisible" title="考勤记录详情" width="600px" class="detail-dialog-wrapper">
      <div v-loading="detailLoading" class="detail-content">
        <template v-if="detailRecord">
          <!-- 基本信息 -->
          <div class="detail-section">
            <div class="detail-section-title">
              <el-icon><Document /></el-icon> 基本信息
            </div>
            <div class="detail-grid">
              <div class="detail-item">
                <span class="detail-label">记录ID</span>
                <span class="detail-value">{{ detailRecord.id }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">员工</span>
                <span class="detail-value">{{ detailRecord.user?.username || '未知' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">日期</span>
                <span class="detail-value">{{ detailRecord.date || '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">班次</span>
                <span class="detail-value">
                  <el-tag size="small" :type="getShiftTagType(detailRecord.shift)" effect="light" class="shift-tag">
                    {{ detailRecord.shift?.name || '正常班' }}
                  </el-tag>
                  <span v-if="detailRecord.shift?.start_time && detailRecord.shift?.end_time" class="detail-shift-time">
                    <el-icon><Timer /></el-icon>
                    {{ detailRecord.shift.start_time }} - {{ detailRecord.shift.end_time }}
                  </span>
                  <el-button
                    v-if="detailRecord.user_shift_id"
                    link
                    type="primary"
                    size="small"
                    class="detail-shift-link"
                    @click="goToShiftManagement(detailRecord)"
                  >
                    <el-icon><Promotion /></el-icon>
                    查看排班 #{{ detailRecord.user_shift_id }}
                  </el-button>
                </span>
              </div>
              <div class="detail-item">
                <span class="detail-label">状态</span>
                <span class="detail-value">
                  <el-tag size="small" :type="getStatusTagType(detailRecord.status)">
                    {{ formatStatus(detailRecord.status) }}
                  </el-tag>
                </span>
              </div>
            </div>
          </div>

          <!-- 上班打卡 -->
          <div class="detail-section">
            <div class="detail-section-title">
              <el-icon><Sunrise /></el-icon> 上班打卡
            </div>
            <div class="detail-grid">
              <div class="detail-item">
                <span class="detail-label">打卡时间</span>
                <span class="detail-value" :class="{ 'text-missing': !detailRecord.clock_in_time }">
                  {{ detailRecord.clock_in_time || '未打卡' }}
                </span>
              </div>
              <div class="detail-item">
                <span class="detail-label">IP地址</span>
                <span class="detail-value">{{ detailRecord.clock_in_ip || '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">打卡位置</span>
                <span class="detail-value">{{ detailRecord.clock_in_location || '-' }}</span>
              </div>
              <div class="detail-item" v-if="detailRecord.late_minutes > 0">
                <span class="detail-label">迟到</span>
                <span class="detail-value text-warning">{{ detailRecord.late_minutes }} 分钟</span>
              </div>
            </div>
          </div>

          <!-- 下班打卡 -->
          <div class="detail-section">
            <div class="detail-section-title">
              <el-icon><Sunset /></el-icon> 下班打卡
            </div>
            <div class="detail-grid">
              <div class="detail-item">
                <span class="detail-label">打卡时间</span>
                <span class="detail-value" :class="{ 'text-missing': !detailRecord.clock_out_time }">
                  {{ detailRecord.clock_out_time || '未打卡' }}
                </span>
              </div>
              <div class="detail-item">
                <span class="detail-label">IP地址</span>
                <span class="detail-value">{{ detailRecord.clock_out_ip || '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">打卡位置</span>
                <span class="detail-value">{{ detailRecord.clock_out_location || '-' }}</span>
              </div>
              <div class="detail-item" v-if="detailRecord.early_leave_minutes > 0">
                <span class="detail-label">早退</span>
                <span class="detail-value text-warning">{{ detailRecord.early_leave_minutes }} 分钟</span>
              </div>
            </div>
          </div>

          <!-- 工时统计 -->
          <div class="detail-section">
            <div class="detail-section-title">
              <el-icon><Clock /></el-icon> 工时统计
            </div>
            <div class="detail-grid">
              <div class="detail-item">
                <span class="detail-label">工作时长</span>
                <span class="detail-value">{{ detailRecord.work_hours != null ? Number(detailRecord.work_hours).toFixed(2) + ' 小时' : '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">加班时长</span>
                <span class="detail-value">{{ detailRecord.overtime_hours ? Number(detailRecord.overtime_hours).toFixed(2) + ' 小时' : '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">迟到分钟</span>
                <span class="detail-value">{{ detailRecord.late_minutes || 0 }} 分钟</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">早退分钟</span>
                <span class="detail-value">{{ detailRecord.early_leave_minutes || 0 }} 分钟</span>
              </div>
            </div>
          </div>

          <!-- 备注 -->
          <div class="detail-section" v-if="detailRecord.note">
            <div class="detail-section-title">
              <el-icon><Edit /></el-icon> 备注
            </div>
            <div class="detail-note">{{ detailRecord.note }}</div>
          </div>

          <!-- 系统信息 -->
          <div class="detail-section">
            <div class="detail-section-title">
              <el-icon><CircleCheck /></el-icon> 系统信息
            </div>
            <div class="detail-grid">
              <div class="detail-item">
                <span class="detail-label">创建时间</span>
                <span class="detail-value">{{ detailRecord.created_at || '-' }}</span>
              </div>
              <div class="detail-item">
                <span class="detail-label">更新时间</span>
                <span class="detail-value">{{ detailRecord.updated_at || '-' }}</span>
              </div>
            </div>
          </div>
        </template>
      </div>
    </el-dialog>

    <!-- 考勤记录导入对话框 -->
    <el-dialog v-model="importDialogVisible" title="导入考勤记录" width="760px" class="import-dialog-wrapper">
      <div v-loading="importLoading" class="import-dialog-body">
        <!-- 格式说明 -->
        <el-alert type="info" :closable="false" show-icon class="import-tip">
          <template #title>
            支持钉钉导出的两种 Excel 报表：「打卡时间」月度网格表（每人一行、每日一列、单元格内为打卡时间）和「每日统计」明细表（每人每天一行）。选择文件后自动解析并预览，确认无误后再导入。
          </template>
        </el-alert>

        <!-- 上传区 -->
        <el-upload
          v-if="!importResult"
          drag
          :auto-upload="false"
          :show-file-list="false"
          accept=".xlsx,.xlsm"
          :on-change="handleImportFileChange"
          class="import-upload"
        >
          <el-icon class="import-upload-icon"><UploadFilled /></el-icon>
          <div class="import-upload-text">将 Excel 文件拖到此处，或<em>点击选择文件</em></div>
          <template #tip>
            <div class="import-upload-tip">仅支持 .xlsx 格式，文件较大时解析需要几秒钟</div>
          </template>
        </el-upload>

        <!-- 自动建档选项 -->
        <div class="import-option">
          <el-checkbox v-model="autoCreateUsers">
            未匹配到系统账号的员工自动建档
          </el-checkbox>
          <span class="import-option-hint">新账号用户名为钉钉工号、随机密码不可登录，需管理员后续重置密码并完善资料</span>
        </div>

        <!-- 预览结果 -->
        <div v-if="importResult" class="import-result">
          <!-- 汇总信息 -->
          <div class="import-summary">
            <el-tag type="primary" effect="light">报表格式：{{ importFormatText(importResult.format) }}</el-tag>
            <el-tag type="info" effect="light">统计周期：{{ importResult.period || '-' }}</el-tag>
            <el-tag type="success" effect="light">匹配员工 {{ importResult.employees_total }} 人</el-tag>
            <el-tag v-if="importResult.users_created > 0" type="danger" effect="light">
              新建账号 {{ importResult.users_created }} 个
            </el-tag>
            <el-tag effect="light">新增 {{ importResult.created }} 条</el-tag>
            <el-tag type="warning" effect="light">更新 {{ importResult.updated }} 条</el-tag>
            <el-tag type="info" effect="light">跳过休息日 {{ importResult.skipped_rest }} 天</el-tag>
          </div>

          <!-- 未匹配员工警告 -->
          <el-alert
            v-if="importResult.unmatched_names && importResult.unmatched_names.length"
            type="warning"
            :closable="false"
            show-icon
            class="import-alert"
          >
            <template #title>
              以下 {{ importResult.unmatched_names.length }} 名员工未匹配到系统账号，相关记录已跳过：{{ importResult.unmatched_names.join('、') }}
            </template>
          </el-alert>

          <!-- 其他错误提示 -->
          <el-alert
            v-for="(err, idx) in importResult.errors"
            :key="idx"
            type="warning"
            :closable="false"
            show-icon
            class="import-alert"
          >
            <template #title>{{ err }}</template>
          </el-alert>

          <!-- 月度汇总（打卡时间网格表） -->
          <div v-if="importResult.monthly_summary && importResult.monthly_summary.length" class="import-monthly">
            <div class="import-monthly-title">
              <el-icon><Histogram /></el-icon>
              月度汇总信息（来自报表统计列，仅供核对）
            </div>
            <div class="import-monthly-list">
              <div v-for="item in importResult.monthly_summary" :key="item.name" class="import-monthly-item">
                <span class="import-monthly-name">{{ item.name }}</span>
                <span class="import-monthly-detail">{{ item.summary }}</span>
              </div>
            </div>
          </div>

          <!-- 记录预览表格 -->
          <div class="import-preview-title">
            记录预览（前 {{ importResult.preview.length }} 条，共 {{ importResult.records_total }} 条）
          </div>
          <el-table :data="importResult.preview" stripe size="small" max-height="280" class="import-preview-table">
            <el-table-column prop="date" label="日期" width="105" align="center" />
            <el-table-column label="上班" width="75" align="center">
              <template #default="{ row }">
                <span :class="{ 'text-missing': !row.clock_in }">{{ row.clock_in || '缺卡' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="下班" width="75" align="center">
              <template #default="{ row }">
                <span :class="{ 'text-missing': !row.clock_out }">{{ row.clock_out || '缺卡' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="getStatusTagType(row.status)">{{ formatStatus(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="工时" width="70" align="center">
              <template #default="{ row }">{{ row.work_hours ? Number(row.work_hours).toFixed(1) + 'h' : '-' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="70" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.action === 'create' ? 'success' : 'warning'" effect="plain">
                  {{ row.action === 'create' ? '新增' : '覆盖' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="note" label="备注" min-width="140" show-overflow-tooltip />
          </el-table>
        </div>
      </div>

      <template #footer>
        <el-button @click="importDialogVisible = false">关闭</el-button>
        <el-button v-if="importResult" @click="handleImportReselect">重新选择文件</el-button>
        <el-button
          type="primary"
          :loading="importLoading"
          :disabled="!importResult || importResult.records_total === 0"
          @click="handleConfirmImport"
        >
          确认导入 {{ importResult ? importResult.records_total : 0 }} 条记录
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Clock, Download, Timer, Filter, Search, Refresh, Document, Edit, Delete, Warning, CircleClose, QuestionFilled, Calendar, CircleCheck, Sunrise, Sunset, View, Promotion, Notebook, DocumentRemove, Histogram, Upload, UploadFilled } from '@element-plus/icons-vue'
import { apiService } from '@/services/api'

const userStore = useUserStore()
const router = useRouter()
const loading = ref(false)
const attendanceRecords = ref([])
const users = ref([])
const todayRecord = ref(null)
const punchDialogVisible = ref(false)
const currentTime = ref('')

// 事件记录（请假+加班）
const eventRecords = ref([])
const eventLoading = ref(false)
const eventFilter = ref('all')
const activeView = ref('attendance') // 'attendance' 或 'event'

// 详情对话框
const detailDialogVisible = ref(false)
const detailLoading = ref(false)
const detailRecord = ref(null)

// 月度统计数据
const monthlyStats = ref({
  attendanceDays: 0,
  lateCount: 0,
  earlyLeaveCount: 0,
  missingCount: 0
})

// 权限检查
const hasPunchPermission = computed(() => {
  const user = userStore.currentUser
  if (!user) return false
  return user.position !== '访客'
})

const hasManagePermission = computed(() => {
  const user = userStore.currentUser
  if (!user) return false
  if (user.is_super_admin) return true
  const position = user.position
  return position === '管理员' ||
         position?.includes('经理') ||
         position === '项目经理' ||
         position === '人事'
})

// 筛选条件
const filterForm = ref({
  dateRange: [],
  userId: '',
  status: ''
})

// 分页
const pagination = ref({
  currentPage: 1,
  pageSize: 10,
  total: 0
})

// 计算月度统计
const calculateMonthlyStats = () => {
  const records = attendanceRecords.value
  const now = new Date()
  const currentMonth = now.getMonth()
  const currentYear = now.getFullYear()
  
  // 过滤本月记录
  const monthlyRecords = records.filter(record => {
    const recordDate = new Date(record.date)
    return recordDate.getMonth() === currentMonth && recordDate.getFullYear() === currentYear
  })
  
  monthlyStats.value = {
    attendanceDays: monthlyRecords.filter(r => r.clock_in_time || r.clock_out_time).length,
    lateCount: monthlyRecords.filter(r => r.late_minutes > 0).length,
    earlyLeaveCount: monthlyRecords.filter(r => r.early_leave_minutes > 0).length,
    missingCount: monthlyRecords.filter(r => !r.clock_in_time || !r.clock_out_time).length
  }
}

// 获取考勤记录
const fetchAttendanceRecords = async () => {
  loading.value = true
  try {
    const params = {
      page: pagination.value.currentPage,
      per_page: pagination.value.pageSize
    }
    
    if (filterForm.value.dateRange && filterForm.value.dateRange.length === 2) {
      params.start_date = filterForm.value.dateRange[0]
      params.end_date = filterForm.value.dateRange[1]
    }
    if (filterForm.value.userId) {
      params.user_id = filterForm.value.userId
    }
    if (filterForm.value.status) {
      params.status = filterForm.value.status
    }
    
    const data = await apiService.attendance.getAttendanceRecords(params)
    attendanceRecords.value = data.records || data || []
    pagination.value.total = data.total || data.length || 0
    
    // 计算月度统计
    calculateMonthlyStats()
  } catch (error) {
    ElMessage.error(error.response?.data?.message || '获取考勤记录失败')
  } finally {
    loading.value = false
  }
}

// 获取用户列表
const fetchUsers = async () => {
  try {
    const token = localStorage.getItem('token')
    // /api/users 默认每页仅 20 条且按 id 倒序，导入时自动建档的用户 id 最大，
    // 不传分页参数会导致下拉框只看到 dt_ 开头的用户、老员工被分页截断
    const fetchPage = (perPage) => fetch(`/api/users?per_page=${perPage}`, {
      headers: {
        'Authorization': token ? `Bearer ${token}` : ''
      }
    })
    let response = await fetchPage(500)
    let body = await response.json()
    let data = body?.data || body

    if (response.ok && data.total > (data.users || []).length) {
      // 用户总数超过首屏数量时，按总数再拉一次，确保候选完整
      response = await fetchPage(data.total)
      body = await response.json()
      data = body?.data || body
    }

    if (response.ok) {
      users.value = Array.isArray(data) ? data : (data.users || [])
    } else {
      console.error('获取用户列表失败:', data.message || '未知错误')
    }
  } catch (error) {
    console.error('获取用户列表失败:', error)
  }
}

// 员工下拉显示名：优先中文「姓+名」，无姓名时回退到用户名
const userDisplayName = (u) => {
  const name = `${u.last_name || ''}${u.first_name || ''}`.trim()
  return name || u.username
}

// 获取今日打卡记录
const fetchTodayRecord = async () => {
  try {
    const data = await apiService.attendance.getTodayRecord()
    todayRecord.value = data
  } catch (error) {
    console.error('获取今日记录失败:', error)
    todayRecord.value = null
  }
}

// 打卡相关
const hasClockedIn = computed(() => {
  return todayRecord.value && todayRecord.value.clock_in_time
})

const hasClockedOut = computed(() => {
  return todayRecord.value && todayRecord.value.clock_out_time
})

let punchTimer = null

const handlePunch = async () => {
  punchDialogVisible.value = true
  updateCurrentTime()
  if (punchTimer) clearInterval(punchTimer)
  punchTimer = setInterval(updateCurrentTime, 1000)
  await fetchTodayRecord()
}

onBeforeUnmount(() => {
  if (punchTimer) {
    clearInterval(punchTimer)
    punchTimer = null
  }
})

const updateCurrentTime = () => {
  currentTime.value = new Date().toLocaleString('zh-CN')
}

const getLocation = () => {
  return new Promise((resolve) => {
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (position) => {
          resolve(`${position.coords.latitude.toFixed(6)}, ${position.coords.longitude.toFixed(6)}`)
        },
        () => {
          resolve('定位失败')
        },
        { enableHighAccuracy: true, timeout: 5000 }
      )
    } else {
      resolve('不支持定位')
    }
  })
}

const handleClockIn = async () => {
  try {
    const location = await getLocation()
    await apiService.attendance.clockIn({
      timestamp: new Date().toISOString(),
      location: location,
      device: 'Web'
    })
    ElMessage.success('上班打卡成功')
    punchDialogVisible.value = false
    await fetchTodayRecord()
    await fetchAttendanceRecords()
  } catch (error) {
    ElMessage.error(error.response?.data?.error || error.response?.data?.message || '打卡失败')
  }
}

const handleClockOut = async () => {
  try {
    const location = await getLocation()
    await apiService.attendance.clockOut({
      timestamp: new Date().toISOString(),
      location: location,
      device: 'Web'
    })
    ElMessage.success('下班打卡成功')
    punchDialogVisible.value = false
    await fetchTodayRecord()
    await fetchAttendanceRecords()
  } catch (error) {
    ElMessage.error(error.response?.data?.error || error.response?.data?.message || '打卡失败')
  }
}

// 其他操作
const handleSearch = () => {
  pagination.value.currentPage = 1
  fetchAttendanceRecords()
}

const handleReset = () => {
  filterForm.value = {
    dateRange: [],
    userId: '',
    status: ''
  }
  handleSearch()
}

// 事件记录：按类型筛选
const filteredEvents = computed(() => {
  if (eventFilter.value === 'all') return eventRecords.value
  return eventRecords.value.filter(r => r.type === eventFilter.value)
})

const filterEvents = () => {}

// 事件记录数量统计
const leaveCount = computed(() => eventRecords.value.filter(r => r.type === 'leave').length)
const overtimeCount = computed(() => eventRecords.value.filter(r => r.type === 'overtime').length)

// 点击事件记录跳转
const handleEventClick = (row) => {
  if (row.type === 'leave') {
    router.push('/attendance/leave-application')
  } else if (row.type === 'overtime') {
    router.push('/attendance/overtime-application')
  }
}

// 获取请假和加班记录
const fetchEventRecords = async () => {
  eventLoading.value = true
  try {
    const [leaveRes, overtimeRes] = await Promise.all([
      apiService.attendance.getLeaveApplications({ per_page: 50 }),
      apiService.attendance.getOvertimeApplications({ per_page: 50 })
    ])

    const leaveList = (leaveRes.applications || []).map(item => ({
      id: item.id,
      type: 'leave',
      userName: item.applicant?.name || item.applicant?.username || '未知',
      leaveType: item.leave_type,
      dateText: `${item.start_date || ''} ~ ${item.end_date || ''}`,
      days: item.days,
      reason: item.reason,
      status: (item.status || 'pending').toLowerCase(),
      createdAt: item.created_at
    }))

    const overtimeList = (overtimeRes.applications || []).map(item => ({
      id: item.id,
      type: 'overtime',
      userName: item.applicant?.name || item.applicant?.username || '未知',
      dateText: `${item.date || item.overtime_date || ''} ${item.start_time || ''}~${item.end_time || ''}`,
      hours: item.total_hours,
      reason: item.reason,
      status: (item.status || 'pending').toLowerCase(),
      createdAt: item.created_at
    }))

    // 合并并按创建时间倒序
    eventRecords.value = [...leaveList, ...overtimeList].sort((a, b) => {
      const ta = a.createdAt ? new Date(a.createdAt).getTime() : 0
      const tb = b.createdAt ? new Date(b.createdAt).getTime() : 0
      return tb - ta
    })
  } catch (error) {
    console.error('获取事件记录失败:', error)
    eventRecords.value = []
  } finally {
    eventLoading.value = false
  }
}

// 事件状态格式化
const formatEventStatus = (status) => {
  const map = { pending: '待审批', approved: '已批准', rejected: '已驳回' }
  return map[status] || status || '-'
}

// 请假类型格式化
const formatLeaveType = (type) => {
  const map = {
    sick_leave: '病假',
    personal_leave: '事假',
    annual_leave: '年假',
    marriage_leave: '婚假',
    maternity_leave: '产假',
    paternity_leave: '陪产假',
    bereavement_leave: '丧假',
    other: '其他'
  }
  return map[(type || '').toLowerCase()] || type || '-'
}

const handleSizeChange = (size) => {
  pagination.value.pageSize = size
  fetchAttendanceRecords()
}

const handleCurrentChange = (page) => {
  pagination.value.currentPage = page
  fetchAttendanceRecords()
}

const handleEdit = (record) => {
  // 跳转到编辑页面
  router.push(`/attendance/records/${record.id}`)
}

// 查看详情
const handleViewDetail = async (record) => {
  detailDialogVisible.value = true
  detailLoading.value = true
  detailRecord.value = null
  try {
    const data = await apiService.attendance.getRecordById(record.id)
    detailRecord.value = data
  } catch (error) {
    ElMessage.error(error.response?.data?.error || error.response?.data?.message || '获取详情失败')
    detailDialogVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

const formatStatus = (status) => {
  const statusMap = {
    'present': '正常',
    'late': '迟到',
    'early_leave': '早退',
    'missing': '缺卡',
    'leave': '请假',
    'overtime': '加班',
    'normal': '正常',
    'absent': '缺勤'
  }
  return statusMap[status] || status || '-'
}

const getStatusTagType = (status) => {
  const typeMap = {
    'present': 'success',
    'late': 'warning',
    'early_leave': 'danger',
    'missing': 'info',
    'leave': 'info',
    'overtime': 'warning',
    'normal': 'success',
    'absent': 'danger'
  }
  return typeMap[status] || 'info'
}

// 班次标签类型：根据 shift_type 着色
const getShiftTagType = (shift) => {
  if (!shift) return 'info'
  const st = (shift.shift_type || '').toLowerCase()
  if (st.includes('night') || st.includes('晚') || st.includes('夜')) return 'warning'
  if (st.includes('morning') || st.includes('早')) return 'success'
  if (st.includes('evening') || st.includes('晚') || st.includes('中班')) return 'primary'
  return 'primary'
}

// 跳转到排班管理页面并预选员工 + 日期
const goToShiftManagement = (row) => {
  if (!row?.user?.id || !row?.date) {
    ElMessage.warning('缺少员工或日期信息')
    return
  }
  router.push({
    path: '/attendance/shifts',
    query: {
      user_id: row.user.id,
      date: row.date
    }
  })
}

const handleDelete = async (record) => {
  try {
    await ElMessageBox.confirm('确定删除这条考勤记录吗？', '提示', {
      type: 'warning'
    })

    await apiService.attendance.deleteRecord(record.id)
    ElMessage.success('删除成功')
    fetchAttendanceRecords()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error(error.response?.data?.error || error.response?.data?.message || '删除失败')
    }
  }
}

const handleExport = async () => {
  try {
    const params = { ...filterForm.value }
    
    if (filterForm.value.dateRange && filterForm.value.dateRange.length === 2) {
      params.start_date = filterForm.value.dateRange[0]
      params.end_date = filterForm.value.dateRange[1]
    }
    
    const token = localStorage.getItem('token')
    const response = await fetch(`/api/attendance/records/export?${new URLSearchParams(params)}`, {
      headers: {
        'Authorization': token ? `Bearer ${token}` : ''
      }
    })
    
    if (response.ok) {
      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `考勤记录_${new Date().toISOString().split('T')[0]}.xlsx`
      a.click()
      window.URL.revokeObjectURL(url)
    } else {
      const data = await response.json()
      ElMessage.error(data.message || '导出失败')
    }
  } catch (error) {
    ElMessage.error('导出失败')
  }
}

// ==================== 考勤记录导入 ====================
const importDialogVisible = ref(false)
const importLoading = ref(false)
const importResult = ref(null)
const importFile = ref(null)
// 未匹配员工时是否自动建档（默认开启；新建账号为随机密码，需管理员重置）
const autoCreateUsers = ref(true)

// 打开导入对话框
const handleImportClick = () => {
  importResult.value = null
  importFile.value = null
  autoCreateUsers.value = true
  importDialogVisible.value = true
}

// 重新选择文件
const handleImportReselect = () => {
  importResult.value = null
  importFile.value = null
}

// 报表格式文案（接口返回 grid / daily_detail 或两者组合）
const importFormatText = (fmt) => {
  const map = { grid: '打卡时间月度表', daily_detail: '每日统计明细表' }
  if (!fmt) return '-'
  return fmt.split('+').map((f) => map[f] || f).join(' + ')
}

// 选择文件后先预览（dry_run=1）
const handleImportFileChange = (uploadFile) => {
  if (!uploadFile || !uploadFile.raw) return
  importFile.value = uploadFile.raw
  runImport('预览解析失败')
}

// 调用导入接口；dryRun=true 仅预览，false 确认写入
const runImport = async (failText, dryRun = true) => {
  if (!importFile.value) return
  importLoading.value = true
  try {
    const formData = new FormData()
    formData.append('file', importFile.value)
    formData.append('dry_run', dryRun ? '1' : '0')
    formData.append('auto_create_users', autoCreateUsers.value ? '1' : '0')
    const data = await apiService.attendance.importRecords(formData)
    importResult.value = data
    if (dryRun) {
      if (data.unmatched_names && data.unmatched_names.length) {
        ElMessage.warning(`有 ${data.unmatched_names.length} 名员工未匹配，相关记录已跳过，请核对`)
      } else if (data.records_total > 0) {
        ElMessage.success(`解析成功，共 ${data.records_total} 条记录待导入`)
      } else {
        ElMessage.warning('未解析到任何考勤记录，请检查文件格式')
      }
    }
    return data
  } catch (error) {
    ElMessage.error(error.response?.data?.error || failText || '操作失败')
    if (dryRun) importResult.value = null
    return null
  } finally {
    importLoading.value = false
  }
}

// 确认导入（dry_run=0）
const handleConfirmImport = async () => {
  if (!importFile.value) return
  const data = await runImport('导入失败', false)
  if (data && !data.error) {
    ElMessage.success(data.message || '导入成功')
    importDialogVisible.value = false
    importResult.value = null
    importFile.value = null
    // 导入的多为历史月份数据：自动把日期范围切换到导入周期，
    // 否则列表按最新日期排序，导入的数据会排在很后面看不到
    const period = data.period || ''
    const m = period.match(/(\d{4})-(\d{1,2})/)
    if (m) {
      const y = Number(m[1])
      const mo = Number(m[2])
      const lastDay = new Date(y, mo, 0).getDate()
      const mm = String(mo).padStart(2, '0')
      filterForm.value.dateRange = [
        `${m[1]}-${mm}-01`,
        `${m[1]}-${mm}-${String(lastDay).padStart(2, '0')}`
      ]
    }
    // 刷新列表与统计
    pagination.value.currentPage = 1
    fetchAttendanceRecords()
  }
}

onMounted(() => {
  fetchAttendanceRecords()
  fetchUsers()
  fetchTodayRecord()
  fetchEventRecords()
})
</script>

<style scoped>
/* 导入设计系统 */
@import '@/styles/design-system.css';

.attendance-list-container {
  padding: 0;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 50%, #e2e8f0 100%);
  min-height: 100%;
}

/* 页面头部 - 玻璃拟态风格 */
.page-header {
  position: relative;
  margin-bottom: 9px;
  padding: 12px 15px;
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  border-radius: var(--radius-lg);
  overflow: hidden;
  box-shadow: 0 20px 40px -10px rgba(56, 189, 248, 0.4);
}

.page-header::before {
  content: '';
  position: absolute;
  top: -50%;
  left: -50%;
  width: 200%;
  height: 200%;
  background: radial-gradient(ellipse at top right, rgba(255, 255, 255, 0.15) 0%, transparent 50%),
              radial-gradient(ellipse at bottom left, rgba(14, 165, 233, 0.3) 0%, transparent 50%);
  pointer-events: none;
}

.page-header::after {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: url("data:image/svg+xml,%3Csvg width='60' height='60' viewBox='0 0 60 60' xmlns='http://www.w3.org/2000/svg'%3E%3Cg fill='none' fill-rule='evenodd'%3E%3Cg fill='%23ffffff' fill-opacity='0.05'%3E%3Cpath d='M36 34v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zm0-30V0h-2v4h-4v2h4v4h2V6h4V4h-4zM6 34v-4H4v4H0v2h4v4h2v-4h4v-2H6zM6 4V0H4v4H0v2h4v4h2V6h4V4H6z'/%3E%3C/g%3E%3C/g%3E%3C/svg%3E");
  opacity: 0.5;
  pointer-events: none;
}

.header-bg-decoration {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  overflow: hidden;
  pointer-events: none;
}

.gradient-orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(45px);
  opacity: 0.3;
}

.orb-1 {
  width: 150px;
  height: 150px;
  background: #f093fb;
  top: -38px;
  right: 10%;
  animation: float 6s ease-in-out infinite;
}

.orb-2 {
  width: 112px;
  height: 112px;
  background: #4facfe;
  bottom: -22px;
  right: 30%;
  animation: float 8s ease-in-out infinite reverse;
}

.header-content {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 9px;
}

.title-icon-wrapper {
  width: 36px;
  height: 36px;
  background: rgba(255, 255, 255, 0.2);
  backdrop-filter: blur(10px);
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid rgba(255, 255, 255, 0.3);
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
}

.title-icon {
  font-size: 18px;
  color: white;
}

.title-text h1 {
  margin: 0 0 6px 0;
  color: white;
  font-size: 18px;
  font-weight: 800;
  letter-spacing: -0.5px;
}

.subtitle {
  margin: 0;
  color: rgba(255, 255, 255, 0.9);
  font-size: 10px;
  font-weight: 400;
}

.header-actions {
  display: flex;
  gap: 8px;
}

/* 统计卡片区域 */
.stats-row {
  margin-bottom: 9px;
}

.stat-card {
  position: relative;
  background: rgba(255, 255, 255, 0.95);
  border-radius: var(--radius-lg);
  padding: 11px;
  display: flex;
  align-items: center;
  gap: 9px;
  box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -2px rgba(0, 0, 0, 0.05);
  transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
  border: 1px solid rgba(226, 232, 240, 0.6);
}

.stat-card::before {
  content: '';
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  height: 3px;
  transform: scaleX(0);
  transition: transform 0.4s cubic-bezier(0.4, 0, 0.2, 1);
}

.stat-card:hover {
  transform: translateY(-6px);
  box-shadow: 0 20px 40px -10px rgba(0, 0, 0, 0.15), 0 10px 20px -5px rgba(0, 0, 0, 0.1);
}

.stat-card:hover::before {
  transform: scaleX(1);
}

/* 统计卡片不同配色 */
.stat-card-attendance::before { background: linear-gradient(90deg, #7dd3fc, #38bdf8); }
.stat-card-late::before { background: linear-gradient(90deg, #f59e0b, #fbbf24); }
.stat-card-early::before { background: linear-gradient(90deg, #ef4444, #f87171); }
.stat-card-missing::before { background: linear-gradient(90deg, #6b7280, #9ca3af); }

.stat-icon-wrapper {
  width: 32px;
  height: 32px;
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  transition: all 0.4s;
}

.stat-card:hover .stat-icon-wrapper {
  transform: scale(1.1) rotate(5deg);
}

.stat-icon-wrapper-attendance {
  background: linear-gradient(135deg, #e0e7ff 0%, #c7d2fe 100%);
  color: #7dd3fc;
  box-shadow: 0 4px 15px -3px rgba(56, 189, 248, 0.4);
}

.stat-icon-wrapper-late {
  background: linear-gradient(135deg, #fef3c7 0%, #fde68a 100%);
  color: #d97706;
  box-shadow: 0 4px 15px -3px rgba(245, 158, 11, 0.4);
}

.stat-icon-wrapper-early {
  background: linear-gradient(135deg, #fee2e2 0%, #fecaca 100%);
  color: #dc2626;
  box-shadow: 0 4px 15px -3px rgba(239, 68, 68, 0.4);
}

.stat-icon-wrapper-missing {
  background: linear-gradient(135deg, #f3f4f6 0%, #e5e7eb 100%);
  color: #4b5563;
  box-shadow: 0 4px 15px -3px rgba(107, 114, 128, 0.4);
}

.stat-content {
  flex: 1;
}

.stat-value {
  font-size: 18px;
  font-weight: 800;
  line-height: 1.2;
  background: linear-gradient(135deg, #1e293b 0%, #475569 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.stat-card-attendance .stat-value {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}

.stat-card-late .stat-value {
  background: linear-gradient(135deg, #f59e0b 0%, #fbbf24 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}

.stat-card-early .stat-value {
  background: linear-gradient(135deg, #ef4444 0%, #f87171 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}

.stat-card-missing .stat-value {
  background: linear-gradient(135deg, #6b7280 0%, #9ca3af 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}

.stat-label {
  font-size: 10px;
  color: #64748b;
  font-weight: 500;
  margin-top: 4px;
}

/* 玻璃拟态卡片 - 由全局液态玻璃样式接管 */

/* 筛选区域 */
.filter-section {
  margin-bottom: 24px;
}

.filter-card :deep(.el-card__header) {
  padding: 16px 20px;
  border-bottom: 1px solid rgba(226, 232, 240, 0.6);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: #1e293b;
  font-size: 15px;
}

.card-title .el-icon {
  color: #0ea5e9;
  font-size: 18px;
}

.filter-form {
  padding: 10px 0;
}

.filter-select,
.filter-input {
  width: 160px;
}

.date-picker {
  width: 260px;
}

/* 按钮样式 */
.btn-gradient {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  border: none;
  color: white;
  transition: all 0.3s;
}

.btn-gradient:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px -5px rgba(56, 189, 248, 0.5);
}

.btn-secondary {
  transition: all 0.3s;
}

.btn-secondary:hover {
  background: rgba(56, 189, 248, 0.1);
  border-color: #0ea5e9;
  color: #0ea5e9;
}

/* 内容区域 */
.content-section {
  margin-bottom: 20px;
}

/* 视图切换按钮栏 */
.view-toggle-bar {
  margin-bottom: 16px;
  display: flex;
  justify-content: center;
}

.view-toggle-group :deep(.el-radio-button__inner) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 10px 24px;
  font-weight: 600;
}

.event-title-icon {
  color: #8b5cf6;
  font-size: 20px;
}

.event-radio-group {
  margin-left: auto;
}

/* 事件表格 */
.event-table-wrapper {
  max-height: calc(100vh - 280px);
  overflow-y: auto;
}

.event-table {
  --el-table-header-bg-color: rgba(241, 245, 249, 0.8);
  --el-table-row-hover-bg-color: rgba(139, 92, 246, 0.05);
}

.event-table :deep(.el-table__header th) {
  font-weight: 600;
  color: #1e293b;
  background: rgba(241, 245, 249, 0.8);
  padding: 6px 0;
}

.event-table :deep(.el-table__row td) {
  padding: 4px 0;
}

.event-table :deep(.el-table__row) {
  cursor: pointer;
}

.event-table::-webkit-scrollbar {
  width: 5px;
}

.event-table-wrapper::-webkit-scrollbar {
  width: 5px;
}

.event-table-wrapper::-webkit-scrollbar-thumb {
  background: rgba(139, 92, 246, 0.2);
  border-radius: 3px;
}

.event-table-wrapper::-webkit-scrollbar-track {
  background: transparent;
}

.event-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 0;
  color: #9ca3af;
}

.event-empty .el-icon {
  font-size: 36px;
  margin-bottom: 8px;
}

.event-empty p {
  margin: 0;
  font-size: 13px;
}

/* 事件表格中的徽章和状态 */
.event-type-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
}

.badge-leave {
  background: rgba(59, 130, 246, 0.12);
  color: #2563eb;
}

.badge-overtime {
  background: rgba(245, 158, 11, 0.12);
  color: #d97706;
}

.event-time-text {
  font-size: 12px;
  color: #475569;
  font-family: 'Monaco', 'Menlo', monospace;
}

.event-duration {
  font-weight: 600;
  font-size: 13px;
  color: #7c3aed;
}

.event-status {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
}

.status-pending {
  background: rgba(245, 158, 11, 0.12);
  color: #d97706;
}

.status-approved {
  background: rgba(16, 185, 129, 0.12);
  color: #059669;
}

.status-rejected {
  background: rgba(239, 68, 68, 0.12);
  color: #dc2626;
}

/* 表格头部 */
.table-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.table-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.table-title .el-icon {
  color: #0ea5e9;
  font-size: 20px;
}

.table-title h3 {
  margin: 0;
  font-size: 16px;
  color: #1e293b;
  font-weight: 600;
}

.total-count {
  font-size: 13px;
  color: #64748b;
  margin-left: 8px;
  background: rgba(241, 245, 249, 0.8);
  padding: 4px 12px;
  border-radius: 20px;
}

/* 自定义表格 */
.custom-table {
  --el-table-header-bg-color: rgba(241, 245, 249, 0.8);
  --el-table-row-hover-bg-color: rgba(56, 189, 248, 0.05);
}

.custom-table :deep(.el-table__header th) {
  font-weight: 600;
  color: #1e293b;
  background: rgba(241, 245, 249, 0.8);
}

.custom-table :deep(.el-table__row) {
  transition: all 0.3s;
}

.id-badge {
  font-family: 'Monaco', 'Menlo', monospace;
  font-size: 12px;
  color: #64748b;
  background: rgba(241, 245, 249, 0.8);
  padding: 4px 10px;
  border-radius: 6px;
  font-weight: 500;
}

.user-info {
  line-height: 1.4;
}

.user-name {
  font-weight: 600;
  color: #1e293b;
  font-size: 14px;
}

.date-text {
  font-weight: 500;
  color: #475569;
}

.shift-tag {
  font-weight: 500;
  border-radius: 6px;
}

.shift-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 2px 0;
}

.shift-time {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  color: #64748b;
  font-family: 'Monaco', 'Menlo', monospace;
}

.shift-time .el-icon {
  color: #0ea5e9;
  font-size: 12px;
}

.shift-time-link {
  cursor: pointer;
  color: #0ea5e9;
  text-decoration: none;
  transition: all 0.2s;
  padding: 2px 6px;
  border-radius: 4px;
}

.shift-time-link:hover {
  background: rgba(56, 189, 248, 0.1);
  color: #0284c7;
  text-decoration: underline;
}

.detail-shift-time {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 8px;
  font-size: 13px;
  color: #475569;
  font-family: 'Monaco', 'Menlo', monospace;
}

.detail-shift-time .el-icon {
  color: #0ea5e9;
}

.detail-shift-link {
  margin-left: 8px;
  font-size: 12px;
}

.clock-info {
  line-height: 1.5;
}

.clock-time {
  font-weight: 500;
  color: #1e293b;
  font-size: 13px;
}

.clock-time.text-missing {
  color: #9ca3af;
  font-style: italic;
}

.clock-ip {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 2px;
}

.status-normal {
  font-size: 12px;
  color: #10b981;
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
}

.status-late {
  font-size: 12px;
  color: #f59e0b;
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
}

.status-early {
  font-size: 12px;
  color: #ef4444;
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
}

.hours-badge {
  font-weight: 600;
  color: #64748b;
  font-size: 13px;
}

.hours-badge.hours-normal {
  color: #10b981;
}

.overtime-badge {
  font-weight: 600;
  color: #f59e0b;
  font-size: 13px;
}

.text-muted {
  color: #9ca3af;
}

.action-btn {
  opacity: 0;
  transition: all 0.3s;
}

.custom-table :deep(.el-table__row:hover) .action-btn {
  opacity: 1;
}

/* 分页 */
.pagination-section {
  margin-top: 24px;
  display: flex;
  justify-content: center;
}

/* 打卡对话框 */
.punch-dialog-wrapper :deep(.el-dialog__header) {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  padding: 20px;
  margin-right: 0;
}

.punch-dialog-wrapper :deep(.el-dialog__title) {
  color: white;
  font-weight: 600;
}

.punch-dialog-wrapper :deep(.el-dialog__headerbtn .el-dialog__close) {
  color: white;
}

.punch-dialog {
  text-align: center;
  padding: 10px 0;
}

.current-time {
  font-size: 28px;
  font-weight: 700;
  margin-bottom: 24px;
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  font-family: 'Monaco', 'Menlo', monospace;
}

.punch-buttons {
  display: flex;
  gap: 16px;
  justify-content: center;
  margin-bottom: 24px;
}

.btn-clock-in,
.btn-clock-out {
  flex: 1;
  height: 48px;
  font-size: 15px;
  font-weight: 600;
  border-radius: 12px;
  transition: all 0.3s;
}

.btn-clock-in {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  border: none;
}

.btn-clock-out {
  background: linear-gradient(135deg, #10b981 0%, #34d399 100%);
  border: none;
}

.btn-clock-in:not(:disabled):hover,
.btn-clock-out:not(:disabled):hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.2);
}

.today-record {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  padding: 20px;
  border-radius: 12px;
  border: 1px solid rgba(226, 232, 240, 0.6);
}

.today-record h4 {
  margin: 0 0 16px 0;
  color: #1e293b;
  font-size: 15px;
  font-weight: 600;
}

.record-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid rgba(226, 232, 240, 0.6);
}

.record-item:last-child {
  border-bottom: none;
}

.record-label {
  color: #64748b;
  font-size: 14px;
}

.record-value {
  font-weight: 600;
  color: #9ca3af;
  font-size: 14px;
}

.record-value.text-success {
  color: #10b981;
}

/* 详情对话框 */
.detail-dialog-wrapper :deep(.el-dialog__header) {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  padding: 20px;
  margin-right: 0;
}

.detail-dialog-wrapper :deep(.el-dialog__title) {
  color: white;
  font-weight: 600;
}

.detail-dialog-wrapper :deep(.el-dialog__headerbtn .el-dialog__close) {
  color: white;
}

.detail-content {
  padding: 4px 0;
}

.detail-section {
  margin-bottom: 24px;
}

.detail-section:last-child {
  margin-bottom: 0;
}

.detail-section-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 15px;
  font-weight: 600;
  color: #1e293b;
  margin-bottom: 14px;
  padding-bottom: 8px;
  border-bottom: 2px solid rgba(56, 189, 248, 0.15);
}

.detail-section-title .el-icon {
  color: #0ea5e9;
  font-size: 18px;
}

.detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px 24px;
}

.detail-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.detail-label {
  font-size: 12px;
  color: #94a3b8;
  font-weight: 500;
}

.detail-value {
  font-size: 14px;
  color: #1e293b;
  font-weight: 500;
}

.detail-value.text-missing {
  color: #9ca3af;
  font-style: italic;
}

.detail-value.text-warning {
  color: #f59e0b;
  font-weight: 600;
}

.detail-note {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid rgba(226, 232, 240, 0.6);
  font-size: 14px;
  color: #475569;
  line-height: 1.6;
  white-space: pre-wrap;
}

/* 导入按钮 */
.btn-import {
  background: linear-gradient(135deg, #34d399 0%, #10b981 100%);
  border: none;
  color: white;
  transition: all 0.3s;
}

.btn-import:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px -5px rgba(16, 185, 129, 0.5);
  color: white;
}

/* 导入对话框 */
.import-dialog-wrapper :deep(.el-dialog__header) {
  background: linear-gradient(135deg, #6ee7b7 0%, #10b981 100%);
  padding: 18px 20px;
  margin-right: 0;
}

.import-dialog-wrapper :deep(.el-dialog__title) {
  color: white;
  font-weight: 600;
}

.import-dialog-wrapper :deep(.el-dialog__headerbtn .el-dialog__close) {
  color: white;
}

.import-dialog-body {
  padding: 4px 0;
}

.import-tip {
  margin-bottom: 16px;
}

.import-upload {
  width: 100%;
}

.import-upload :deep(.el-upload-dragger) {
  width: 100%;
  padding: 30px 20px;
  border: 2px dashed #a7f3d0;
  border-radius: 14px;
  background: linear-gradient(135deg, #f0fdf4 0%, #ecfdf5 100%);
  transition: all 0.3s;
}

.import-upload :deep(.el-upload-dragger:hover) {
  border-color: #10b981;
  background: linear-gradient(135deg, #d1fae5 0%, #ecfdf5 100%);
}

.import-upload-icon {
  font-size: 44px;
  color: #10b981;
  margin-bottom: 10px;
}

.import-upload-text {
  font-size: 14px;
  color: #475569;
}

.import-upload-text em {
  color: #10b981;
  font-style: normal;
  font-weight: 600;
}

.import-upload-tip {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 8px;
  text-align: center;
}

.import-option {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-top: 12px;
  padding: 10px 14px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 10px;
}

.import-option-hint {
  font-size: 12px;
  color: #64748b;
}

.import-result {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.import-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.import-summary .el-tag {
  font-size: 13px;
  padding: 6px 12px;
  border-radius: 8px;
}

.import-alert {
  margin: 0;
}

.import-monthly {
  background: rgba(241, 245, 249, 0.7);
  border: 1px solid rgba(226, 232, 240, 0.8);
  border-radius: 12px;
  padding: 12px 14px;
}

.import-monthly-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
  margin-bottom: 8px;
}

.import-monthly-title .el-icon {
  color: #10b981;
}

.import-monthly-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 120px;
  overflow-y: auto;
}

.import-monthly-item {
  display: flex;
  gap: 10px;
  font-size: 13px;
  line-height: 1.6;
}

.import-monthly-name {
  font-weight: 600;
  color: #334155;
  min-width: 60px;
}

.import-monthly-detail {
  color: #64748b;
}

.import-preview-title {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.import-preview-table {
  --el-table-header-bg-color: rgba(240, 253, 244, 0.9);
}

.import-preview-table .text-missing {
  color: #f59e0b;
  font-size: 12px;
}

/* 动画 */
@keyframes fadeInDown {
  from {
    opacity: 0;
    transform: translateY(-30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-20px); }
}

.animate-fade-in-down {
  animation: fadeInDown 0.6s ease-out;
}

.animate-fade-in-up {
  animation: fadeInUp 0.6s ease-out;
  animation-fill-mode: both;
}

.delay-100 { animation-delay: 100ms; }
.delay-200 { animation-delay: 200ms; }
.delay-300 { animation-delay: 300ms; }

/* 移动端适配 */
@media screen and (max-width: 768px) {
  .attendance-list-container {
    padding: 0;
  }

  .view-toggle-group :deep(.el-radio-button__inner) {
    padding: 8px 14px;
    font-size: 12px;
  }

  .event-table-wrapper {
    max-height: 400px;
  }

  .page-header {
    padding: 12px 15px;
    margin-bottom: 9px;
    border-radius: var(--radius-lg);
  }

  .header-content {
    flex-direction: column;
    align-items: flex-start;
    gap: 16px;
  }

  .header-title {
    gap: 9px;
  }

  .title-icon-wrapper {
    width: 36px;
    height: 36px;
    border-radius: var(--radius-md);
  }

  .title-icon {
    font-size: 18px;
  }

  .title-text h1 {
    font-size: 18px;
  }

  .subtitle {
    font-size: 10px;
  }

  .header-actions {
    width: 100%;
    flex-wrap: wrap;
    gap: 8px;
  }

  .header-actions .el-button {
    flex: 1;
    min-width: 80px;
    font-size: 13px;
  }

  .stats-row {
    margin-bottom: 9px;
  }

  .stat-card {
    padding: 11px;
    gap: 9px;
    margin-bottom: 12px;
  }

  .stat-icon-wrapper {
    width: 32px;
    height: 32px;
    border-radius: var(--radius-md);
  }

  .stat-value {
    font-size: 18px;
  }

  .stat-label {
    font-size: 10px;
  }

  .filter-form {
    flex-direction: column;
  }

  .filter-form .el-form-item {
    margin-right: 0;
    margin-bottom: 12px;
    width: 100%;
  }

  .filter-select,
  .filter-input,
  .date-picker {
    width: 100% !important;
  }

  .table-header {
    flex-direction: column;
    align-items: flex-start;
    gap: 12px;
  }

  .action-btn {
    opacity: 1;
  }

  .el-table {
    font-size: 12px !important;
  }

  .el-table th,
  .el-table td {
    padding: 8px 6px !important;
  }

  .pagination-section {
    justify-content: center;
  }

  .punch-buttons {
    flex-direction: column;
    gap: 12px;
  }

  .current-time {
    font-size: 22px;
  }
}

@media screen and (max-width: 480px) {
  .page-header {
    padding: 12px 15px;
  }

  .title-text h1 {
    font-size: 18px;
  }

  .stat-card {
    padding: 11px;
  }

  .stat-value {
    font-size: 18px;
  }

  .el-table {
    font-size: 11px !important;
  }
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
