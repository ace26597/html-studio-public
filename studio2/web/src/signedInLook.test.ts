import { describe, expect, it, vi } from "vitest";
import projectSource from "./Project.tsx?raw";
import { SIGNED_IN_LABEL, offersSignedIn, signedInEntries, signedInLooks } from "./signedInLook";

const ALONE = { shared: false };
const SHARED_ME = { shared: true, person: true };
const SHARED_NOBODY = { shared: true, person: false };

describe("Let the agent use my sign-in", () => {
  it("follows the server's value and defaults off for a brought-in folder", () => {
    expect(signedInLooks({ signed_in_looks: true }, ALONE)).toBe(true);
    expect(signedInLooks({ signed_in_looks: false }, ALONE)).toBe(false);
    expect(signedInLooks({}, ALONE)).toBe(true);
    expect(signedInLooks({ attach: { mode: "copy" } as never }, ALONE)).toBe(false);
    expect(signedInLooks(null, ALONE)).toBe(false);
  });

  it("says what it means, is a tick, and switches the other way", () => {
    const onChange = vi.fn();
    const [section, tick] = signedInEntries({ signed_in_looks: true }, ALONE, onChange);
    expect(section).toMatchObject({ type: "section" });
    expect("note" in section && section.note).toContain("click and type in the app as you");
    expect(tick).toMatchObject({ label: SIGNED_IN_LABEL, checked: true, toggle: true, disabled: false });
    if ("onSelect" in tick) tick.onSelect();
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it("on a shared studio is each person's own, and offered only to a person the gate signed in", () => {
    expect(offersSignedIn(ALONE)).toBe(true);
    expect(offersSignedIn(SHARED_ME)).toBe(true);
    expect(offersSignedIn(SHARED_NOBODY)).toBe(false);
    expect(offersSignedIn({ shared: true })).toBe(false); // an older server never says: not offered
    expect(signedInEntries({ signed_in_looks: true }, SHARED_NOBODY, () => {})).toEqual([]);
    const onChange = vi.fn();
    const [section, tick] = signedInEntries({ signed_in_looks: false }, SHARED_ME, onChange);
    expect("note" in section && section.note).toContain("in requests you start");
    expect("note" in section && section.note).toContain("which everyone in the project can read");
    expect(tick).toMatchObject({ checked: false, disabled: false });
    if ("onSelect" in tick) tick.onSelect();
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("on a shared studio is on only when the server's answer to this person says so", () => {
    expect(signedInLooks({ signed_in_looks: true }, SHARED_ME)).toBe(true);
    expect(signedInLooks({ signed_in_looks: false }, SHARED_ME)).toBe(false);
    expect(signedInLooks({}, SHARED_ME)).toBe(false); // no default-on for a person's own setting
    expect(signedInLooks({ signed_in_looks: true }, SHARED_NOBODY)).toBe(false);
  });

  it("is in both of the project's menus", () => {
    expect(projectSource.match(/\.\.\.signedInEntries\(project, health, setSignedInLooks\)/g)?.length).toBe(2);
  });
});
