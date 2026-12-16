import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const config = [
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      // Older components type backend JSON loosely; tighten as they are touched.
      "@typescript-eslint/no-explicit-any": "warn",
      // React 19 rule aimed at the React Compiler. "Load data when a dialog
      // opens" effects use this pattern on purpose; review rather than block.
      "react-hooks/set-state-in-effect": "warn",
      "@typescript-eslint/no-unused-vars": ["warn", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
    },
  },
  {
    ignores: [".next/**", "node_modules/**", "coverage/**", "next-env.d.ts"],
  },
];

export default config;
