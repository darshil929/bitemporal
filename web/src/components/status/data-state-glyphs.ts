import {
  Check,
  Clock,
  Info,
  type LucideIcon,
  TriangleAlert,
  X,
} from "lucide-react";

import type { DataState } from "@/lib/data-status";
import type { RecordedRun } from "@/lib/run-history";

// Each state of the data status beside its word: alert for stale and failed alone.
export const STATE_GLYPHS: Record<DataState, LucideIcon> = {
  fresh: Check,
  updating: Clock,
  stale: TriangleAlert,
  failed: TriangleAlert,
  unknown: Info,
};

// Each outcome of a recorded run beside its word.
export const OUTCOME_GLYPHS: Record<RecordedRun["outcome"], LucideIcon> = {
  succeeded: Check,
  failed: TriangleAlert,
  cancelled: X,
};
