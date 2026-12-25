// What someone agrees to before they enter a circle (ADR 0013).
//
// DRAFT WORDING, NOT FINAL: the owner hasn't approved it and nobody has reviewed it legally. The
// label on screen stays until both are done.
import { Card, Icon, Text, useTheme } from "@ecorise/ui";
import { View } from "react-native";

/** The API's `consent_version` this text is for. Change them together: nobody may agree to words they weren't shown. */
export const AGREEMENT_VERSION = 1;

const AGREEMENT: readonly { lead?: string; text: string }[] = [
  { text: "Members see your name, even if you're anonymous elsewhere in EcoRise. If you start the circle or become its owner, anyone with the invite code sees it too." },
  { text: "They see how many activities the circle logged, and for a challenge its activity, progress and impact. They are not shown who did what." },
  {
    lead: "This isn't guaranteed secrecy.",
    text: "In a circle of any size, members who compare notes, or one person using extra accounts, can work out what you logged. Anyone can note how the numbers change each day.",
  },
  {
    text: "Someone in two circles with nearly the same people can work out how much one person logged each day. If both circles have a challenge for the same activity, they can also work out that it was that activity, and its impact.",
  },
  { text: "With two people, showing numbers reveals each other's activity." },
  { text: "Only things done after you join, and after counting starts, are added. Offline logs can arrive up to two days after a week or challenge ends." },
  { text: "The owner can rename the circle, remove people and close it. You could become owner if the owner leaves or deletes their account." },
  { text: "Leave any time. What's already counted stays in the totals." },
  {
    text: "If you're removed, the owner keeps your name as it was, and the date, until they lift it, ownership changes, the circle closes or you delete your account. A person who blocks you keeps your name as it was until they unblock you or either account is deleted.",
  },
  { text: "If someone reports you or the circle, EcoRise can see the report and who it concerns." },
  { text: "A circle's name stays after its creator leaves." },
];

export function CircleAgreement() {
  const { colors } = useTheme();
  return (
    <Card testID="circle-agreement">
      <View className="gap-1">
        <Text variant="heading">What you agree to</Text>
        <Text variant="label" tone="warning">
          Draft wording, not final
        </Text>
      </View>
      {AGREEMENT.map(({ lead, text }) => (
        <View key={text} className="flex-row gap-3">
          <Icon name="sprout" color={colors.accent} />
          <Text variant="body" className="min-w-0 flex-1">
            {lead ? <Text variant="body" className="font-semibold">{`${lead} `}</Text> : null}
            {text}
          </Text>
        </View>
      ))}
    </Card>
  );
}
