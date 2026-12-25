// "New challenge", for the circle's owner.
import { Button, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale } from "@ecorise/ui";
import { router, useLocalSearchParams } from "expo-router";
import { useCircle } from "../../../../src/api/circles";
import { messageFor } from "../../../../src/api/errors";
import { BackButton } from "../../../../src/components/BackButton";
import { OfflineNotice } from "../../../../src/components/OfflineNotice";
import { ChallengeForm } from "../../../../src/features/ChallengeForm";
import { counted, isOver, whenWords } from "../../../../src/features/challengeWords";
import { CircleGone } from "../../../../src/features/CircleGone";

export default function NewChallenge() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const query = useCircle(id);
  const circle = query.data;
  const toCircle = () => {
    router.dismissTo({ pathname: "/circles/[id]", params: { id } });
  };
  const back = <Button variant="secondary" label="See the circle" onPress={toCircle} />;

  let body;
  if (circle === null) {
    body = <CircleGone id={id} />;
  } else if (!circle) {
    body = query.isError ? (
      <Notice
        tone="danger"
        message={`We couldn't load this circle. ${messageFor(query.error)}`}
        action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
      />
    ) : (
      <LoadingRegion label="Loading the circle">
        <Skeleton height={typeScale.subheading.lineHeight * 3} rounded="md" />
      </LoadingRegion>
    );
  } else if (circle.my_role !== "owner") {
    body = (
      <>
        <Notice message="Only the circle's owner can set a challenge." />
        {back}
      </>
    );
  } else if (circle.challenge && !isOver(circle.challenge)) {
    const { activity_title: title, target, activity_noun: noun } = circle.challenge;
    body = (
      <>
        <Notice
          title="There's a challenge already"
          message={`${title}. Our goal: ${counted(target, noun)}. ${whenWords(circle.challenge)} For another one, let it finish, or cancel it under People.`}
        />
        {back}
      </>
    );
  } else {
    const resting = circle.numbers.state === "too_few_members" || circle.numbers.state === "pair_not_agreed";
    body = (
      <>
        {resting ? (
          <Notice
            tone="warning"
            message="Numbers are resting. They need three people, or two who both agree. Until then, nothing you do counts for a challenge."
          />
        ) : null}
        <ChallengeForm circle={circle} onDone={toCircle} />
      </>
    );
  }
  return (
    <Screen testID="challenge-new" edges={["top", "left", "right"]}>
      <BackButton fallback={{ pathname: "/circles/[id]", params: { id } }} />
      <Text variant="title">New challenge</Text>
      <OfflineNotice />
      {body}
    </Screen>
  );
}
