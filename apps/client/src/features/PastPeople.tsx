// A list of people with a date and one thing to undo: removed from a circle, or blocked. Names
// are as they were then; some have none.
import { Button, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { View } from "react-native";
import { messageFor, type AppError } from "../api/errors";
import { SheetStep } from "../components/SheetStep";
import { distinctNames } from "./memberNames";
import { useAction } from "./useAction";

export interface PastPerson {
  id: string;
  name: string | null;
  /** When it happened, an ISO time. */
  at: string;
}

const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long", year: "numeric" });

export interface PastPeopleProps {
  query: Pick<UseQueryResult, "isError" | "error" | "isFetching" | "refetch">;
  people: PastPerson[] | undefined;
  /** "Removed", before the date. */
  what: string;
  empty: string;
  /** The button on each row ("Let them rejoin"). */
  undo: string;
  /** The question asked before it, saying what it means. */
  confirm: (name: string) => string;
  onUndo: (person: PastPerson) => Promise<unknown>;
  /** After any try, whatever came of it. */
  onSettled: () => void;
}

export function PastPeople({ query, people, what, empty, undo, confirm, onUndo, onSettled }: PastPeopleProps) {
  const action = useAction();
  const [asking, setAsking] = useState<string | null>(null);

  const names = distinctNames(people ?? []);

  async function press(person: PastPerson) {
    await action.run(async () => {
      try {
        await onUndo(person);
      } catch (error) {
        // Undone before, here or on another device: that's what was asked for.
        if ((error as AppError).kind !== "not_found") throw error;
      }
    });
    onSettled();
  }

  if (!people) {
    if (query.isError) {
      return (
        <Notice
          tone="danger"
          message={`We couldn't load this list. ${messageFor(query.error)}`}
          action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
        />
      );
    }
    return (
      <LoadingRegion label="Loading the list">
        <Skeleton height={typeScale.body.lineHeight * 3} rounded="md" />
      </LoadingRegion>
    );
  }
  return (
    <>
      {people.length === 0 ? <Text variant="body">{empty}</Text> : null}
      {people.map((person, index) => {
        const name = names[index] ?? "A member";
        const since = `${what} ${day.format(new Date(person.at))}`;
        if (asking === person.id) {
          return (
            <View key={person.id} testID="past-person">
              <SheetStep focus>
                <Text variant="body">{confirm(name)}</Text>
                <View className="flex-row flex-wrap gap-2">
                  <Button label={undo} loading={action.busy} onPress={() => void press(person)} />
                  <Button
                    variant="quiet"
                    label="Cancel"
                    disabled={action.busy}
                    onPress={() => {
                      setAsking(null);
                    }}
                  />
                </View>
              </SheetStep>
            </View>
          );
        }
        return (
          <View key={person.id} testID="past-person" className="flex-row flex-wrap items-center gap-2">
            <View className="min-w-0 flex-1 gap-1">
              <Text variant="body">{name}</Text>
              <Text variant="small" tone="muted">
                {since}
              </Text>
            </View>
            <Button
              variant="secondary"
              label={undo}
              accessibilityLabel={`${undo}: ${name}, ${since}`}
              disabled={action.busy}
              onPress={() => {
                setAsking(person.id);
              }}
            />
          </View>
        );
      })}
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
    </>
  );
}
