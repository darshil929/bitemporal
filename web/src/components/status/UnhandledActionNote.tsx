import { Tooltip } from "@/components/layout/Tooltip";
import { NoteChip } from "@/components/status/NoteChip";
import { formatDate } from "@/lib/format";

type UnhandledAction = Readonly<{ purpose: string; ex_date: string }>;

type UnhandledActionNoteProps = Readonly<{
  actions: readonly UnhandledAction[];
}>;

// A return that runs through a corporate action no factor adjusts reads the move as traded; the
// venue's text and ex-date sit in the tooltip.
export function UnhandledActionNote({ actions }: UnhandledActionNoteProps) {
  if (actions.length === 0) {
    return null;
  }
  const listed = actions
    .map((action) => `${action.purpose}, ${formatDate(action.ex_date)}`)
    .join("; ");
  return (
    <Tooltip text={`Not adjusted for in the prices: ${listed}.`}>
      <span tabIndex={0} className="inline-flex">
        <NoteChip tone="flag">Unhandled action in range</NoteChip>
      </span>
    </Tooltip>
  );
}
