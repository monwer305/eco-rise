// A layer one step up from the page: rounded, with a quiet shadow (and a hairline in dark mode,
// where shadows barely show). `soft` is a green-washed card for a highlight; `field` sits on the
// soft colour field used for the big moments.
import { View, type ViewProps } from "react-native";
import { useTheme } from "../theme";
import { SoftField } from "./SoftField";

export type CardTone = "default" | "soft" | "field";

export interface CardProps extends ViewProps {
  className?: string;
  tone?: CardTone;
}

export function Card({ className, tone = "default", style, children, ...props }: CardProps) {
  const { scheme, shadows } = useTheme();
  const base = `gap-3 rounded-lg p-5 ${className ?? ""}`;
  if (tone === "field") {
    return (
      <SoftField className={base} style={style} {...props}>
        {children}
      </SoftField>
    );
  }
  const surface = tone === "soft" ? "bg-accent-soft" : `bg-surface-elevated ${scheme === "dark" ? "border border-border-subtle" : ""}`;
  return (
    <View className={`${surface} ${base}`} style={[tone === "default" ? { boxShadow: shadows.card } : null, style]} {...props}>
      {children}
    </View>
  );
}
