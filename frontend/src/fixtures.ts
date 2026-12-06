export const statuses = {
  CONFIRMED: 'Terverifikasi',
  PENDING: 'Menunggu',
  REJECTED: 'Ditolak',
} as const

export type Status = keyof typeof statuses

export const accounts = [
  { platform: 'Instagram', handle: '@nadira.r', score: 97, status: 'CONFIRMED', icon: 'IG', color: 'pink' },
  { platform: 'GitHub', handle: '@nadirar', score: 94, status: 'CONFIRMED', icon: 'GH', color: 'purple' },
  { platform: 'LinkedIn', handle: 'nadira-rahma', score: 90, status: 'CONFIRMED', icon: 'in', color: 'blue' },
  { platform: 'TikTok', handle: '@nadira_r', score: 78, status: 'PENDING', icon: 'TT', color: 'cyan' },
  { platform: 'Reddit', handle: 'u/nadira', score: 42, status: 'REJECTED', icon: 'RD', color: 'orange' },
] as const satisfies readonly { platform: string; handle: string; score: number; status: Status; icon: string; color: string }[]

export const days = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min'] as const

const postsByDay: readonly (readonly (readonly [hour: number, posts: number])[])[] = [
  [[8, 1], [11, 2], [15, 3], [17, 3], [18, 6], [19, 8], [20, 12], [21, 4], [22, 2]],
  [[7, 1], [11, 1], [12, 3], [16, 2], [17, 6], [18, 8], [19, 7], [20, 10], [21, 2], [23, 1]],
  [[9, 1], [11, 2], [12, 4], [14, 2], [17, 3], [18, 7], [19, 8], [20, 5], [21, 4]],
  [[8, 1], [11, 2], [13, 1], [15, 2], [16, 2], [17, 4], [18, 6], [19, 7], [20, 3], [22, 2]],
  [[8, 2], [11, 1], [13, 2], [16, 3], [17, 4], [18, 4], [19, 4], [20, 3], [21, 3], [23, 1]],
  [[7, 1], [8, 2], [9, 3], [10, 4], [11, 3], [15, 2], [19, 2], [20, 5], [21, 2]],
  [[9, 1], [10, 3], [11, 2], [12, 3], [17, 2], [18, 4], [19, 5], [20, 4], [21, 1]],
]

export const activity = postsByDay.map((posts) => {
  const hours = new Map(posts)
  return Array.from({ length: 24 }, (_, hour) => hours.get(hour) ?? 0)
})

export const postCount = activity.flat().reduce((total, count) => total + count, 0)

export const topics = [
  { label: 'Teknologi', weight: 84, color: '#4ade80' },
  { label: 'Desain', weight: 68, color: '#22d3ee' },
  { label: 'Fotografi', weight: 53, color: '#91a7ff' },
  { label: 'Kopi', weight: 36, color: '#a4b4c9' },
] as const
