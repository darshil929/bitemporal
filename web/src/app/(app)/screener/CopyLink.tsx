"use client";

import { LinkIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/controls/Button";

type Copied = "ready" | "copied" | "refused";

const LABELS: Record<Copied, string> = {
  ready: "Copy link",
  copied: "Link copied",
  refused: "The link could not be copied",
};
// How long the button holds its answer before offering to copy again.
const ANSWER_MILLISECONDS = 2000;

// A page served over plain http away from localhost is refused the clipboard; the address is then
// copied from a selection.
function copiedFromSelection(address: string): boolean {
  const field = document.createElement("textarea");
  field.value = address;
  field.setAttribute("readonly", "");
  field.className = "fixed opacity-0";
  document.body.append(field);
  field.select();
  const isCopied = document.execCommand("copy");
  field.remove();
  return isCopied;
}

// Copies the page's address, which names the whole screen.
export function CopyLink() {
  const [copied, setCopied] = useState<Copied>("ready");
  useEffect(() => {
    if (copied === "ready") {
      return;
    }
    const timer = setTimeout(() => setCopied("ready"), ANSWER_MILLISECONDS);
    return () => clearTimeout(timer);
  }, [copied]);

  async function copy() {
    const address = window.location.href;
    try {
      await navigator.clipboard.writeText(address);
      setCopied("copied");
    } catch {
      setCopied(copiedFromSelection(address) ? "copied" : "refused");
    }
  }

  return (
    <Button kind="secondary" onClick={copy}>
      <LinkIcon aria-hidden="true" />
      <span aria-live="polite">{LABELS[copied]}</span>
    </Button>
  );
}
