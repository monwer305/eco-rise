// Babel for this package's tests (the app's own config compiles it in the bundle).
module.exports = function config(api) {
  api.cache(true);
  return {
    presets: [["babel-preset-expo", { jsxImportSource: "nativewind" }], "nativewind/babel"],
  };
};
