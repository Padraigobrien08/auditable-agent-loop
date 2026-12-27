/** "27 December 2026", in UTC, so that the server and the browser write the same day. */
export function savedOn(iso: string): string {
  // SQLite gives back times with no zone. They are UTC.
  const utc = /(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`;
  return new Date(utc).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}
