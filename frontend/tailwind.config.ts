import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: { base: '#080D14', surface: '#111827', mint: '#4ADE80', cyan: '#22D3EE' },
      fontFamily: { sans: ['Inter Variable', 'sans-serif'], mono: ['JetBrains Mono Variable', 'monospace'] },
    },
  },
  plugins: [],
} satisfies Config
