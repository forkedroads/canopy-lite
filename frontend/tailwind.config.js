/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: { 950: "#070B14", 900: "#0B1220", 850: "#0F1930", 800: "#16213F", 700: "#1E2D55", 600: "#2A3F73" },
        accent: { DEFAULT: "#8B9CF9", dim: "#6E80E8", soft: "#AAB6FF" },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
