// Who is in a circle, by name, and staying safe there. Reporting the circle doesn't need the list:
// it stays when names, or everyone, can't be loaded.
import { Button, Card, LoadingRegion, Notice, Screen, Sheet, Skeleton, Text, typeScale } from "@ecorise/ui";
import { useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import { useCircle, useCircles, useMembers, type Member } from "../../../../src/api/circles";
import { messageFor } from "../../../../src/api/errors";
import { BackButton } from "../../../../src/components/BackButton";
import { OfflineNotice } from "../../../../src/components/OfflineNotice";
import { useSheet } from "../../../../src/components/useSheet";
import { CancelChallenge } from "../../../../src/features/CancelChallenge";
import type { Challenge } from "../../../../src/features/challengeWords";
import { CircleGone } from "../../../../src/features/CircleGone";
import { LeaveSheet } from "../../../../src/features/LeaveSheet";
import { MemberRow } from "../../../../src/features/MemberRow";
import { distinctNames } from "../../../../src/features/memberNames";
import { MemberSheet } from "../../../../src/features/MemberSheet";
import { OwnerCard } from "../../../../src/features/OwnerCard";
import { ReportForm } from "../../../../src/features/ReportForm";

export default function CirclePeople() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const members = useMembers(id);
  const one = useCircle(id);
  const listed = useCircles().data?.find((circle) => circle.id === id);
  const circle = one.data ?? listed;
  const sheet = useSheet<"report" | "leave" | { member: Member; name: string }>();
  // As it was when asked: a refusal's message stays until closed, though the challenge (or owning the circle) is gone.
  const cancelling = useSheet<Challenge>();
  const people = members.data;
  const names = distinctNames(people ?? []);
  const retry = { label: "Try again", loading: members.isFetching, onPress: () => void members.refetch() };

  const again = one.isError ? { label: "Try again", loading: one.isFetching, onPress: () => void one.refetch() } : undefined;

  if (people === null || one.data === null) {
    return (
      <Screen testID="circle-people" edges={["top", "left", "right"]}>
        <BackButton fallback="/circles" />
        <CircleGone id={id} />
      </Screen>
    );
  }
  return (
    <Screen testID="circle-people" edges={["top", "left", "right"]}>
      <BackButton fallback={{ pathname: "/circles/[id]", params: { id } }} />
      <View className="gap-2">
        <Text variant="title">People</Text>
        {circle ? (
          <Text variant="body" tone="muted">
            {circle.name}
          </Text>
        ) : null}
      </View>
      <OfflineNotice />
      {members.isError ? (
        <Notice tone={people ? "warning" : "danger"} message={`We couldn't ${people ? "refresh" : "load"} who's here. ${messageFor(members.error)}`} action={retry} />
      ) : null}
      {people?.every((member) => member.name === null) ? <Notice message="Names can't be loaded just now." action={retry} /> : null}
      {people ? (
        <Card>
          <View>
            {people.map((member, index) => {
              const name = names[index] ?? "A member";
              return (
                <MemberRow
                  key={member.id}
                  member={member}
                  name={name}
                  onPress={() => {
                    sheet.show({ member, name });
                  }}
                />
              );
            })}
          </View>
        </Card>
      ) : members.isError ? null : (
        <LoadingRegion label="Loading who's here">
          <Skeleton height={typeScale.body.lineHeight * 8} rounded="md" />
        </LoadingRegion>
      )}
      {circle?.my_role === "owner" ? <OwnerCard circle={circle} challenge={one.data?.challenge} retry={again} members={people} onCancel={cancelling.show} /> : null}
      <Card>
        <Text variant="heading">If something's wrong</Text>
        <Button
          variant="secondary"
          label="Report this circle"
          onPress={() => {
            sheet.show("report");
          }}
        />
      </Card>
      {circle ? (
        <Button
          variant="quiet"
          label="Leave this circle"
          onPress={() => {
            sheet.show("leave");
          }}
        />
      ) : null}
      {cancelling.open ? <CancelChallenge circleId={id} challenge={cancelling.open} onClose={cancelling.close} /> : null}
      {sheet.open === "report" ? (
        <Sheet visible title="Report this circle" onClose={sheet.close} testID="report-sheet">
          <ReportForm circleId={id} />
        </Sheet>
      ) : sheet.open === "leave" ? (
        circle ? <LeaveSheet circle={circle} members={people} onClose={sheet.close} /> : null
      ) : sheet.open ? (
        <MemberSheet circleId={id} {...sheet.open} owner={circle?.my_role === "owner"} onClose={sheet.close} />
      ) : null}
    </Screen>
  );
}
