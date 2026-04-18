import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}"
  ],
  theme: {
    extend: {
      colors: {
        bg: "#0B0F1A",
        card: "#121826",
        accent: "#3B82F6",
        profit: "#22C55E",
        loss: "#EF4444",
        miaBg: "#0B0F1A",
        miaCard: "#121826",
        miaAccent: "#3B82F6",
        miaAccentAlt: "#8B5CF6",
        miaProfit: "#22C55E",
        miaLoss: "#EF4444",
        miaText: "#E2E8F0",
        miaSubtle: "#94A3B8"
      },
      borderRadius: {
        xl: "1rem",
        "2xl": "1.25rem"
      }
    }
  },
  plugins: []
};

export default config;
