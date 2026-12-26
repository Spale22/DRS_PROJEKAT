import type { LocationDifficulty, LocationTag } from "./locationTypes";

export const defaultLocationPageSize = 20;

export const waterTypes = ["Reka", "Jezero", "Kanal", "More"] as const;

export const tagOptions: { code: LocationTag; label: string }[] = [
  { code: "night_fishing", label: "Noćni ribolov" },
  { code: "free", label: "Besplatno" },
  { code: "child_friendly", label: "Pogodno za decu" },
  { code: "permit_required", label: "Potrebna dozvola" },
];

export const difficultyLabels: Record<LocationDifficulty, string> = {
  beginner: "Početnik",
  intermediate: "Srednji nivo",
  advanced: "Napredno",
};
