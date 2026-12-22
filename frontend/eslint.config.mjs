import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  globalIgnores([".next/**", "out/**", "build/**", "coverage/**", "playwright-report/**", "next-env.d.ts"]),
  {
    // eslint-plugin-react's "detect" calls context.getFilename(), removed in ESLint 10.
    settings: { react: { version: "18.3" } },
    rules: {
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
      "react/no-unescaped-entities": "off",
      // New React Compiler rules (react-hooks v7). Existing code predates them;
      // warn until the OAuth pages, compose page and AG-UI cards are refactored.
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/refs": "warn",
    },
  },
]);
