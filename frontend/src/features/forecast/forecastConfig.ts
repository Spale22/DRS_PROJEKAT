export const forecastConfig = {
  firstPage: 1,
  locationPageSize: 8,
  maxDays: 5,
  maxHoursPerDay: 25,
  minPollMs: 2_000,
  maxPollMs: 5_000,
  deadlineMs: 180_000,
  scoreMax: 100,
  scoreDisplayDigits: 1,
  formulaVersion: 1,
  temperatureWeight: 40,
  windWeight: 35,
  pressureWeight: 25,
  degreesPerCircle: 360,
  millisecondsPerSecond: 1_000,
  locale: "sr-Latn-RS",
} as const;

export const suitabilityLabels = {
  unfavorable: "Nepovoljno",
  moderate: "Umereno povoljno",
  favorable: "Povoljno",
} as const;

export const recommendationTranslations: Record<string, string> = {
  "Consider another day.": "Razmotrite drugi dan za ribolov.",
  "Plan a flexible fishing trip.":
    "Planirajte ribolov uz mogućnost izmene termina.",
  "Conditions are favorable by this heuristic.":
    "Uslovi su povoljni prema proceni.",
  "Pay particular attention to temperature.":
    "Obratite posebnu pažnju na temperaturu vazduha.",
  "Pay particular attention to wind.": "Obratite posebnu pažnju na vetar.",
  "Pay particular attention to pressure stability.":
    "Obratite posebnu pažnju na stabilnost pritiska.",
};
