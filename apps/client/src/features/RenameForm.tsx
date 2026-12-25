// The owner gives the circle another name.
import { Button, Notice, TextField } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Circle } from "../api/circles";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import { useAction } from "./useAction";
import { CIRCLE_NAME_MAX, checkCircleName } from "./validation";

export function RenameForm({ circle, onDone }: { circle: Circle; onDone: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const [name, setName] = useState(circle.name);
  const [wrong, setWrong] = useState<string | undefined>();

  async function save() {
    const problem = checkCircleName(name);
    setWrong(problem);
    if (problem) return;
    const worked = await action.run(
      () => unwrap(api.PATCH("/v1/circles/{circle_id}", { params: { path: { circle_id: circle.id } }, body: { name: name.trim() } })),
      (error) => error.fields.name,
    );
    if (!worked) return;
    void client.invalidateQueries({ queryKey: ["circles"] });
    onDone();
  }

  return (
    <>
      <TextField
        label="Circle name"
        hint={`Everyone in the circle sees it, and so does anyone with an invite code. Up to ${String(CIRCLE_NAME_MAX)} characters.`}
        value={name}
        onChangeText={(next) => {
          setName(next);
          setWrong(undefined);
        }}
        error={wrong}
        editable={!action.busy}
        maxLength={120}
        returnKeyType="done"
        onSubmitEditing={() => void save()}
      />
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
      <Button block label="Save name" disabled={name.trim() === circle.name} loading={action.busy} onPress={() => void save()} />
    </>
  );
}
