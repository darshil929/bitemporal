"use client";

import { createContext, type ReactNode, useContext, useState } from "react";

export type RowControl = "venue" | "alert";
type OpenControl = Readonly<{ entryId: number; control: RowControl }> | null;

// The one control open in a table's rows, so a row's menu can open its venue menu or alert editor.
const OpenRowControl = createContext<
  [OpenControl, (open: OpenControl) => void] | null
>(null);

export function RowControls({ children }: Readonly<{ children: ReactNode }>) {
  const open = useState<OpenControl>(null);
  return <OpenRowControl value={open}>{children}</OpenRowControl>;
}

/** Whether an entry's control is open, and its setter; held locally outside `RowControls`. */
export function useRowControl(
  entryId: number,
  control: RowControl,
): [boolean, (open: boolean) => void] {
  const shared = useContext(OpenRowControl);
  const local = useState(false);
  if (!shared) {
    return local;
  }
  const [open, setOpen] = shared;
  return [
    open?.entryId === entryId && open.control === control,
    (isOpen) => setOpen(isOpen ? { entryId, control } : null),
  ];
}

/** Opens a control of an entry inside the same `RowControls`. */
export function useOpenRowControl(): (
  entryId: number,
  control: RowControl,
) => void {
  const shared = useContext(OpenRowControl);
  return (entryId, control) => shared?.[1]({ entryId, control });
}
