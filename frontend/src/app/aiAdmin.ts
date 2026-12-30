export const destinations = {
  generation: '教师出题', analytics: '学情分析', comments: '批量评语', learning: '学生学习与编程辅导',
} as const

export const reasoningOptions = [
  { id: 'default', text: '跟随模型（推荐）' },
  { id: 'none', text: '关闭（none）' },
  { id: 'minimal', text: '最低（minimal）' },
  { id: 'low', text: '低（low）' },
  { id: 'medium', text: '中（medium）' },
  { id: 'high', text: '高（high）' },
  { id: 'xhigh', text: '极高（xhigh）' },
  { id: 'max', text: '最高（max）' },
] as const

export interface ModelProfile {
  id: string
  name: string
  baseUrl: string
  local: boolean
  model: string
  reasoningEffort: typeof reasoningOptions[number]['id']
  moderationModel: string
  proxyUrl: string
  proxyLocal: boolean
  proxyUser: string
  timeoutSeconds: number
  maxOutputTokens: number
  dailyPerUser: number
  monthlyRequests: number
  inputPrice: number | null
  outputPrice: number | null
  currency: string
}

export interface PublicProfile extends ModelProfile {
  hasApiKey: boolean
  hasProxyPassword: boolean
  locked: boolean
}
export interface ProfileInput extends ModelProfile {
  apiKey: string | null
  proxyPassword: string | null
}

export interface SchoolAI<T> {
  profiles: T[]
  routes: Record<keyof typeof destinations, string | null>
  studentApproved: boolean
  dailyPerUser: number
  monthlyRequests: number
  pendingLimit: number
  retentionHours: number
}

export interface Counters {
  requests: number
  succeeded: number
  failed: number
  pending: number
  cancelled: number
  calls: number
  moderation: number
  inputTokens: number
  outputTokens: number
  unmetered: number
}
export interface Usage {
  month: string
  schoolRequests: number
  rows: (Counters & { profileId: string; model: string; currency: string; cost: number; feature: string })[]
  days: (Counters & { day: string })[]
}

export interface AIAdmin {
  revision: number
  enabled: boolean
  school: SchoolAI<PublicProfile> & { managed: boolean }
  usage: Usage
}

export interface AIUpdate {
  revision: number
  enabled: boolean
  school: SchoolAI<ProfileInput>
}

export interface ProfileDraft extends Omit<PublicProfile, 'inputPrice' | 'outputPrice'> {
  apiKey: string
  proxyPassword: string
  inputPrice: string
  outputPrice: string
  proxy: boolean
  clearKey: boolean
  clearPassword: boolean
}

export function draftProfile(item: PublicProfile): ProfileDraft {
  return { ...item, inputPrice: String(item.inputPrice ?? ''), outputPrice: String(item.outputPrice ?? ''),
    apiKey: '', proxyPassword: '', clearKey: false, clearPassword: false, proxy: Boolean(item.proxyUrl) }
}

export function profileInput(item: ProfileDraft): ProfileInput {
  return {
    id: item.id, name: item.name.trim(), baseUrl: item.baseUrl.trim(), local: item.local, model: item.model.trim(),
    reasoningEffort: item.reasoningEffort, moderationModel: item.moderationModel.trim(), apiKey: item.clearKey ? '' : item.apiKey.trim() || null,
    proxyUrl: item.proxy ? item.proxyUrl.trim() : '', proxyLocal: item.proxy && item.proxyLocal,
    proxyUser: item.proxy ? item.proxyUser.trim() : '',
    proxyPassword: !item.proxy || item.clearPassword ? '' : item.proxyPassword || null,
    timeoutSeconds: item.timeoutSeconds, maxOutputTokens: item.maxOutputTokens,
    dailyPerUser: item.dailyPerUser, monthlyRequests: item.monthlyRequests, currency: item.currency,
    inputPrice: item.inputPrice.trim() ? Number(item.inputPrice) : null,
    outputPrice: item.outputPrice.trim() ? Number(item.outputPrice) : null,
  }
}

export function validCount(value: number, max: number, min = 1) {
  return Number.isInteger(value) && value >= min && value <= max
}

export function invalidProfile(item: ProfileDraft) {
  if (!item.name.trim() || !item.model.trim() || !item.baseUrl.trim()) return '请填写显示名称、模型名称和 API 基础地址。'
  if (!item.local && !(item.apiKey.trim() || item.hasApiKey && !item.locked)) return '公网模型需要 API 密钥。'
  if (item.proxy && !item.proxyUrl.trim()) return '请填写代理地址，或取消使用网络代理。'
  if (item.proxy && !/^https:\/\//i.test(item.baseUrl.trim())) return '通过代理连接时，模型的 API 基础地址必须使用 HTTPS。'
  if (item.proxy && !(item.proxyLocal ? /^https?:\/\//i : /^https:\/\//i).test(item.proxyUrl.trim()))
    return '公网代理须使用 HTTPS。信任的内网代理可使用 HTTP，请确认协议和内网选项。'
  if (item.proxy && item.proxyPassword && !item.clearPassword && !item.proxyUser.trim()) return '使用代理密码时请填写代理用户名。'
  if (Boolean(item.inputPrice.trim()) !== Boolean(item.outputPrice.trim()) ||
    [item.inputPrice, item.outputPrice].some(p => p.trim() && (!/^\d+(\.\d+)?$/.test(p.trim()) || Number(p) > 1_000_000)))
    return '输入与输出单价请同时留空或填写 0 到 1000000 之间的数字。'
  if (!validCount(item.timeoutSeconds, 30, 2) || !validCount(item.maxOutputTokens, 8000, 256))
    return '请检查模型超时时间与最大输出长度。'
  if (!validCount(item.dailyPerUser, 1_000_000) || !validCount(item.monthlyRequests, 100_000_000))
    return '请输入整数额度，个人每日 1 至 100 万次，全校每月 1 至 1 亿次。'
  return ''
}
