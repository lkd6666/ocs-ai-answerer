const ADMIN_STORAGE = 'ocs_admin_token'
const ANSWER_STORAGE = 'ocs_answer_token'

export const getApiKey = () => sessionStorage.getItem(ADMIN_STORAGE) || ''
export const saveApiKey = (key) => sessionStorage.setItem(ADMIN_STORAGE, key)
const answerStorageKey = id => ANSWER_STORAGE + ':' + id

export function getAnswerToken(id) {
  return sessionStorage.getItem(answerStorageKey(id))
    || (id === 'default' ? sessionStorage.getItem(ANSWER_STORAGE) : '')
    || ''
}

export function saveAnswerToken(id, token) {
  sessionStorage.setItem(answerStorageKey(id), token)
  if (id === 'default') sessionStorage.removeItem(ANSWER_STORAGE)
}

export function removeAnswerToken(id) {
  sessionStorage.removeItem(answerStorageKey(id))
  if (id === 'default') sessionStorage.removeItem(ANSWER_STORAGE)
}

export function clearApiKey() {
  sessionStorage.removeItem(ADMIN_STORAGE)
  sessionStorage.removeItem(ANSWER_STORAGE)
  for (const key of Object.keys(sessionStorage)) {
    if (key.startsWith(ANSWER_STORAGE + ':')) sessionStorage.removeItem(key)
  }
  localStorage.removeItem('ocs_api_key')
}

export function generateToken() {
  return Array.from(crypto.getRandomValues(new Uint8Array(24)), byte => byte.toString(16).padStart(2, '0')).join('')
}
