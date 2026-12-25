// A sheet from the bottom of the screen (a centred panel on wide screens) for a short
// explanation. A real modal: focus moves to its heading on open and stays inside (react-native-web
// traps it, and gives focus back to what opened it on close); the dimmed scrim behind is a mouse
// and touch target only (not focusable, hidden from assistive tech, no label);
// Escape and the system back gesture close it, and it slides in unless the system asks for
// less motion. The page behind is dimmed, not hidden. What doesn't fit the screen scrolls.
import { useCallback, useRef, type ComponentRef, type ReactNode } from "react";
import { AccessibilityInfo, Modal, Platform, Pressable, ScrollView, useWindowDimensions, View, type Text as RNText, type TextProps } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useReducedMotion } from "../motion";
import { useTheme, variableStyles } from "../theme";
import { sizes } from "../tokens";
import { Button } from "./Button";
import { Text } from "./Text";

export interface SheetProps {
  visible: boolean;
  title: string;
  onClose: () => void;
  /** Another word for "Close" where that could mean something else ("Close this circle?"). */
  closeLabel?: string;
  children: ReactNode;
  testID?: string;
}

// Web only: the heading can take focus from code (tabindex -1), not from Tab. Not in RN's types.
const focusableFromCode = (Platform.OS === "web" ? { tabIndex: -1 } : {}) as Partial<TextProps>;

export function Sheet({ visible, title, onClose, closeLabel = "Close", children, testID }: SheetProps) {
  const reduced = useReducedMotion();
  const { scheme, shadows } = useTheme();
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const wide = width >= sizes.wide;
  const heading = useRef<ComponentRef<typeof RNText>>(null);
  // Into the dialog on open: the heading (web: keyboard focus; native: screen-reader focus).
  const focusHeading = useCallback(() => {
    const node = heading.current;
    if (!node) return;
    if (Platform.OS === "web") {
      node.focus();
      return;
    }
    AccessibilityInfo.sendAccessibilityEvent(node, "focus");
  }, []);
  return (
    <Modal visible={visible} transparent animationType={reduced ? "none" : wide ? "fade" : "slide"} onRequestClose={onClose} onShow={focusHeading}>
      <View style={variableStyles[scheme]} className={`flex-1 ${wide ? "items-center justify-center" : "justify-end"}`}>
        <Pressable
          aria-hidden
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          focusable={false}
          onPress={onClose}
          className="absolute inset-0 bg-shadow/40"
        />
        <View
          testID={testID}
          accessibilityViewIsModal
          role="dialog"
          aria-modal
          aria-label={title}
          style={[{ boxShadow: shadows.raised, paddingBottom: Math.max(insets.bottom, 16), maxHeight: height - insets.top - 16 }]}
          className={`w-full max-w-content bg-surface-elevated ${wide ? "rounded-xl" : "rounded-t-xl"}`}
        >
          <ScrollView className="shrink grow-0" contentContainerClassName="gap-4 px-6 pt-6" keyboardShouldPersistTaps="handled">
            <Text ref={heading} variant="heading" {...focusableFromCode} testID={testID ? `${testID}-heading` : undefined}>
              {title}
            </Text>
            {children}
            <Button block variant="secondary" label={closeLabel} onPress={onClose} />
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}
