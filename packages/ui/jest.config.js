// Component tests: jest-expo (React Native preset) with React Native Testing Library.
module.exports = {
  preset: "jest-expo",
  testTimeout: 20000,
  testMatch: ["<rootDir>/test/**/*.test.ts?(x)"],
  transformIgnorePatterns: [
    "node_modules/(?!(?:.pnpm/[^/]+/node_modules/)?((jest-)?react-native|@react-native(-community)?|expo(nent)?|@expo(nent)?/.*|nativewind|react-native-css-interop))",
  ],
};
