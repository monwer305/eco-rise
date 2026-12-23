// Expo's preset, with NativeWind's JSX transform so `className` works on every component.
module.exports = function config(api) {
  api.cache(true);
  return {
    presets: [["babel-preset-expo", { jsxImportSource: "nativewind" }], "nativewind/babel"],
  };
};
