"use client";

import { ChevronDown } from "lucide-react";
import { useRouter } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useContext,
  useState,
  useTransition,
} from "react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuNote,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/controls/DropdownMenu";
import { FormAlert } from "@/components/layout/FormAlert";
import { apiClient } from "@/lib/api-client";

const VENUE_NOTE = "Close, change and the alert read from the selected venue.";
const CHANGE_FAILED = "The venue could not be changed. Try again.";

// The entry whose venue menu is open, shared by a table's rows so a row's other controls can open it.
const OpenVenueMenu = createContext<
  [number | null, (entryId: number | null) => void] | null
>(null);

export function VenueMenus({ children }: Readonly<{ children: ReactNode }>) {
  const openFor = useState<number | null>(null);
  return <OpenVenueMenu value={openFor}>{children}</OpenVenueMenu>;
}

/** Opens the venue menu of an entry inside the same `VenueMenus`. */
export function useOpenVenueMenu(): (entryId: number) => void {
  const shared = useContext(OpenVenueMenu);
  return (entryId) => shared?.[1](entryId);
}

type VenueChipProps = Readonly<{
  entryId: number;
  venue: string;
  /** Open exchanges for the instrument; more than one enables venue switching. */
  venues: readonly string[];
  primaryVenue: string | null;
}>;

// The entry follows the chosen venue from now on; the API ends the entry and opens another carrying
// its alert, so the page is read again.
function VenueMenu({ entryId, venue, venues, primaryVenue }: VenueChipProps) {
  const router = useRouter();
  const shared = useContext(OpenVenueMenu);
  const [isOpenHere, setOpenHere] = useState(false);
  const isOpen = shared ? shared[0] === entryId : isOpenHere;
  const setOpen = (open: boolean) =>
    shared ? shared[1](open ? entryId : null) : setOpenHere(open);
  const [error, setError] = useState<string | null>(null);
  const [isChanging, startChanging] = useTransition();
  const choices = [...venues].sort(
    (a, b) => Number(b === primaryVenue) - Number(a === primaryVenue),
  );

  function choose(chosen: string) {
    setError(null);
    if (chosen === venue) {
      setOpen(false);
      return;
    }
    startChanging(async () => {
      const answer = await apiClient
        .PATCH("/watchlists/entries/{entry_id}", {
          params: { path: { entry_id: entryId } },
          body: { venue: chosen },
        })
        .catch(() => null);
      startChanging(() => {
        if (answer?.response.ok) {
          setOpen(false);
          router.refresh();
        } else {
          setError(CHANGE_FAILED);
        }
      });
    });
  }

  return (
    <DropdownMenu open={isOpen} onOpenChange={setOpen}>
      <DropdownMenuTrigger className="inline-flex h-6 items-center gap-[5px] rounded-sm border border-border bg-surface-raised pr-1.5 pl-2 text-header font-normal text-text outline-none focus-visible:border-accent data-[state=open]:border-accent">
        <span className="font-mono">{venue}</span>
        {venue === primaryVenue ? (
          <span
            aria-label="Primary venue"
            className="size-1.5 rounded-full bg-text"
          />
        ) : null}
        <ChevronDown aria-hidden="true" className="size-3 text-text-subtle" />
      </DropdownMenuTrigger>
      <DropdownMenuContent
        aria-busy={isChanging}
        className="w-60 min-w-60 gap-0.5"
      >
        <DropdownMenuRadioGroup value={venue} onValueChange={choose}>
          {choices.map((choice) => (
            <DropdownMenuRadioItem
              key={choice}
              value={choice}
              disabled={isChanging}
              onSelect={(event) => event.preventDefault()}
              className="h-8 text-header"
            >
              <span className="mr-2 inline-block w-8 font-mono">{choice}</span>
              {choice === primaryVenue ? (
                <span className="text-text-subtle">
                  Primary, larger turnover
                </span>
              ) : null}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {error ? <FormAlert className="px-2 pt-1">{error}</FormAlert> : null}
        <DropdownMenuNote>{VENUE_NOTE}</DropdownMenuNote>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// Dual-listed entries open a choice of venue, the primary marked with a dot; single-listed entries
// read "<venue> only" without a selector, and superseded entries show the venue in plain text.
export function VenueChip(props: VenueChipProps) {
  const { venue, venues } = props;
  if (venues.length === 1) {
    return (
      <span className="inline-flex items-center gap-[5px] text-header font-normal text-text-muted">
        <span className="font-mono">{venue}</span>
        <span className="text-text-subtle">only</span>
      </span>
    );
  }
  if (venues.length === 0) {
    return (
      <span className="font-mono text-header font-normal text-text-muted">
        {venue}
      </span>
    );
  }
  return <VenueMenu {...props} />;
}
