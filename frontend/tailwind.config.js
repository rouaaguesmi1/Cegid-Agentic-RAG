/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        cegid: {
          blue:       "#1515E0",
          "blue-dark":"#0C0CAA",
          "blue-light":"#4444F0",
          "blue-pale": "#E8E8FC",
          "blue-bg":   "#F0F0FD",
        },
        // Used as text-text-primary / -secondary / -muted. Muted meets WCAG AA
        // (4.9:1 on white) for the small labels it is used on.
        text: {
          primary:   "#1A1A2E",
          secondary: "#5C5C7A",
          muted:     "#6E6E88",
        },
        surface: {
          DEFAULT: "#FFFFFF",
          muted:   "#F7F7FD",
          border:  "#E4E4F0",
        },
      },
      fontFamily: {
        sans: ["'DM Sans'", "system-ui", "sans-serif"],
        display: ["'Space Grotesk'", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "monospace"],
      },
      boxShadow: {
        card:  "0 1px 4px rgba(21,21,224,0.08), 0 0 0 1px rgba(21,21,224,0.06)",
        panel: "0 2px 12px rgba(21,21,224,0.1)",
        float: "0 8px 32px rgba(21,21,224,0.18)",
      },
      animation: {
        "fade-in":    "fadeIn 0.2s ease-out",
        "slide-up":   "slideUp 0.25s ease-out",
        "pulse-blue": "pulseBlue 2s ease-in-out infinite",
        "typing":     "typing 1.2s steps(3) infinite",
      },
      keyframes: {
        fadeIn:  { from: { opacity: 0 }, to: { opacity: 1 } },
        slideUp: { from: { opacity: 0, transform: "translateY(8px)" }, to: { opacity: 1, transform: "translateY(0)" } },
        pulseBlue: { "0%,100%": { opacity: 1 }, "50%": { opacity: 0.5 } },
        typing:   { "0%,66%": { content: "''" }, "33%": { content: "'·'" }, "66%": { content: "'··'" }, "99%": { content: "'···'" } },
      },
    },
  },
  plugins: [],
};
