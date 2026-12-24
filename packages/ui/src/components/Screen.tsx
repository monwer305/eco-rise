// The frame of every screen: safe areas (notch, home indicator), the keyboard kept out of the
// way of inputs, a readable column on wide screens, and optional scrolling with pull to refresh.
// Behind it all, the page canvas: fixed to the screen while the content scrolls over it.
import type { ReactElement, ReactNode } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, useWindowDimensions, View, type RefreshControlProps } from "react-native";
import { useSafeAreaInsets, type Edge } from "react-native-safe-area-context";
import { sizes } from "../tokens";
import { Canvas } from "./Canvas";

export interface ScreenProps {
  children: ReactNode;
  /** Scroll the content (default). Off for screens that manage their own list. */
  scroll?: boolean;
  /** A <RefreshControl> for pull to refresh (mobile). */
  refreshControl?: ReactElement<RefreshControlProps>;
  /** Safe-area edges to pad; a screen under a header or above tabs leaves those out. */
  edges?: readonly Edge[];
  /** How wide the content gets on large screens: a reading column (default) or a page. */
  width?: "content" | "page";
  testID?: string;
}

const allEdges: readonly Edge[] = ["top", "right", "bottom", "left"];

export function Screen({ children, scroll = true, refreshControl, edges = allEdges, width = "content", testID }: ScreenProps) {
  const window = useWindowDimensions();
  const wide = window.width >= sizes.wide;
  const insets = useSafeAreaInsets();
  const padding = {
    paddingTop: edges.includes("top") ? insets.top : 0,
    paddingBottom: edges.includes("bottom") ? insets.bottom : 0,
    paddingLeft: edges.includes("left") ? insets.left : 0,
    paddingRight: edges.includes("right") ? insets.right : 0,
  };
  const column = (
    <View className={`w-full gap-6 self-center ${width === "page" ? "max-w-page" : "max-w-content"} ${wide ? "px-8 py-10" : "px-5 py-6"}`}>{children}</View>
  );
  return (
    <View testID={testID} style={padding} className="flex-1 bg-surface">
      <Canvas />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} className="flex-1">
        {scroll ? (
          <ScrollView
            className="flex-1"
            contentContainerClassName="grow"
            keyboardShouldPersistTaps="handled"
            refreshControl={refreshControl}
          >
            {column}
          </ScrollView>
        ) : (
          column
        )}
      </KeyboardAvoidingView>
    </View>
  );
}
