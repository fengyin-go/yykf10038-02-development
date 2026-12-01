<template>
  <section class="page fire-detour">
    <header class="page-head">
      <div>
        <h2>防火绕行台</h2>
        <p class="page-desc">
          按本轮和候补分别列出覆盖巡查区域的巡护路线，值班员从覆盖该区的已启用路线中签发绕行通行单；
          同一轮巡查同时只有一张可用于确认的通行单，未取得本轮任务的巡护员只能回看原单。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh-desk" @click="reload">刷新视图</button>
      </div>
    </header>

    <div v-if="loading" class="loading">加载中…</div>
    <div v-else-if="errorMessage" class="error-text">{{ errorMessage }}</div>

    <template v-else>
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">巡查轮次</span>
          <strong class="stat-value">{{ desk.rounds?.length ?? 0 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">生效通行单（每轮至多一张）</span>
          <strong class="stat-value">{{ desk.active_permit_count }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">待站内签收回执</span>
          <strong class="stat-value">{{ desk.pending_receipt_count }}</strong>
        </article>
      </div>

      <!-- 队员通行单视角 -->
      <section class="cross-section">
        <h3>队员当前拿到的通行单</h3>
        <form class="filter-bar" @submit.prevent="loadMember">
          <label class="filter-item">
            <span>选择队员</span>
            <select v-model="selectedMemberId" data-testid="member-select">
              <option v-for="m in desk.members" :key="m.id" :value="m.id">
                {{ m.所属队伍 }} · {{ m.队员姓名 }}（{{ m.岗位 }}）
              </option>
            </select>
          </label>
          <button class="btn" type="submit" data-testid="query-member">核对可办通行单</button>
        </form>

        <table v-if="memberView" class="data-table">
          <thead>
            <tr>
              <th>通行单编号</th>
              <th>巡查轮次</th>
              <th>路线</th>
              <th>单别</th>
              <th>通行单状态</th>
              <th>是否可办确认</th>
              <th>回执</th>
              <th>实地确认</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in memberView.permits" :key="p.id" :data-status="p.status">
              <td>{{ p.通行单编号 }}</td>
              <td>{{ p.巡查轮次 }}</td>
              <td>{{ p.路线名称 }}</td>
              <td>{{ p.单别 }}</td>
              <td>{{ p.status }}</td>
              <td>
                <span v-if="p.可办理确认" class="badge ok">可办理</span>
                <span v-else class="badge off" :title="p.不可办理原因">仅可回看</span>
              </td>
              <td>{{ p.确认回执 ? p.确认回执.回执编号 + '（' + p.确认回执.回执状态 + '）' : '—' }}</td>
              <td>
                <button
                  v-if="p.可办理确认"
                  class="link"
                  type="button"
                  :data-testid="`confirm-${p.id}`"
                  @click="onConfirm(p)"
                >
                  办理实地确认
                </button>
                <span v-else class="muted-text">{{ p.不可办理原因 }}</span>
              </td>
            </tr>
            <tr v-if="!memberView.permits.length">
              <td colspan="8" class="empty-state">该队员当前没有通行单</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- 按巡查轮次的绕行办理视图 -->
      <section v-for="round in desk.rounds" :key="round.防火记录id" class="cross-section round-card">
        <h3>
          {{ round.巡查轮次 }} · {{ round.巡查区域 }}
          <span class="badge" :class="round.防火状态 === '已巡查' ? 'ok' : 'warn'">
            防火记录状态：{{ round.防火状态 }}
          </span>
        </h3>

        <div class="route-columns">
          <div class="route-col">
            <h4>本轮路线（已启用，可签发）</h4>
            <table class="data-table">
              <thead>
                <tr><th>路线</th><th>覆盖区域</th><th>负责人</th><th>签发</th></tr>
              </thead>
              <tbody>
                <tr v-for="r in round.本轮路线" :key="r.路线id">
                  <td>{{ r.路线名称 }}</td>
                  <td>{{ r.覆盖区域 }}</td>
                  <td>{{ r.负责人 }}</td>
                  <td>
                    <button
                      class="link"
                      type="button"
                      :data-testid="`issue-${round.防火记录id}-${r.路线id}`"
                      :disabled="!!round.生效通行单"
                      :title="round.生效通行单 ? '本轮已有生效通行单，请改派' : ''"
                      @click="openIssue(round, r)"
                    >
                      签发通行单
                    </button>
                  </td>
                </tr>
                <tr v-if="!round.本轮路线.length">
                  <td colspan="4" class="empty-state">暂无已启用覆盖路线</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="route-col">
            <h4>候补路线（未启用/已废止，仅供回看）</h4>
            <table class="data-table">
              <thead>
                <tr><th>路线</th><th>路线状态</th><th>说明</th></tr>
              </thead>
              <tbody>
                <tr v-for="r in round.候补路线" :key="r.路线id">
                  <td>{{ r.路线名称 }}</td>
                  <td>{{ r.路线状态 }}</td>
                  <td class="muted-text">未处于已启用，不能据此签发或确认</td>
                </tr>
                <tr v-if="!round.候补路线.length">
                  <td colspan="3" class="empty-state">无候补路线</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <h4>本轮换行通行单（同一轮可能有多张，但仅一张生效）</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>通行单编号</th><th>路线</th><th>持单队伍/队员</th><th>单别</th>
              <th>状态</th><th>改派</th><th>查看回执</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in round.通行单列表" :key="p.id" :data-active="p.status === '生效'">
              <td>{{ p.通行单编号 }}</td>
              <td>{{ p.路线名称 }}</td>
              <td>{{ p.持单队伍 }} · {{ p.持单队员 }}</td>
              <td>{{ p.单别 }}</td>
              <td>
                <span class="badge" :class="p.status === '生效' ? 'ok' : 'off'">{{ p.status }}</span>
              </td>
              <td>
                <button
                  v-if="p.status === '生效'"
                  class="link"
                  type="button"
                  :data-testid="`reassign-${p.id}`"
                  @click="openReassign(round, p)"
                >
                  发出改派
                </button>
                <span v-else class="muted-text">—</span>
              </td>
              <td>
                <span v-if="round.回执列表.length">
                  <span v-for="rc in round.回执列表" :key="rc.id" class="receipt-chip">
                    {{ rc.回执编号 }}（{{ rc.回执状态 }}）
                  </span>
                </span>
                <span v-else class="muted-text">暂无回执</span>
              </td>
            </tr>
            <tr v-if="!round.通行单列表.length">
              <td colspan="7" class="empty-state">本轮尚未签发通行单</td>
            </tr>
          </tbody>
        </table>

        <div v-if="round.回执列表.some((r: any) => r.回执状态 === '待签收')" class="sign-bar">
          <button
            v-for="rc in round.回执列表.filter((r: any) => r.回执状态 === '待签收')"
            :key="rc.id"
            class="btn primary"
            type="button"
            :data-testid="`sign-${rc.id}`"
            @click="onSign(rc)"
          >
            站内签收 {{ rc.回执编号 }}
          </button>
        </div>
      </section>
    </template>

    <!-- 签发/改派弹窗 -->
    <div v-if="dialog.open" class="modal-backdrop" data-testid="permit-dialog">
      <form class="modal" @submit.prevent="submitDialog">
        <h3>{{ dialog.mode === 'issue' ? '签发绕行通行单' : '改派绕行通行单' }}</h3>
        <p class="page-desc">
          巡查区域：{{ dialog.area }}；选定路线：{{ dialog.routeName }}
        </p>
        <label class="create-field">
          <span>实际出发的巡护员</span>
          <select v-model="dialog.memberId" data-testid="dialog-member">
            <option v-for="m in desk.members" :key="m.id" :value="m.id">
              {{ m.所属队伍 }} · {{ m.队员姓名 }}
            </option>
          </select>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog.open = false">取消</button>
          <button class="btn primary" type="submit" data-testid="dialog-submit">
            {{ dialog.mode === 'issue' ? '确认签发' : '确认改派' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  confirmDetourPermit,
  issueDetourPermit,
  loadFireDesk,
  loadMemberPermits,
  reassignDetourPermit,
  signDetourReceipt,
} from '@/api/backend-service'

const desk = ref<any>({ rounds: [], members: [] })
const memberView = ref<any>(null)
const selectedMemberId = ref<number>(1)
const loading = ref(true)
const errorMessage = ref('')

const dialog = ref<{
  open: boolean
  mode: 'issue' | 'reassign'
  fireId: number
  routeId: number
  oldPermitId: number | null
  routeName: string
  area: string
  memberId: number
}>({
  open: false, mode: 'issue', fireId: 0, routeId: 0, oldPermitId: null,
  routeName: '', area: '', memberId: 1,
})

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    desk.value = await loadFireDesk()
    if (desk.value.members?.length) selectedMemberId.value = desk.value.members[0].id
    await loadMember()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '防火绕行台加载失败'
  } finally {
    loading.value = false
  }
}

async function loadMember() {
  errorMessage.value = ''
  try {
    memberView.value = await loadMemberPermits(selectedMemberId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '队员通行单加载失败'
  }
}

function openIssue(round: any, route: any) {
  dialog.value = {
    open: true, mode: 'issue', fireId: round.防火记录id, routeId: route.路线id,
    oldPermitId: null, routeName: route.路线名称, area: round.巡查区域,
    memberId: desk.value.members[0]?.id ?? 1,
  }
}

function openReassign(round: any, permit: any) {
  dialog.value = {
    open: true, mode: 'reassign', fireId: round.防火记录id, routeId: permit.路线id,
    oldPermitId: permit.id, routeName: permit.路线名称, area: round.巡查区域,
    memberId: permit.持单队员id,
  }
}

async function submitDialog() {
  errorMessage.value = ''
  try {
    const result = dialog.value.mode === 'issue'
      ? await issueDetourPermit(dialog.value.fireId, dialog.value.routeId, dialog.value.memberId)
      : await reassignDetourPermit(
          dialog.value.oldPermitId as number,
          dialog.value.routeId,
          dialog.value.memberId,
        )
    if (!result.ok) throw new Error(result.message)
    dialog.value.open = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '通行单办理失败'
  }
}

async function onConfirm(permit: any) {
  errorMessage.value = ''
  try {
    const result = await confirmDetourPermit(permit.id, selectedMemberId.value)
    if (!result.ok) throw new Error(result.message)
    window.alert(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '实地确认失败'
  }
}

async function onSign(receipt: any) {
  errorMessage.value = ''
  try {
    const result = await signDetourReceipt(receipt.id)
    if (!result.ok) throw new Error(result.message)
    window.alert(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '站内签收失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.round-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 16px; background: #fff; }
.route-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 8px 0; }
.route-col h4 { margin: 4px 0; font-size: 13px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.warn { background: #fef3c7; color: #92400e; }
.badge.off { background: #f1f5f9; color: #64748b; }
.muted-text { color: var(--muted); font-size: 12px; }
.sign-bar { margin-top: 10px; display: flex; gap: 8px; }
.receipt-chip { display: inline-block; margin-right: 6px; background: #eef2ff; color: #3730a3; border-radius: 8px; padding: 2px 8px; font-size: 12px; }
.loading { color: var(--muted); }
</style>
