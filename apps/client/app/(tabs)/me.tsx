// Me: who you are here, your part of what everyone does, the cheers you received, the way to
// privacy and settings (and your data), and signing out.
import { Band, Button, Card, LoadingRegion, MeadowGround, meadowScene, Notice, Screen, Skeleton, Text, typeScale, sizes } from "@ecorise/ui";
import { useWindowDimensions, View } from "react-native";
import { router } from "expo-router";
import { useProfile } from "../../src/api/queries";
import { messageFor } from "../../src/api/errors";
import { useScreenActive } from "../../src/components/useScreenActive";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { MyImpact } from "../../src/features/MyImpact";
import { CheersReceived } from "../../src/features/CheersReceived";
import { ProfileHeader, SessionSection, VerifyEmailNotice } from "../../src/features/MeSections";

export default function Me() {
  const profile = useProfile();
  const active = useScreenActive();
  const wide = useWindowDimensions().width >= sizes.wide;

  let body;
  if (profile.isPending) {
    body = (
      <LoadingRegion label="Loading your profile">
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

  const settings = (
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
  );

  return (
    <Screen testID="me" edges={wide ? ["top", "left", "right"] : ["left", "right"]} width="page">
      {/* The hero band: you, as others see you, on a meadow that counts nothing. */}
      <Band testID="me-band" sky foot={<MeadowGround me wide={wide} active={active} testID="me-meadow" />}>
        <Text variant="title" tone="onBand">
          Me
        </Text>
        {profile.data ? (
          // Wide: clear of the moon or sun beside it.
          <View style={{ marginRight: wide ? 2 * meadowScene.wide.sky.size : 0 }}>
            <ProfileHeader profile={profile.data} />
          </View>
        ) : profile.isPending ? (
          <View className="flex-row items-center gap-4">
            <Skeleton height={sizes.avatarLarge} width={sizes.avatarLarge} rounded="full" />
            <Skeleton height={typeScale.heading.lineHeight} width="50%" />
          </View>
        ) : null}
      </Band>
      {/* Wide screens: you and your part on the left, settings and signing out on the right. */}
      <View className={wide ? "flex-row items-start gap-8" : "gap-6"}>
        <View className={`gap-6 ${wide ? "min-w-0 flex-1" : ""}`}>{body}</View>
        <View className={`gap-6 ${wide ? "min-w-0 flex-1" : ""}`}>
          {settings}
          <SessionSection />
        </View>
      </View>
    </Screen>
  );
}
