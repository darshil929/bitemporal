// Where the figures come from, and the credit to the chart library, in plain text.
export function PageFooter() {
  return (
    <footer className="flex justify-between gap-6 border-t border-border pt-4 text-caption text-text-subtle">
      <p>
        Prices from BSE and NSE bhavcopies. Adjusted series derived from
        corporate actions reported by BSE.
      </p>
      <p>Charts by TradingView Lightweight Charts</p>
    </footer>
  );
}
