// A sheet from the bottom of the screen (a centred panel on wide screens) for a short
// explanation. A real modal: focus moves into it and stays there (react-native-web traps it),
// Escape and the system back gesture close it, and it slides in unless the system asks for
// less motion. The page behind is dimmed, not hidden.
import type { ReactNode } from "react";
import { Modal, Pressable, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useReducedMotion } from "../motion";
import { useTheme } from "../theme";
import { sizes } from "../tokens";
import { Button } from "./Button";
import { Text } from "./Text";

export interface SheetProps {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  testID?: string;
}

export function Sheet({ visible, title, onClose, children, testID }: SheetProps) {
  const reduced = useReducedMotion();
  const { shadows } = useTheme();
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const wide = width >= sizes.wide;
  return (
    <Modal visible={visible} transparent animationType={reduced ? "none" : wide ? "fade" : "slide"} onRequestClose={onClose}>
      <View className={`flex-1 ${wide ? "items-center justify-center" : "justify-end"}`}>
        <Pressable
          accessibilityLabel="Close"
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          tabIndex={-1}
          onPress={onClose}
          className="absolute inset-0 bg-shadow/40"
        />
        <View
          testID={testID}
          accessibilityViewIsModal
          role="dialog"
          aria-modal
          aria-label={title}
          style={[{ boxShadow: shadows.raised, paddingBottom: Math.max(insets.bottom, 16) }]}
          className={`w-full max-w-content gap-4 bg-surface-elevated px-6 pt-6 ${wide ? "rounded-xl" : "rounded-t-xl"}`}
        >
          <Text variant="heading">{title}</Text>
          {children}
          <Button block variant="secondary" label="Close" onPress={onClose} />
        </View>
      </View>
    </Modal>
  );
}
