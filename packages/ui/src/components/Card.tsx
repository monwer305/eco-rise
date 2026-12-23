// A layer one step up from the page: a tonal shift and a hairline, not a heavy shadow.
import { View, type ViewProps } from "react-native";

export interface CardProps extends ViewProps {
  className?: string;
}

export function Card({ className, ...props }: CardProps) {
  return <View className={`gap-3 rounded-md border border-border-subtle bg-surface-elevated p-4 ${className ?? ""}`} {...props} />;
}
