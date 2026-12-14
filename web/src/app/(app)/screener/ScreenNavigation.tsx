"use client";

import {
  createContext,
  type MouseEvent,
  type ReactNode,
  useContext,
  useState,
} from "react";

import { Refetch } from "@/components/layout/Refetch";

type Awaiting = Readonly<{
  expect: (href: string) => void;
  isAwaiting: boolean;
}>;

const ScreenAwaiting = createContext<Awaiting>({
  expect: () => {},
  isAwaiting: false,
});

/** Marks the results as awaiting the screen an address opens, where it is another screen. */
export function useScreenNavigation(): (href: string) => void {
  return useContext(ScreenAwaiting).expect;
}

// From a change of screen until the page shows the next one: a link to another screen followed
// within it, or an address a control is about to open.
export function ScreenNavigation({
  search,
  children,
}: Readonly<{ search: string; children: ReactNode }>) {
  const [shown, setShown] = useState(search);
  const [isAwaiting, setIsAwaiting] = useState(false);
  if (shown !== search) {
    setShown(search);
    setIsAwaiting(false);
  }

  function expect(href: string) {
    const next = new URL(href, window.location.href);
    if (
      next.pathname === window.location.pathname &&
      next.search.slice(1) !== search
    ) {
      setIsAwaiting(true);
    }
  }

  function onClickCapture(event: MouseEvent<HTMLDivElement>) {
    const link =
      event.target instanceof Element ? event.target.closest("a") : null;
    const isPlain =
      event.button === 0 &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.shiftKey &&
      !event.altKey;
    if (link && isPlain) {
      expect(link.href);
    }
  }

  return (
    <ScreenAwaiting.Provider value={{ expect, isAwaiting }}>
      <div onClickCapture={onClickCapture} className="flex flex-col gap-3">
        {children}
      </div>
    </ScreenAwaiting.Provider>
  );
}

/** The results, held at half opacity under the progress rule while the next screen loads. */
export function ScreenResults({ children }: Readonly<{ children: ReactNode }>) {
  const { isAwaiting } = useContext(ScreenAwaiting);
  return <Refetch isRefetching={isAwaiting}>{children}</Refetch>;
}
