// ESLint 9 flat config. `next lint` is deprecated in Next 15 and removed in
// 16, so the ESLint CLI runs directly (npm run lint). FlatCompat loads the
// classic `next/core-web-vitals` preset until eslint-config-next 16, which
// ships a native flat config.
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { FlatCompat } from "@eslint/eslintrc";

const compat = new FlatCompat({ baseDirectory: dirname(fileURLToPath(import.meta.url)) });

const config = [
  { ignores: [".next/**", "node_modules/**", "coverage/**", "next-env.d.ts"] },
  ...compat.extends("next/core-web-vitals"),
];

export default config;
