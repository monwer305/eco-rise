// Privacy and settings (from Me): how others see you (the same choice as in onboarding), your
// name, units, time zone, language, notifications, email, and your data (download, delete).
import { Card, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale } from "@ecorise/ui";
import { View } from "react-native";
import { messageFor } from "../src/api/errors";
import { useProfile } from "../src/api/queries";
import { BackButton } from "../src/components/BackButton";
import { OfflineNotice } from "../src/components/OfflineNotice";
import { PanelBoundary } from "../src/components/PanelBoundary";
import { BlockedSection } from "../src/features/BlockedSection";
import { DataSection, NameSection, VisibilitySection } from "../src/features/MeSections";
import { EmailSection, LanguageSection, NotificationsSection, TimeZoneSection, UnitsSection } from "../src/features/SettingsSections";

export default function Settings() {
  const profile = useProfile();

  let body;
  if (profile.isPending) {
    body = (
      <LoadingRegion label="Loading your settings">
        <Card>
          <Skeleton height={typeScale.heading.lineHeight} width="60%" />
          <Skeleton height={typeScale.body.lineHeight * 3} rounded="md" />
        </Card>
        <Card>
          <Skeleton height={typeScale.heading.lineHeight} width="40%" />
          <Skeleton height={48} rounded="md" />
        </Card>
      </LoadingRegion>
    );
  } else if (profile.isError && !profile.data) {
    body = (
      <Notice
        tone="danger"
        title="We couldn't load your settings"
        message={messageFor(profile.error)}
        action={{ label: "Try again", loading: profile.isFetching, onPress: () => void profile.refetch() }}
      />
    );
  } else {
    const data = profile.data;
    body = (
      <>
        <PanelBoundary what="your privacy choice">
          <VisibilitySection profile={data} />
        </PanelBoundary>
        <PanelBoundary what="your name">
          <NameSection profile={data} />
        </PanelBoundary>
        <PanelBoundary what="your units">
          <UnitsSection settings={data.settings} />
        </PanelBoundary>
        <PanelBoundary what="your time zone">
          <TimeZoneSection settings={data.settings} />
        </PanelBoundary>
        <LanguageSection />
        <PanelBoundary what="your notification choices">
          <NotificationsSection settings={data.settings} />
        </PanelBoundary>
        <PanelBoundary what="your email choice">
          <EmailSection settings={data.settings} />
        </PanelBoundary>
      </>
    );
  }

  return (
    <Screen testID="settings">
      <BackButton fallback="/me" />
      <View className="gap-2">
        <Text variant="title">Privacy and settings</Text>
        <Text variant="body" tone="muted">
          Changes save as you make them.
        </Text>
      </View>
      <OfflineNotice />
      {body}
      <PanelBoundary what="the people you blocked">
        <BlockedSection />
      </PanelBoundary>
      <DataSection />
    </Screen>
  );
}
