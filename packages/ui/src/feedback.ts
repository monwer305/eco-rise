// How a control answers a person: it shrinks a little while pressed, and with a mouse or pen over it
// may rise, or move its icon. Only transforms move; `hovered` is for colours, which switch at once
// (a fill fading under its label would pass through colours nobody checked). Fingers never hover,
// and nothing depends on it. With "reduce motion" nothing moves; colours still answer.
//
// Put `hoverProps` on a wrapper that stays still, not on the part that moves: a button that rises
// away from a pointer at its edge would otherwise flicker.
import { useEffect, useRef, useState, type ComponentProps } from "react";
import { Animated, Easing, type PointerEvent } from "react-native";
import { useReducedMotion } from "./motion";
import { motion } from "./tokens";

type Moving = ComponentProps<typeof Animated.View>["style"];

export type IconMove = "across" | "down" | "grows" | "turns" | "tips";

export interface Feedback {
  /** A pointer is over it (never a finger): for colours. */
  hovered: boolean;
  hoverProps: { onPointerEnter: (event: PointerEvent) => void; onPointerLeave: () => void };
  pressProps: { onPressIn: () => void; onPressOut: () => void };
  /** For the part that moves: the press, and the lift. */
  style: Moving;
  /** For a badge, a tab's icon and a chevron inside it. */
  badgeStyle: Moving;
  iconStyle: Moving;
  chevronStyle: Moving;
  /** For a tile's icon: a few px across or down, a little larger, or a slight turn. */
  iconMoves: Record<IconMove, Moving>;
}

/** 0 to 1 while `on`, and back. Nothing runs until it first changes. */
function useProgress(on: boolean, duration: number): Animated.Value {
  const [value] = useState(() => new Animated.Value(on ? 1 : 0));
  const last = useRef(on);
  useEffect(() => {
    if (last.current === on) return;
    last.current = on;
    Animated.timing(value, { toValue: on ? 1 : 0, duration, easing: Easing.bezier(...motion.easeOut), useNativeDriver: true }).start();
  }, [value, on, duration]);
  return value;
}

export function useFeedback({ press = motion.pressScale, lift = 0, enabled = true, focused = false }: { press?: number; lift?: number; enabled?: boolean; /** The keyboard is on it: it moves as under a pointer. */ focused?: boolean } = {}): Feedback {
  const reduced = useReducedMotion();
  const [over, setOver] = useState(false);
  const [held, setHeld] = useState(false);
  const hovered = over && enabled;
  // A button that turns itself off while pressed ("Log in", now busy) comes back to full size.
  const pressing = useProgress(held && enabled, motion.duration.fast);
  const hovering = useProgress(hovered || (focused && enabled), motion.duration.hover);
  const between = (value: Animated.Value, from: number, to: number) => value.interpolate({ inputRange: [0, 1], outputRange: [from, to] });
  const moves = reduced ? undefined : true;
  const turning = (degrees: number) => moves && { transform: [{ rotate: hovering.interpolate({ inputRange: [0, 1], outputRange: ["0deg", `${String(degrees)}deg`] }) }] };
  const iconStyle = moves && { transform: [{ scale: between(hovering, 1, motion.hover.icon) }] };
  return {
    hovered,
    hoverProps: {
      onPointerEnter: (event) => {
        if (event.nativeEvent.pointerType !== "touch") setOver(true);
      },
      onPointerLeave: () => {
        setOver(false);
      },
    },
    pressProps: {
      onPressIn: () => {
        setHeld(true);
      },
      onPressOut: () => {
        setHeld(false);
      },
    },
    style: moves && { transform: [{ translateY: between(hovering, 0, -lift) }, { scale: between(pressing, 1, press) }] },
    badgeStyle: moves && { transform: [{ scale: between(hovering, 1, motion.hover.badge) }] },
    iconStyle,
    chevronStyle: moves && { transform: [{ translateX: between(hovering, 0, motion.hover.chevron) }] },
    iconMoves: {
      across: moves && { transform: [{ translateX: between(hovering, 0, motion.hover.across) }] },
      down: moves && { transform: [{ translateY: between(hovering, 0, motion.hover.down) }] },
      grows: iconStyle,
      turns: turning(motion.turn.turns),
      tips: turning(motion.turn.tips),
    },
  };
}
