// ESLint 9 flat config, run by the ESLint CLI (`npm run lint`); Next 16 has
// no `next lint`. eslint-config-next 16 ships its presets as flat config.
import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  { ignores: [".next/**", "node_modules/**", "coverage/**", "next-env.d.ts"] },
  ...nextCoreWebVitals,
  {
    // New in eslint-plugin-react-hooks 7 (React Compiler rules). The others
    // pass; these two flag existing patterns (fetch-on-mount effects that set
    // loading state, a Date.now() "New" badge). Turned off until those
    // components are refactored and checked in a browser, not in the upgrade.
    rules: {
      "react-hooks/set-state-in-effect": "off",
      "react-hooks/purity": "off",
    },
  },
];

export default config;
