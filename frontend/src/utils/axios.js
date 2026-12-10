import axios from 'axios'
import { getApiKey, clearApiKey } from './auth'

const api = axios.create({ baseURL: '/', timeout: 65000 })

api.interceptors.request.use(config => {
  const password = getApiKey()
  if (password) {
    const encoded = new TextEncoder().encode(`admin:${password}`)
    config.headers.Authorization = `Basic ${btoa(String.fromCharCode(...encoded))}`
  }
  return config
})

api.interceptors.response.use(response => response, error => {
  const { status, data } = error.response ?? {}
  if (!error.config?.skipAuthRedirect && (status === 401 || status === 403) &&
    ['MISSING_KEY', 'INVALID_KEY'].includes(data?.code)) {
    clearApiKey()
    window.dispatchEvent(new Event('auth-required'))
  }
  return Promise.reject(error)
})

export const errorMessage = (error, fallback = '请求失败，请稍后重试') =>
  error.response?.data?.error || fallback

export default api
