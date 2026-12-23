// Me: who you are here, your part of what everyone does, the cheers you received, the way to
// privacy and settings (and your data), and signing out.
import { Button, Card, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale, sizes } from "@ecorise/ui";
import { router } from "expo-router";
import { useProfile } from "../../src/api/queries";
import { messageFor } from "../../src/api/errors";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { MyImpact } from "../../src/features/MyImpact";
import { CheersReceived } from "../../src/features/CheersReceived";
import { ProfileHeader, SessionSection, VerifyEmailNotice } from "../../src/features/MeSections";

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
        <PanelBoundary what="your cheers">
          <CheersReceived />
        </PanelBoundary>
      </>
    );
  }

  return (
    <Screen testID="me" edges={["top", "left", "right"]}>
      <Text variant="title">Me</Text>
      {body}
      <Card>
        <Text variant="heading">Privacy and settings</Text>
        <Text variant="small" tone="muted">
          How others see you, your name, units, time zone, notifications, and your data.
        </Text>
        <Button
          variant="secondary"
          label="Open privacy and settings"
          onPress={() => {
            router.push("/settings");
          }}
        />
      </Card>
      <SessionSection />
    </Screen>
  );
}
