/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: [
    "./index.html",
    "./src/**/*.{ts,tsx,js,jsx}",
  ],
  theme: {
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        popover: {
          DEFAULT: "hsl(var(--popover))",
          foreground: "hsl(var(--popover-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
      },
      fontFamily: {
        sans: ["var(--sf-font-family)"],
        menu: ["var(--sf-font-family-menu)"],
        heading: ["var(--sf-font-family-heading)"],
        mono: ["var(--sf-font-family-mono)"],
      },
      borderRadius: {
        none: "0px",
        sm: "calc(var(--radius) * 0.6)",
        DEFAULT: "calc(var(--radius) * 0.8)",
        md: "calc(var(--radius) * 0.8)",
        lg: "var(--radius)",
        xl: "calc(var(--radius) * 1.4)",
        "2xl": "calc(var(--radius) * 1.8)",
        "3xl": "calc(var(--radius) * 2.5)",
        full: "9999px",
      },
      fontSize: {
        xs: [
          "calc(0.75rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(1rem * var(--sf-font-scale, 1))" },
        ],
        sm: [
          "calc(0.875rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(1.25rem * var(--sf-font-scale, 1))" },
        ],
        base: [
          "calc(1rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(1.5rem * var(--sf-font-scale, 1))" },
        ],
        lg: [
          "calc(1.125rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(1.75rem * var(--sf-font-scale, 1))" },
        ],
        xl: [
          "calc(1.25rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(1.75rem * var(--sf-font-scale, 1))" },
        ],
        "2xl": [
          "calc(1.5rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(2rem * var(--sf-font-scale, 1))" },
        ],
        "3xl": [
          "calc(1.875rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(2.25rem * var(--sf-font-scale, 1))" },
        ],
        "4xl": [
          "calc(2.25rem * var(--sf-font-scale, 1))",
          { lineHeight: "calc(2.5rem * var(--sf-font-scale, 1))" },
        ],
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
}
