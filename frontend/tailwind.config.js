/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        studio: {
          bg: '#090d14',
          panel: '#101622',
          card: '#161f30',
          border: '#243147',
        },
      },
    },
  },
  plugins: [],
}
