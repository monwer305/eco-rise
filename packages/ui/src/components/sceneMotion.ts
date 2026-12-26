// What moves in the meadow scene besides sprouts growing in: plants lean away from a pointer or a
// finger. It only watches touches, never claims them,
// so scrolling always wins. Nothing here runs with "reduce motion" or while the screen is hidden.
import { useEffect, useMemo, useState } from "react";
import { Animated, Easing, Platform, type GestureResponderEvent, type PointerEvent } from "react-native";
import { meadowScene, motion } from "../tokens";

const { reach, degrees, near, back } = meadowScene.lean;
const easeOut = Easing.bezier(...motion.easeOut);

interface Plant {
  /** Its middle: across as a share of the scene's width, down in px. */
  x: number;
  y: number;
  /** In units of `degrees`, -1 to 1. */
  lean: Animated.Value;
  target: number;
}

/** How far a plant `dx`, `dy` px from the pointer leans away from it, -1 to 1. */
export function leanAway(dx: number, dy: number): number {
  const distance = Math.hypot(dx, dy);
  return distance >= reach ? 0 : (dx < 0 ? -1 : 1) * (1 - distance / reach) ** 0.6;
}

/** Which plants lean, and how far. Only the ones that change are animated, once a frame at most. */
export class LeanField {
  private width = 0;
  private readonly plants = new Map<string, Plant>();
  private pointer = { x: 0, y: 0 };
  private frame: number | null = null;

  /** The lean of the plant `key`, whose middle is at `x` (a share) and `y` (px). */
  plant(key: string, x: number, y: number): Animated.Value {
    const plant = this.plants.get(key) ?? { x, y, lean: new Animated.Value(0), target: 0 };
    this.plants.set(key, Object.assign(plant, { x, y }));
    return plant.lean;
  }

  /** The scene's width, in px. */
  resize(width: number) {
    this.width = width;
  }

  point(x: number, y: number) {
    this.pointer = { x, y };
    this.frame ??= requestAnimationFrame(() => {
      this.frame = null;
      this.each((plant) => leanAway(plant.x * this.width - this.pointer.x, plant.y - this.pointer.y));
    });
  }

  leave() {
    this.cancel();
    this.each(() => 0);
  }

  /** Upright at once: the screen went away. */
  rest() {
    this.cancel();
    for (const plant of this.plants.values()) {
      plant.target = 0;
      plant.lean.stopAnimation();
      plant.lean.setValue(0);
    }
  }

  private cancel() {
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
  }

  private each(lean: (plant: Plant) => number) {
    for (const plant of this.plants.values()) {
      const target = lean(plant);
      // Upright and staying so, or a change too small to see.
      if (target === plant.target || (target !== 0 && Math.abs(target - plant.target) < 0.05)) continue;
      plant.target = target;
      Animated.timing(plant.lean, { toValue: target, duration: target === 0 ? back : near, easing: easeOut, useNativeDriver: true }).start();
    }
  }
}

export const leanStyle = (lean: Animated.Value) => ({ rotate: lean.interpolate({ inputRange: [-1, 1], outputRange: [`${String(-degrees)}deg`, `${String(degrees)}deg`] }) });

/** For the scene's box. Mouse and pen everywhere; fingers by pointer events on web, by plain touches on iOS and Android. */
function handlersFor(field: LeanField) {
  const web = Platform.OS === "web";
  const leave = () => {
    field.leave();
  };
  const move = ({ nativeEvent }: PointerEvent) => {
    if (web || nativeEvent.pointerType !== "touch") field.point(nativeEvent.offsetX, nativeEvent.offsetY);
  };
  const lift = ({ nativeEvent }: PointerEvent) => {
    if (nativeEvent.pointerType !== "mouse") field.leave();
  };
  // Once a finger scrolls, the page takes over and sends "cancel".
  const pointer = { onPointerMove: move, onPointerDown: move, onPointerUp: lift, onPointerCancel: leave, onPointerLeave: leave };
  if (web) return pointer;
  const touch = ({ nativeEvent }: GestureResponderEvent) => {
    field.point(nativeEvent.locationX, nativeEvent.locationY);
  };
  return { ...pointer, onTouchStart: touch, onTouchMove: touch, onTouchEnd: leave, onTouchCancel: leave };
}

/** `moving`: on screen, and motion is welcome. */
export function useSceneMotion(moving: boolean) {
  const [field] = useState(() => new LeanField());
  useEffect(() => {
    if (!moving) return undefined;
    return () => {
      field.rest();
    };
  }, [field, moving]);
  return useMemo(() => ({ field, handlers: moving ? handlersFor(field) : undefined }), [field, moving]);
}

export type SceneMotion = ReturnType<typeof useSceneMotion>;
