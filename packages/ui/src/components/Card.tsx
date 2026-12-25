// A layer one step up from the page: white (forest green at night), rounded, with a 1 px hairline
// and a quiet shadow: in light mode those two are what set it apart from the page, so keep both
// (`layerPairs` in tokens.ts). `soft` is a green-washed card for a highlight; `field` sits on the
// soft colour field used for the big moments.
import { View, type ViewProps } from "react-native";
import { useTheme } from "../theme";
import { SoftField } from "./SoftField";

export type CardTone = "default" | "soft" | "field";

export interface CardProps extends ViewProps {
  className?: string;
  tone?: CardTone;
  /** Off for a card that lays out its own edges (e.g. a tinted strip at the top). */
  padded?: boolean;
}

export function Card({ className, tone = "default", padded = true, style, children, ...props }: CardProps) {
  const { shadows } = useTheme();
  const base = `rounded-lg ${padded ? "gap-3 p-5" : "overflow-hidden"} ${className ?? ""}`;
  if (tone === "field") {
    return (
      <SoftField className={base} style={style} {...props}>
        {children}
      </SoftField>
    );
  }
  const surface = tone === "soft" ? "bg-accent-soft" : "border border-border-subtle bg-surface-elevated";
  return (
    <View className={`${surface} ${base}`} style={[tone === "default" ? { boxShadow: shadows.card } : null, style]} {...props}>
      {children}
    </View>
  );
}
