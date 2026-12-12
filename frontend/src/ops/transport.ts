export interface Identity {
  id: string
  username: string
  role: 'viewer' | 'operator' | 'owner'
}

export interface Session {
  user: Identity | null
  csrfToken: string
  fresh: boolean
}

export interface Pending {
  stage: 'login' | 'enroll' | 'reauth'
  methods: ('totp' | 'webauthn')[]
}

export class OpsFailure extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(code)
  }
}

let csrf: string | undefined

export async function request<T>(path: string, body?: object): Promise<T> {
  if (body && !csrf) await request<Session>('/auth/session')
  const response = await fetch('/api/v1/ops' + path, {
    method: body ? 'POST' : 'GET',
    headers: body ? { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf ?? '' } : {},
    body: body && JSON.stringify(body),
    cache: 'no-store',
    credentials: 'same-origin',
    signal: AbortSignal.timeout(18_000),
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new OpsFailure(response.status, result.errorCode ?? 'OPS_REQUEST_FAILED')
  if (typeof result.csrfToken === 'string') csrf = result.csrfToken
  return result
}

function decode(value: string) {
  return Uint8Array.from(atob(value.replaceAll('-', '+').replaceAll('_', '/').padEnd(Math.ceil(value.length / 4) * 4, '=')), c => c.charCodeAt(0))
}

function encode(value: ArrayBuffer) {
  return btoa(String.fromCharCode(...new Uint8Array(value))).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}

type Encoded<T> = Omit<T, 'challenge' | 'user' | 'allowCredentials' | 'excludeCredentials'> & {
  challenge: string
  user: Omit<PublicKeyCredentialUserEntity, 'id'> & { id: string }
  allowCredentials?: (Omit<PublicKeyCredentialDescriptor, 'id'> & { id: string })[]
  excludeCredentials?: (Omit<PublicKeyCredentialDescriptor, 'id'> & { id: string })[]
}

export async function verifyWebAuthn(enroll: boolean) {
  const base = '/auth/webauthn'
  let credential: Credential | null
  if (enroll) {
    const options = await request<Encoded<PublicKeyCredentialCreationOptions>>(`${base}/options`, {})
    credential = await navigator.credentials.create({ publicKey: {
      ...options, challenge: decode(options.challenge),
      user: { ...options.user, id: decode(options.user.id) },
      excludeCredentials: options.excludeCredentials?.map(item => ({ ...item, id: decode(item.id) })),
    } })
  } else {
    const options = await request<Encoded<PublicKeyCredentialRequestOptions>>(`${base}/options`, {})
    credential = await navigator.credentials.get({ publicKey: {
      ...options, challenge: decode(options.challenge),
      allowCredentials: options.allowCredentials?.map(item => ({ ...item, id: decode(item.id) })),
    } })
  }
  if (!(credential instanceof PublicKeyCredential)) throw new Error('OPS_MFA_CANCELLED')
  const result = { id: credential.id, rawId: encode(credential.rawId), type: credential.type }
  const proof = credential.response
  const clientDataJSON = encode(proof.clientDataJSON)
  if (proof instanceof AuthenticatorAttestationResponse) {
    return request<Session>(`${base}/verify`, {
      ...result, response: { clientDataJSON, attestationObject: encode(proof.attestationObject) },
    })
  }
  if (proof instanceof AuthenticatorAssertionResponse) {
    return request<Session>(`${base}/verify`, { ...result, response: {
      clientDataJSON, authenticatorData: encode(proof.authenticatorData), signature: encode(proof.signature),
      ...(proof.userHandle ? { userHandle: encode(proof.userHandle) } : {}),
    } })
  }
  throw new Error('OPS_INVALID_MFA')
}

export const messages: Record<string, string> = {
  OPS_INVALID_CREDENTIALS: '账号或密码不正确。',
  OPS_RATE_LIMIT: '尝试次数过多，请稍后再试。',
  OPS_INVALID_MFA: '二次验证失败。请使用新的验证码或重新验证安全密钥。',
  OPS_LOGIN_EXPIRED: '认证已过期，请重新登录。',
  OPS_LOGIN_REQUIRED: '运维会话已失效，请重新登录。',
  OPS_REAUTH_REQUIRED: '此操作需要再次认证。',
  OPS_DISABLED: '运维服务已停用。',
  OPS_STORAGE_UNAVAILABLE: '运维存储暂时不可用。',
  OPS_MFA_CANCELLED: '安全密钥请求已取消。',
}

export function errorReason(error: unknown) {
  const code = error instanceof Error ? error.message : ''
  return messages[code] ?? '请求未完成，请检查管理站连接后再试。'
}
