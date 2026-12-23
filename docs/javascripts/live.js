// The Live system page's daily-run check (grid_forecast.live_page), judged again by the reader's clock
// when the page loads. The page is rebuilt only after a daily run that succeeds, so a run that failed,
// or a schedule that stopped, never rebuilds it: the verdict written at build time would stay healthy.
// The limits are those of grid_forecast.health.daily_run.

const LATE_DAYS = 2;     // the as-of date this many days old needs a look
const STOPPED_DAYS = 3;  // and this many is broken: no daily run in more than 2 days
const LEVELS = [
  ["✅", "healthy"],
  ["⚠️", "needs a look"],
  ["❌", "broken"],
];

// Today's date in US Eastern time, where the issue time is, as YYYY-MM-DD like the as-of date.
function issueDate(now) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(now);
}

function daysBetween(earlier, later) {
  return Math.round((Date.parse(later) - Date.parse(earlier)) / 86400000);
}

function judge() {
  const cell = document.querySelector(".live-daily-run[data-as-of]");
  if (!cell) return;  // not the Live system page, or nothing has been forecast yet
  const asOf = cell.getAttribute("data-as-of");
  const old = daysBetween(asOf, issueDate(new Date()));
  const [icon, level] = LEVELS[old < LATE_DAYS ? 0 : old < STOPPED_DAYS ? 1 : 2];
  cell.textContent = icon;
  cell.title = level;
  const ago = old <= 0 ? "today" : old === 1 ? "1 day ago" : `${old} days ago`;
  const detail = document.querySelector(".live-daily-run-detail");
  if (detail) detail.textContent = `The latest daily run was on ${asOf}, ${ago}.`;
  const stale = document.querySelector(".live-stale");
  if (stale && old >= STOPPED_DAYS) {
    stale.querySelector(".live-stale-detail").textContent =
      `This page is as of ${asOf}, ${ago}, so its numbers aren't today's: the daily run may have stopped. ` +
      "Its runs on GitHub Actions say why.";
    stale.hidden = false;
  }
}

if (typeof document$ !== "undefined") {
  document$.subscribe(judge);  // Material's page-load signal
} else {
  document.addEventListener("DOMContentLoaded", judge);
}
