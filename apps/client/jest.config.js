// Unit and component tests: jest-expo (iOS by default, so `.native` / platform files resolve
// as on a phone) with React Native Testing Library. No network: fetch is always a mock.
module.exports = {
  preset: "jest-expo",
  testTimeout: 20000,
  testMatch: ["<rootDir>/test/**/*.test.ts?(x)"],
  setupFiles: ["<rootDir>/test/setup.ts"],
  moduleNameMapper: { "^@/(.*)$": "<rootDir>/src/$1" },
  transformIgnorePatterns: [
    "node_modules/(?!(?:.pnpm/[^/]+/node_modules/)?((jest-)?react-native|@react-native(-community)?|expo(nent)?|@expo(nent)?/.*|@expo-google-fonts/.*|expo-router|nativewind|react-native-css-interop|openapi-fetch|@ecorise/.*))",
  ],
};
