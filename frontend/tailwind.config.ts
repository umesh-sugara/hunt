import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        serif: ["Spectral", "Georgia", "serif"],
        sans: ["Geist", "system-ui", "sans-serif"],
      },
      colors: {
        // oklch-derived; bg slightly warm, text deep ink, accent restrained ochre
        ink: "oklch(20% 0.02 60)",
        paper: "oklch(98% 0.005 90)",
        muted: "oklch(55% 0.02 70)",
        rule: "oklch(85% 0.01 80)",
        accent: "oklch(58% 0.13 60)",
      },
      maxWidth: { measure: "60ch" },
    },
  },
  plugins: [],
} satisfies Config;
