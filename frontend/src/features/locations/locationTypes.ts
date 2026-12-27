export type LocationTag =
  "night_fishing" | "free" | "child_friendly" | "permit_required";

export type LocationDifficulty = "beginner" | "intermediate" | "advanced";

export interface FishingLocation {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  waterType: string;
  targetSpecies: string[];
  targetSpeciesIds?: string[];
  recommendedSeason: string;
  recommendedTimeOfDay: string;
  durationMinutes: number;
  difficulty: LocationDifficulty;
  recommendedFisherCount: number;
  equipmentBait: string;
  techniqueSteps: string;
  tags: LocationTag[];
  author: string;
  authorId?: string | null;
  imagePreviewUrl?: string;
  rating: number;
  ratingCount: number;
  favoriteCount: number;
  commentCount: number;
  isFavorite?: boolean;
  isFollowing?: boolean;
  myRating?: number | null;
  canEdit?: boolean;
  canDelete?: boolean;
  canRate?: boolean;
}

export interface LocationFormValues {
  name: string;
  latitude: string;
  longitude: string;
  waterType: string;
  targetSpeciesIds: string[];
  recommendedSeason: string;
  recommendedTimeOfDay: string;
  durationMinutes: string;
  difficulty: LocationDifficulty;
  recommendedFisherCount: string;
  equipmentBait: string;
  techniqueSteps: string;
  tags: LocationTag[];
  image: File | null;
}

export type LocationFormErrors = Partial<
  Record<keyof LocationFormValues, string>
>;
