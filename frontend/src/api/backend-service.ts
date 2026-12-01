import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// --- 跨模块联动 API ---

export async function loadCrossDashboard(): Promise<any> {
  const response = await request('/api/cross/dashboard')
  if (!response.ok) throw new Error('跨模块看板读取失败')
  return await response.json()
}

export async function loadRouteObservations(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/observations`)
  if (!response.ok) throw new Error('路线关联观测加载失败')
  return await response.json()
}

export async function loadRouteIllegalClues(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/illegal-clues`)
  if (!response.ok) throw new Error('路线关联线索加载失败')
  return await response.json()
}

export async function loadReportSummary(reportId: number): Promise<any> {
  const response = await request(`/api/cross/report/${reportId}/summary`)
  if (!response.ok) throw new Error('报告汇总加载失败')
  return await response.json()
}

// --- 防火绕行台 API ---

export async function loadFireDesk(): Promise<any> {
  const response = await request('/api/fire-detour/desk')
  if (!response.ok) throw new Error('防火绕行台加载失败')
  return await response.json()
}

export async function loadCoveringRoutes(fireId: number): Promise<any> {
  const response = await request(`/api/fire-detour/fires/${fireId}/routes`)
  if (!response.ok) throw new Error('覆盖路线加载失败')
  return await response.json()
}

export async function loadMemberPermits(memberId: number): Promise<any> {
  const response = await request(`/api/fire-detour/members/${memberId}/permits`)
  if (!response.ok) throw new Error('队员通行单加载失败')
  return await response.json()
}

export async function issueDetourPermit(
  fireId: number,
  routeId: number,
  memberId: number,
): Promise<any> {
  const response = await request('/api/fire-detour/permits/issue', {
    method: 'POST',
    body: JSON.stringify({ fire_id: fireId, route_id: routeId, member_id: memberId }),
  })
  return await response.json()
}

export async function reassignDetourPermit(
  oldPermitId: number,
  routeId: number,
  memberId: number,
): Promise<any> {
  const response = await request('/api/fire-detour/permits/reassign', {
    method: 'POST',
    body: JSON.stringify({
      old_permit_id: oldPermitId,
      route_id: routeId,
      member_id: memberId,
    }),
  })
  return await response.json()
}

export async function confirmDetourPermit(
  permitId: number,
  memberId: number,
  fireSituation = '未见明火',
): Promise<any> {
  const response = await request('/api/fire-detour/permits/confirm', {
    method: 'POST',
    body: JSON.stringify({
      permit_id: permitId,
      member_id: memberId,
      fire_situation: fireSituation,
    }),
  })
  return await response.json()
}

export async function signDetourReceipt(receiptId: number): Promise<any> {
  const response = await request('/api/fire-detour/receipts/sign', {
    method: 'POST',
    body: JSON.stringify({ receipt_id: receiptId }),
  })
  return await response.json()
}

export async function loadDetourReceipts(includeRevoked = true): Promise<any> {
  const response = await request(`/api/fire-detour/receipts?include_revoked=${includeRevoked}`)
  if (!response.ok) throw new Error('确认回执台账加载失败')
  return await response.json()
}
