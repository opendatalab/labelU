/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  content: [
    './components/**/*.{ts,tsx,js,jsx}',
    './theme/**/*.{ts,tsx,js,jsx}',
    './docs/**/*.{md,mdx}',
  ],
  theme: {
    extend: {
      fontFamily: {
        mono: [
          'ui-monospace',
          'SFMono-Regular',
          'JetBrains Mono',
          'Fira Code',
          'Menlo',
          'Monaco',
          'Consolas',
          'Liberation Mono',
          'monospace',
        ],
      },
      colors: {
        brand: {
          DEFAULT: '#0d53de',
          hover: '#3477eb',
          active: '#0238b8',
          soft: '#e6f2ff',
          border: '#91caff',
          dark: '#4096ff',
        },
      },
    },
  },
  plugins: [],
};
