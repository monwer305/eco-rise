// The parts of Privacy and settings: units, time zone, language, notifications and email. Each
// control saves on its own (optimistic, rolled back if refused) and shows its own error. What
// EcoRise doesn't do yet is said plainly: it's only in English, it sends no notifications yet,
// and days are counted in UTC for now.
import { Button, Card, Checkbox, Notice, SegmentedControl, Text, TextField } from "@ecorise/ui";
import { useMemo, useRef, useState } from "react";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useUpdateSettings, type Settings } from "../api/queries";
import { TIME_ZONES } from "./timeZones";

function SaveProblem({ error }: { error: unknown }) {
  return <Notice tone="danger" message={`We couldn't save that, so it's back as it was. ${messageFor(error)}`} />;
}

export function UnitsSection({ settings }: { settings: Settings }) {
  const update = useUpdateSettings();
  // Set in the press handler itself: two taps in one task both see the same render and
  // mutation state, so only a ref stops the second save (docs/frontend-guidelines.md).
  const sending = useRef<Settings["units"] | null>(null);
  return (
    <Card testID="settings-units">
      <Text variant="heading">Units</Text>
      <Text variant="small" tone="muted">
        For distances, weights and water in your numbers and everyone's: kg and litres, or lb and gallons.
      </Text>
      <SegmentedControl
        accessibilityLabel="Units"
        value={settings.units}
        onChange={(units) => {
          // A double tap (before the change shows) sends one save.
          if (units === settings.units || sending.current === units) return;
          sending.current = units;
          // Only clears this screen's guard (gone with the screen anyway); rollback is in the hook.
          update.mutate(
            { units },
            {
              onSettled: () => {
                if (sending.current === units) sending.current = null;
              },
            },
          );
        }}
        options={[
          { value: "metric", label: "Metric", accessibilityLabel: "Metric (kg, L)" },
          { value: "imperial", label: "Imperial", accessibilityLabel: "Imperial (lb, gal)" },
        ]}
      />
      {update.isError ? <SaveProblem error={update.error} /> : null}
    </Card>
  );
}

/** This device's time zone (IANA), when the platform knows it. */
export function deviceTimeZone(): string | undefined {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return zone ? zone : undefined;
  } catch {
    return undefined;
  }
}

/**
 * Every IANA zone the engine knows, else the list bundled with the app (Hermes on some phones
 * has no Intl.supportedValuesOf), plus UTC, this device's and the saved one.
 */
export function knownTimeZones(extra: (string | undefined)[]): string[] {
  let zones: readonly string[];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    zones = [];
  }
  if (zones.length === 0) zones = TIME_ZONES;
  return [...new Set([...zones, "UTC", ...extra.filter((zone): zone is string => Boolean(zone))])].sort();
}

/** Zones matching the search ("berlin", "new york", "america/"), at most `limit`. */
export function searchTimeZones(zones: readonly string[], query: string, limit = 30): string[] {
  const words = query.toLowerCase().replace(/[_/]+/g, " ").split(/\s+/).filter(Boolean);
  if (words.length === 0) return [];
  return zones.filter((zone) => words.every((word) => zone.toLowerCase().replace(/[_/]+/g, " ").includes(word))).slice(0, limit);
}

function zoneLabel(zone: string): string {
  return zone.replace(/_/g, " ");
}

export function TimeZoneSection({ settings }: { settings: Settings }) {
  const update = useUpdateSettings();
  const device = deviceTimeZone();
  const zones = useMemo(() => knownTimeZones([device, settings.time_zone]), [device, settings.time_zone]);
  const [choosing, setChoosing] = useState(false);
  const [query, setQuery] = useState("");
  const matches = searchTimeZones(zones, query);

  function choose(zone: string) {
    setChoosing(false);
    setQuery("");
    if (zone !== settings.time_zone) update.mutate({ time_zone: zone });
  }

  return (
    <Card testID="settings-time-zone">
      <Text variant="heading">Time zone</Text>
      <Text variant="body" testID="time-zone-current">
        {zoneLabel(settings.time_zone)}
      </Text>
      <Text variant="small" tone="muted">
        Kept for when EcoRise counts your days in your time zone. For now, every day is counted in UTC.
      </Text>
      {device && device !== settings.time_zone ? (
        <Button
          variant="secondary"
          label={`Use this device's: ${zoneLabel(device)}`}
          onPress={() => {
            choose(device);
          }}
        />
      ) : null}
      {choosing ? (
        <View className="gap-2">
          <TextField label="Find a time zone" hint="A city or region, like Berlin or New York." value={query} onChangeText={setQuery} autoCapitalize="none" autoCorrect={false} />
          {query.trim() && matches.length === 0 ? (
            <Text variant="small" tone="muted">
              No time zone matches "{query.trim()}".
            </Text>
          ) : null}
          {matches.map((zone) => (
            <Button
              key={zone}
              variant="quiet"
              label={zoneLabel(zone)}
              onPress={() => {
                choose(zone);
              }}
            />
          ))}
          <Button
            variant="quiet"
            label="Keep it as it is"
            onPress={() => {
              setChoosing(false);
              setQuery("");
            }}
          />
        </View>
      ) : (
        <Button
          variant="quiet"
          label="Choose another time zone"
          onPress={() => {
            setChoosing(true);
          }}
        />
      )}
      {update.isError ? <SaveProblem error={update.error} /> : null}
    </Card>
  );
}

export function LanguageSection() {
  return (
    <Card testID="settings-language">
      <Text variant="heading">Language</Text>
      <Text variant="body">English</Text>
      <Text variant="small" tone="muted">
        EcoRise is only in English for now.
      </Text>
    </Card>
  );
}

type NotificationKey = "cheers" | "milestones" | "weekly_story";
const NOTIFICATIONS: { key: NotificationKey; label: string }[] = [
  { key: "cheers", label: "When people cheer something you did" },
  { key: "milestones", label: "Your own milestones" },
  { key: "weekly_story", label: "The weekly story of what everyone did" },
];

function NotificationToggle({ settings, item }: { settings: Settings; item: (typeof NOTIFICATIONS)[number] }) {
  const update = useUpdateSettings();
  return (
    <View className="gap-1">
      <Checkbox
        label={item.label}
        checked={settings.notifications[item.key]}
        onChange={(checked) => {
          update.mutate({ notifications: { [item.key]: checked } });
        }}
      />
      {update.isError ? <SaveProblem error={update.error} /> : null}
    </View>
  );
}

export function NotificationsSection({ settings }: { settings: Settings }) {
  return (
    <Card testID="settings-notifications">
      <Text variant="heading">Notifications</Text>
      <Text variant="small" tone="muted">
        EcoRise doesn't send notifications yet: they come in a later version. Choose now what you'd like then.
      </Text>
      {NOTIFICATIONS.map((item) => (
        <NotificationToggle key={item.key} settings={settings} item={item} />
      ))}
    </Card>
  );
}

export function EmailSection({ settings }: { settings: Settings }) {
  const update = useUpdateSettings();
  return (
    <Card testID="settings-email">
      <Text variant="heading">Email</Text>
      <Checkbox
        label="Send me occasional EcoRise news by email"
        hint="Off unless you turn it on. Account emails (like password resets) are sent either way."
        checked={settings.notifications.product_email}
        onChange={(checked) => {
          update.mutate({ notifications: { product_email: checked } });
        }}
      />
      {update.isError ? <SaveProblem error={update.error} /> : null}
    </Card>
  );
}
