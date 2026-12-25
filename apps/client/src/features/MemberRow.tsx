// Someone in a circle: a name and nothing else about them, never a number.
import { Text } from "@ecorise/ui";
import { View } from "react-native";
import type { Member } from "../api/circles";

/** Someone without a name, or whose name I don't see. */
export const nameOf = (member: Member) => member.name ?? "A member";

export function MemberRow({ member }: { member: Member }) {
  const notes = [...(member.is_me ? ["You"] : []), ...(member.role === "owner" ? ["Owner"] : [])].join(" · ");
  return (
    <View testID="member-row" className="min-h-touch gap-1 py-2">
      <Text variant="body">{nameOf(member)}</Text>
      {notes ? (
        <Text variant="small" tone="muted">
          {notes}
        </Text>
      ) : null}
    </View>
  );
}
