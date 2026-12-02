// The project's menu → "Let the agent use my sign-in" (CONTRACT.md, "Seeing an app signed in as
// the person", and "On a shared studio: each person's own"). The same entries in both of the
// project's menus.

import type { Health, Project } from "./types";
import type { MenuEntry } from "./ui";

/** The server names the option with these same words when it tells the agent why it was not used. */
export const SIGNED_IN_LABEL = "Let the agent use my sign-in";

type Studio = Pick<Health, "shared" | "person">;

/** Whether the option is offered: always on a studio that is not shared; on a shared one only to a
 * person the studio's gate signed in (`health.person`), since it is each person's own. */
export function offersSignedIn(health: Studio): boolean {
  return health.shared !== true || health.person === true;
}

/** What the tick shows: the server's effective value. On a shared studio it is the asking person's
 * own and off unless the server's answer to them says on (an older server, or another person's value,
 * never turns it on). */
export function signedInLooks(project: Pick<Project, "signed_in_looks" | "attach"> | null, health: Studio): boolean {
  if (!project || !offersSignedIn(health)) return false;
  if (health.shared === true) return project.signed_in_looks === true;
  return typeof project.signed_in_looks === "boolean" ? project.signed_in_looks : !project.attach;
}

/** A short section that says what it means (it wraps; a row's hint does not), then the tick. Nothing
 * on a shared studio for a request without a person. */
export function signedInEntries(
  project: Pick<Project, "signed_in_looks" | "attach"> | null,
  health: Studio,
  onChange: (on: boolean) => void,
): MenuEntry[] {
  if (!offersSignedIn(health)) return [];
  const on = signedInLooks(project, health);
  return [
    {
      type: "section",
      label: "This app's sign-in",
      note:
        health.shared === true
          ? "The agent sees this app signed in as you, in requests you start, and can click and type in it as you. What it sees appears in this project's chat, which everyone in the project can read."
          : "When ticked, the agent sees this app signed in as you in this browser: it can then click and type in the app as you.",
    },
    {
      label: SIGNED_IN_LABEL,
      checked: on,
      toggle: true,
      disabled: !project,
      onSelect: () => onChange(!on),
    },
  ];
}
