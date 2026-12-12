"use client";

import { Plus, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { Button } from "@/components/controls/Button";
import {
  type InstrumentMatches,
  LONGEST_QUERY,
  useInstrumentMatches,
} from "@/components/controls/InstrumentSearch";
import { SearchField } from "@/components/controls/SearchField";
import { Refetch } from "@/components/layout/Refetch";
import { NoteChip } from "@/components/status/NoteChip";
import { VenueBadge } from "@/components/status/VenueBadge";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { apiClient } from "@/lib/api-client";
import { addRefusalText } from "@/lib/watchlist";

type AddInstrumentProps = Readonly<{
  /** The list shown; none while the person keeps no list, which the first addition creates. */
  watchlistId: number | null;
  /** The ISINs the list shown follows now. */
  listedIsins: readonly string[];
}>;

// An instrument is added on its primary venue. A refusal because it is listed already means the list
// holds it, so the page is read again as after an addition.
function useAddEntry(watchlistId: number | null) {
  const router = useRouter();
  const [chosen, setChosen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, startAdding] = useTransition();

  function add(isin: string) {
    setChosen(isin);
    setError(null);
    startAdding(async () => {
      const answer = await apiClient
        .POST("/watchlists/entries", {
          body: { isin, watchlist_id: watchlistId },
        })
        .catch(() => null);
      const reason = answer?.error?.detail.reason;
      startAdding(() => {
        if (answer?.response.ok || reason === "instrument_already_listed") {
          router.refresh();
        } else {
          setError(addRefusalText(reason));
        }
      });
    });
  }

  return { add, addingIsin: isAdding ? chosen : null, error };
}

// The matches for a search, each with Add or, when the list shown follows it, "In this list".
function AddResults({
  matches,
  watchlistId,
  listedIsins,
}: AddInstrumentProps & Readonly<{ matches: InstrumentMatches }>) {
  const { add, addingIsin, error } = useAddEntry(watchlistId);
  const { asked, data, isError, isFetching, isPlaceholderData } = matches;
  const note = isError
    ? "Search is unavailable"
    : data?.length === 0 && !isPlaceholderData
      ? `No instrument matches “${asked}”`
      : null;
  if (note) {
    return <p className="px-2 text-cell text-text-muted">{note}</p>;
  }
  return (
    <>
      <Refetch isRefetching={isFetching && isPlaceholderData}>
        <ul aria-label="Matches" className="flex flex-col gap-0.5">
          {data?.map((match) => (
            <li
              key={match.isin}
              className="flex items-center gap-2.5 rounded-[3px] p-2 focus-within:bg-surface-sunken hover:bg-surface-sunken"
            >
              <span className="flex min-w-0 grow flex-col gap-px">
                <span className="truncate text-cell font-medium">
                  {match.display_name}
                </span>
                <span className="font-mono text-caption text-text-subtle">
                  {match.symbol ?? match.isin}
                </span>
              </span>
              <span className="flex gap-1">
                {match.venues.map((venue) => (
                  <VenueBadge key={venue} venue={venue} />
                ))}
              </span>
              <span className="flex w-[88px] justify-end">
                {listedIsins.includes(match.isin) ? (
                  <NoteChip>In this list</NoteChip>
                ) : (
                  <Button
                    type="button"
                    isBusy={addingIsin === match.isin}
                    aria-label={`Add ${match.display_name}`}
                    onClick={() => add(match.isin)}
                    className="h-[26px]"
                  >
                    {addingIsin === match.isin ? null : (
                      <Plus aria-hidden="true" />
                    )}
                    Add
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </Refetch>
      {error ? (
        <p
          role="alert"
          className="flex items-start gap-1.5 px-2 text-header leading-[1.4] font-normal text-flag"
        >
          <TriangleAlert
            aria-hidden="true"
            className="mt-0.5 size-3.5 shrink-0"
          />
          {error}
        </p>
      ) : null}
    </>
  );
}

// Mounted while the popover is open, so each opening starts from an empty search.
function AddSearch(props: AddInstrumentProps) {
  const [query, setQuery] = useState("");
  const matches = useInstrumentMatches(query);
  return (
    <>
      <SearchField
        label="Search instruments to add"
        placeholder="Search name, symbol or ISIN"
        value={query}
        maxLength={LONGEST_QUERY}
        onChange={(event) => setQuery(event.target.value)}
        className="w-full"
      />
      {matches.isAsking ? <AddResults matches={matches} {...props} /> : null}
    </>
  );
}

// Add instrument: a search in a popover under the button, each match added to the list shown.
export function AddInstrumentPopover(props: AddInstrumentProps) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button kind="primary" type="button">
          <Plus aria-hidden="true" />
          Add instrument
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="flex w-[460px] flex-col gap-2 rounded-sm border-border-strong bg-surface-raised p-3 text-text shadow-none"
      >
        <AddSearch {...props} />
      </PopoverContent>
    </Popover>
  );
}
