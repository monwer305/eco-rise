// "Members will see you as Ada", or the field to add a name in place (useCircleName.ts). `owner`:
// for someone starting a circle, whose name also shows to whoever has the invite code.
import { Text, TextField, type TextFieldRef } from "@ecorise/ui";
import { useEffect, useRef } from "react";
import type { useCircleName } from "./useCircleName";

const OWNER = " Anyone with the invite code sees your name too.";

export function CircleNameField({ me, busy, owner = false }: { me: ReturnType<typeof useCircleName>; busy: boolean; owner?: boolean }) {
  const field = useRef<TextFieldRef>(null);
  useEffect(() => {
    if (me.problem && !busy) field.current?.focus();
  }, [me.problem, busy]);
  if (!me.needed) return me.savedName ? <Text variant="body">{`Members will see you as ${me.savedName}.${owner ? OWNER : ""}`}</Text> : null;
  return (
    <TextField
      ref={field}
      label="Your name"
      hint={`Members of the circle see it.${owner ? OWNER : ""} It's also saved in Me.${me.isPublic ? " Your profile is public, so everyone on EcoRise will see this name too." : ""}`}
      value={me.name}
      onChangeText={me.change}
      error={me.problem}
      editable={!busy}
      required
      autoComplete="name"
      maxLength={120}
    />
  );
}
