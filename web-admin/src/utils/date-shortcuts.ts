/**
 * Shared date range shortcuts for el-date-picker components.
 * Used by FinanceAnalysis.vue, SalesAnalysis.vue, and other SmartBI pages.
 */

export function recentDaysRange(days: number): [Date, Date] {
  const end = new Date()
  const start = new Date()
  start.setTime(start.getTime() - 3600 * 1000 * 24 * days)
  return [start, end]
}

export const last7DaysRange = (): [Date, Date] => recentDaysRange(7)
export const last30DaysRange = (): [Date, Date] => recentDaysRange(30)

export const dateShortcuts = [
  {
    text: '最近7天',
    value: last7DaysRange
  },
  {
    text: '最近30天',
    value: last30DaysRange
  },
  {
    text: '本月',
    value: () => {
      const end = new Date()
      const start = new Date(end.getFullYear(), end.getMonth(), 1)
      return [start, end]
    }
  },
  {
    text: '本季度',
    value: () => {
      const end = new Date()
      const quarter = Math.floor(end.getMonth() / 3)
      const start = new Date(end.getFullYear(), quarter * 3, 1)
      return [start, end]
    }
  },
  {
    text: '本年',
    value: () => {
      const end = new Date()
      const start = new Date(end.getFullYear(), 0, 1)
      return [start, end]
    }
  }
]
