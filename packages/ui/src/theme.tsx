// The theme: follows the system's light/dark setting, publishes the colour tokens as CSS
// variables (so NativeWind classes like `bg-surface` resolve), and gives components that need a
// raw value (placeholder text, status bar, spinners) the current scheme's tokens.
import { vars } from "nativewind";
import { createContext, useContext, useMemo, type ReactNode } from "react";
import { useColorScheme, View } from "react-native";
import { colorVariables, colors, shadows, type ColorScheme, type ColorTokens } from "./tokens";

interface Theme {
  scheme: ColorScheme;
  colors: ColorTokens;
  /** The scheme's box shadows (card, raised). */
  shadows: (typeof shadows)[ColorScheme];
}

const ThemeContext = createContext<Theme>({ scheme: "light", colors: colors.light, shadows: shadows.light });

/** What the colour classes read. Web modals render outside the ThemeProvider's view and must set these again. */
export const variableStyles: Record<ColorScheme, ReturnType<typeof vars>> = {
  light: vars(colorVariables("light")),
  dark: vars(colorVariables("dark")),
};

export interface ThemeProviderProps {
  children: ReactNode;
  /** Force a scheme (tests, previews); by default the system's. */
  scheme?: ColorScheme;
}

export function ThemeProvider({ children, scheme: forced }: ThemeProviderProps) {
  const system = useColorScheme();
  const scheme: ColorScheme = forced ?? (system === "dark" ? "dark" : "light");
  const theme = useMemo(() => ({ scheme, colors: colors[scheme], shadows: shadows[scheme] }), [scheme]);
  return (
    <ThemeContext.Provider value={theme}>
      <View style={variableStyles[scheme]} className="flex-1 bg-surface">
        {children}
      </View>
    </ThemeContext.Provider>
  );
}

export function useTheme(): Theme {
  return useContext(ThemeContext);
}
