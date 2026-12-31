import type { Confidence } from "@/lib/api";

import { Badge } from "./ui/feedback";

const LEVELS = {
  high: { label: "High confidence", tone: "success" },
  medium: { label: "Medium confidence", tone: "neutral" },
  low: { label: "Low confidence", tone: "warning" },
} as const;

/** How far to trust that a listing describes a business trading today. */
export function ConfidenceBadge({ level }: { level: Confidence }) {
  return <Badge tone={LEVELS[level].tone}>{LEVELS[level].label}</Badge>;
}
