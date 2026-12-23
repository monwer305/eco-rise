// Me: who you are here and how others see you, your part of what everyone does, your data,
// and signing out.
import { Card, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale, sizes } from "@ecorise/ui";
import { useProfile } from "../../src/api/queries";
import { messageFor } from "../../src/api/errors";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { MyImpact } from "../../src/features/MyImpact";
import { DataSection, NameSection, ProfileHeader, SessionSection, VerifyEmailNotice, VisibilitySection } from "../../src/features/MeSections";

export default function Me() {
  const profile = useProfile();

  let body;
  if (profile.isPending) {
    body = (
      <LoadingRegion label="Loading your profile">
        <Skeleton height={sizes.avatarLarge} width={sizes.avatarLarge} rounded="full" />
        <Skeleton height={typeScale.heading.lineHeight} width="50%" />
        <Card>
          <Skeleton height={typeScale.heading.lineHeight} width="60%" />
          <Skeleton height={typeScale.body.lineHeight * 3} rounded="md" />
        </Card>
      </LoadingRegion>
    );
  } else if (profile.isError && !profile.data) {
    body = (
      <Notice
        tone="danger"
        title="We couldn't load your profile"
        message={messageFor(profile.error)}
        action={{
          label: "Try again",
          loading: profile.isFetching,
          onPress: () => {
            void profile.refetch();
          },
        }}
      />
    );
  } else {
    const data = profile.data;
    body = (
      <>
        <ProfileHeader profile={data} />
        <VerifyEmailNotice profile={data} />
        <PanelBoundary what="your impact">
          <MyImpact units={data.settings.units} />
        </PanelBoundary>
        <PanelBoundary what="your privacy choice">
          <VisibilitySection profile={data} />
        </PanelBoundary>
        <PanelBoundary what="your name">
          <NameSection profile={data} />
        </PanelBoundary>
      </>
    );
  }

  return (
    <Screen testID="me" edges={["top", "left", "right"]}>
      <Text variant="title">Me</Text>
      {body}
      <DataSection />
      <SessionSection />
    </Screen>
  );
}
