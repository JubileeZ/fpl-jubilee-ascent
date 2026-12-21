const minutesPerHour = 60;
const minutesPerDay = 24 * minutesPerHour;
const expectedRefreshMinutes = 12 * minutesPerHour;

export function snapshotAge(generatedAt, now = Date.now()) {
  const generated = Date.parse(generatedAt);
  if (!Number.isFinite(generated) || generated > now) {
    return { label: "Snapshot age unavailable", overdue: false };
  }
  const minutes = Math.floor((now - generated) / 60_000);
  const days = Math.floor(minutes / minutesPerDay);
  const hours = Math.floor((minutes % minutesPerDay) / minutesPerHour);
  const remainder = minutes % minutesPerHour;
  let age = "less than 1 min";
  if (days) age = `${days}d ${hours}h`;
  else if (hours) age = `${hours}h ${remainder}m`;
  else if (minutes) age = `${minutes}m`;
  return { label: `Snapshot age ${age}`, overdue: minutes >= expectedRefreshMinutes };
}
