import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowLeft, Fish, MapPin, Star, X } from "lucide-react";
import { Link as RouterLink } from "react-router-dom";
import Link from "@mui/material/Link";
import { authorPath } from "../../app/pageRoutes";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Dialog from "@mui/material/Dialog";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import Grid from "@mui/material/Grid";
import IconButton from "@mui/material/IconButton";
import Rating from "@mui/material/Rating";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import {
  imageAccept,
  imageError as validateImage,
} from "../../shared/imagePolicy";
import type { LocationCommentRecord } from "./locationsApi";
import { LocationArtwork } from "./LocationArtwork";
import { formatCoordinates } from "./locationCoordinates";
import { difficultyLabels, tagOptions } from "./locationOptions";
import type { FishingLocation } from "./locationTypes";
import "./LocationDetailsDialog.css";

export function LocationDetailsDialog({
  closeLabel = "Sve lokacije",
  selectedLocation,
  setSelectedLocation,
  updateRating,
  favorites,
  toggleFavorite,
  favoriteSubmitting = false,
  comments,
  commentsLoading,
  commentError,
  retryComments,
  addComment,
  commentPage,
  commentTotal,
  commentPageSize,
  setCommentPage,
  commentSubmitting,
  ratingSubmitting,
  onDelete,
  onEdit,
  deleteSubmitting,
  canInteract,
  toggleFollow,
  followSubmitting,
  catchesContent,
  forecastContent,
}: {
  closeLabel?: string;
  selectedLocation: FishingLocation | null;
  setSelectedLocation: (location: FishingLocation | null) => void;
  updateRating: (locationId: string, value: number | null) => void;
  favorites: string[];
  toggleFavorite: (locationId: string) => void;
  favoriteSubmitting?: boolean;
  comments: LocationCommentRecord[];
  commentsLoading: boolean;
  commentError: string | null;
  retryComments?: () => void;
  addComment: (
    title: string,
    body: string,
    image: File | null,
  ) => Promise<boolean>;
  commentPage: number;
  commentTotal: number;
  commentPageSize: number;
  setCommentPage: (page: number) => void;
  commentSubmitting: boolean;
  ratingSubmitting: boolean;
  onDelete: () => void;
  onEdit: () => void;
  deleteSubmitting: boolean;
  canInteract: boolean;
  toggleFollow: (locationId: string) => void;
  followSubmitting: boolean;
  catchesContent?: ReactNode;
  forecastContent?: ReactNode;
}) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [image, setImage] = useState<File | null>(null);
  const [imageInputKey, setImageInputKey] = useState(0);
  const [imageError, setImageError] = useState("");

  const submittingDraft = useRef(false);
  const [draftPending, setDraftPending] = useState(false);
  const draftLocked = commentSubmitting || draftPending;

  async function submitComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title.trim() || !body.trim() || imageError || draftLocked || submittingDraft.current)
      return;
    submittingDraft.current = true;
    setDraftPending(true);
    try {
      if (await addComment(title.trim(), body.trim(), image)) {
        setTitle("");
        setBody("");
        setImage(null);
        setImageError("");
        setImageInputKey((key) => key + 1);
      }
    } finally {
      submittingDraft.current = false;
      setDraftPending(false);
    }
  }
  return (
    <Dialog
      fullWidth
      maxWidth="md"
      onClose={() => setSelectedLocation(null)}
      open={Boolean(selectedLocation)}
      scroll="paper"
      slotProps={{
        paper: {
          className: "location-details",
          sx: {
            borderRadius: { xs: 3, sm: 4 },
            "& .MuiButtonBase-root:focus-visible": {
              outline: "2px solid",
              outlineColor: "primary.dark",
              outlineOffset: 2,
            },
          },
        },
      }}
    >
      {selectedLocation && (
        <>
          <Stack
            direction="row"
            sx={{
              alignItems: "center",
              justifyContent: "space-between",
              flexShrink: 0,
              px: { xs: 2, sm: 3 },
              py: 1,
            }}
          >
            <Button
              startIcon={<ArrowLeft size={16} />}
              onClick={() => setSelectedLocation(null)}
              sx={{ textTransform: "none" }}
            >
              {closeLabel}
            </Button>
            <IconButton
              aria-label="Zatvori detalje lokacije"
              onClick={() => setSelectedLocation(null)}
              sx={{ width: 44, height: 44 }}
            >
              <X size={20} aria-hidden="true" />
            </IconButton>
          </Stack>
          <DialogContent
            sx={{ overflowWrap: "anywhere", px: { xs: 2, sm: 3 }, pb: 4 }}
          >
            <div className="location-details-hero">
              <div className="location-details-art">
                <LocationArtwork
                  locationId={selectedLocation.id}
                  large
                  imageUrl={selectedLocation.imagePreviewUrl}
                  name={selectedLocation.name}
                  waterType={selectedLocation.waterType}
                />
              </div>
              <div className="location-details-hero-copy">
                <div className="location-details-badges">
                  <span>{selectedLocation.waterType}</span>
                  <span>{difficultyLabels[selectedLocation.difficulty]}</span>
                </div>
                <DialogTitle className="location-details-title" sx={{ p: 0 }}>
                  {selectedLocation.name}
                </DialogTitle>
                <div className="location-details-meta">
                  <span>
                    <Star size={14} aria-hidden="true" />{" "}
                    {selectedLocation.ratingCount
                      ? `${selectedLocation.rating.toFixed(1)} (${selectedLocation.ratingCount} ocena)`
                      : "Još bez ocena"}
                  </span>
                  {selectedLocation.targetSpecies.length > 0 && (
                    <span>
                      <Fish size={14} aria-hidden="true" />{" "}
                      {selectedLocation.targetSpecies.join(" · ")}
                    </span>
                  )}
                </div>
              </div>
            </div>
            <Grid container spacing={{ xs: 3, md: 5 }} sx={{ py: 4 }}>
              <Grid size={{ xs: 12, md: 7 }}>
                <section className="location-details-section">
                  <h3>O lokaciji</h3>
                  <p>
                    Za lokaciju {selectedLocation.name} preporučena sezona je{" "}
                    {selectedLocation.recommendedSeason}, a doba dana{" "}
                    {selectedLocation.recommendedTimeOfDay}. Preporučeno je do{" "}
                    {selectedLocation.recommendedFisherCount} ribolovaca.
                  </p>
                  <p>
                    Ciljne vrste: {selectedLocation.targetSpecies.join(", ")}
                  </p>
                  <Stack
                    direction="row"
                    useFlexGap
                    spacing={1}
                    sx={{ mt: 2, flexWrap: "wrap" }}
                  >
                    {selectedLocation.tags.map((tag) => (
                      <Chip
                        key={tag}
                        label={
                          tagOptions.find((option) => option.code === tag)
                            ?.label
                        }
                        size="small"
                        variant="outlined"
                      />
                    ))}
                  </Stack>
                </section>
                <section className="location-details-section">
                  <h3>Oprema i mamci</h3>
                  <p>{selectedLocation.equipmentBait}</p>
                </section>
                <section className="location-details-section">
                  <h3>Tehnika</h3>
                  <p>{selectedLocation.techniqueSteps}</p>
                </section>
                <section className="location-details-section">
                  <h3>Komentari zajednice</h3>
                  {commentError && (
                    <Alert
                      severity="error"
                      action={retryComments && (
                        <Button color="inherit" disabled={commentsLoading} onClick={retryComments}>
                          Pokušaj ponovo
                        </Button>
                      )}
                    >
                      {commentError}
                    </Alert>
                  )}
                  {commentsLoading && (
                    <Typography role="status">Učitavanje komentara…</Typography>
                  )}
                  {!commentsLoading && !commentError && commentTotal === 0 && (
                    <p className="location-details-empty">
                      Još nema komentara za ovo mesto.
                    </p>
                  )}
                  {comments.map((comment) => (
                    <Box className="location-details-comment" key={comment.id}>
                      <Typography variant="body2">
                        <strong>
                          {comment.author_name}: {comment.title}
                        </strong>
                        <br />
                        {comment.body}
                      </Typography>
                      {comment.has_image && comment.image_url && (
                        <Box
                          alt={`Slika komentara korisnika ${comment.author_name}`}
                          component="img"
                          src={comment.image_url}
                          sx={{
                            borderRadius: 1,
                            display: "block",
                            mt: 1,
                            maxHeight: 180,
                            maxWidth: "100%",
                          }}
                        />
                      )}
                    </Box>
                  ))}
                  {(commentPage > 1 || commentTotal > commentPageSize) && (
                    <Stack
                      sx={{
                        alignItems: "center",
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 1,
                      }}
                    >
                      <Button
                        disabled={commentPage <= 1 || commentsLoading}
                        onClick={() => setCommentPage(commentPage - 1)}
                      >
                        Prethodni
                      </Button>
                      <Typography variant="caption">
                        Stranica {commentPage}
                      </Typography>
                      <Button
                        disabled={
                          commentPage * commentPageSize >= commentTotal ||
                          Boolean(commentError) || commentsLoading
                        }
                        onClick={() => setCommentPage(commentPage + 1)}
                      >
                        Sledeći
                      </Button>
                    </Stack>
                  )}
                  {canInteract && (
                    <Box
                      component="form"
                      onSubmit={(event: FormEvent<HTMLFormElement>) =>
                        void submitComment(event)
                      }
                    >
                      <TextField
                        fullWidth
                        required
                        label="Naslov komentara"
                        disabled={draftLocked}
                        value={title}
                        onChange={(event) => setTitle(event.target.value)}
                        size="small"
                        slotProps={{ htmlInput: { maxLength: 150 } }}
                        sx={{ mt: 1 }}
                      />
                      <TextField
                        fullWidth
                        required
                        multiline
                        minRows={2}
                        label="Tekst komentara"
                        disabled={draftLocked}
                        value={body}
                        onChange={(event) => setBody(event.target.value)}
                        size="small"
                        slotProps={{ htmlInput: { maxLength: 5000 } }}
                        sx={{ mt: 1 }}
                      />
                      <Button
                        component="label"
                        role={undefined}
                        tabIndex={-1}
                        disabled={draftLocked}
                        sx={{
                          mt: 1,
                          "&:focus-within": {
                            outline: "2px solid",
                            outlineColor: "primary.dark",
                            outlineOffset: 2,
                          },
                        }}
                      >
                        Izaberi sliku (opciono)
                        <Box
                          component="input"
                          key={imageInputKey}
                          type="file"
                          accept={imageAccept}
                          disabled={draftLocked}
                          sx={{
                            position: "absolute",
                            width: "1px",
                            height: "1px",
                            clipPath: "inset(50%)",
                            overflow: "hidden",
                          }}
                          onChange={(event) => {
                            const file = event.target.files?.[0] ?? null;
                            setImage(file);
                            setImageError(file ? validateImage(file) : "");
                          }}
                        />
                      </Button>
                      {(image || imageError) && (
                        <Typography
                          role={imageError ? "alert" : undefined}
                          color={imageError ? "error" : "text.secondary"}
                          variant="caption"
                          sx={{ display: "block" }}
                        >
                          {imageError || image?.name}
                          {image && (
                            <Button
                              size="small"
                              disabled={draftLocked}
                              onClick={() => {
                                setImage(null);
                                setImageError("");
                                setImageInputKey((key) => key + 1);
                              }}
                            >
                              Ukloni
                            </Button>
                          )}
                        </Typography>
                      )}
                      <Button
                        disabled={
                          !title.trim() ||
                          !body.trim() ||
                          Boolean(imageError) ||
                          draftLocked
                        }
                        sx={{
                          mt: 1,
                          borderRadius: 99,
                          px: 2.5,
                          py: 1.1,
                          textTransform: "none",
                        }}
                        type="submit"
                        variant="contained"
                      >
                        {draftLocked ? "Slanje…" : "Dodaj komentar"}
                      </Button>
                    </Box>
                  )}
                </section>
              </Grid>
              <Grid size={{ xs: 12, md: 5 }} className="location-details-aside">
                <aside>
                  <div className="location-details-side-card">
                    <div className="location-details-side-heading">
                      <h3>Detalji terena</h3>
                      <span>
                        <Star size={14} aria-hidden="true" />{" "}
                        {selectedLocation.ratingCount
                          ? selectedLocation.rating.toFixed(1)
                          : "Bez ocena"}
                      </span>
                    </div>
                    <dl className="location-details-facts">
                      <div>
                        <dt>Sezona</dt>
                        <dd>{selectedLocation.recommendedSeason}</dd>
                      </div>
                      <div>
                        <dt>Doba dana</dt>
                        <dd>{selectedLocation.recommendedTimeOfDay}</dd>
                      </div>
                      <div>
                        <dt>Trajanje</dt>
                        <dd>
                          {Math.floor(selectedLocation.durationMinutes / 60)} h
                          {selectedLocation.durationMinutes % 60
                            ? ` ${selectedLocation.durationMinutes % 60} min`
                            : ""}
                        </dd>
                      </div>
                      <div>
                        <dt>Ribolovaca</dt>
                        <dd>do {selectedLocation.recommendedFisherCount}</dd>
                      </div>
                    </dl>
                    <div className="location-details-coordinates">
                      <MapPin size={15} aria-hidden="true" />
                      <span>
                        Koordinate:{" "}
                        {formatCoordinates(
                          selectedLocation.latitude,
                          selectedLocation.longitude,
                        )}
                      </span>
                    </div>
                    <div className="location-details-rating">
                      <Typography variant="body2">Ocena lokacije</Typography>
                      <Stack
                        direction="row"
                        sx={{ alignItems: "center", gap: 1, flexWrap: "wrap" }}
                      >
                        <Rating
                          aria-label="Oceni lokaciju od jedan do pet"
                          onChange={(_, value) =>
                            updateRating(selectedLocation.id, value)
                          }
                          disabled={
                            !selectedLocation.canRate || ratingSubmitting
                          }
                          value={selectedLocation.myRating ?? 0}
                        />
                        <Typography variant="caption">
                          {selectedLocation.ratingCount} ocena
                        </Typography>
                      </Stack>
                    </div>
                    <Stack spacing={1} sx={{ mt: 2 }}>
                      <Button
                        fullWidth
                        variant={
                          favorites.includes(selectedLocation.id)
                            ? "outlined"
                            : "contained"
                        }
                        aria-pressed={favorites.includes(selectedLocation.id)}
                        disabled={!canInteract || deleteSubmitting || favoriteSubmitting}
                        onClick={() => toggleFavorite(selectedLocation.id)}
                        sx={{ borderRadius: 99, textTransform: "none" }}
                      >
                        {favorites.includes(selectedLocation.id)
                          ? "♥ U omiljenim"
                          : "♡ Dodaj u omiljene"}
                      </Button>
                      {canInteract && (
                        <Button
                          fullWidth
                          variant="outlined"
                          aria-pressed={Boolean(selectedLocation.isFollowing)}
                          disabled={followSubmitting}
                          onClick={() => toggleFollow(selectedLocation.id)}
                          sx={{ borderRadius: 99, textTransform: "none" }}
                        >
                          {selectedLocation.isFollowing
                            ? "Prestani pratiti"
                            : "Prati lokaciju"}
                        </Button>
                      )}
                      {selectedLocation.canEdit && (
                        <Button onClick={onEdit} sx={{ textTransform: "none" }}>
                          Izmeni lokaciju
                        </Button>
                      )}
                      {selectedLocation.canDelete && (
                        <Button
                          color="error"
                          disabled={deleteSubmitting}
                          onClick={() => {
                            if (confirmDelete) {
                              onDelete();
                              setConfirmDelete(false);
                            } else {
                              setConfirmDelete(true);
                            }
                          }}
                          sx={{ textTransform: "none" }}
                        >
                          {deleteSubmitting
                            ? "Brisanje…"
                            : confirmDelete
                              ? "Potvrdi brisanje"
                              : "Obriši lokaciju"}
                        </Button>
                      )}
                    </Stack>
                  </div>
                  <div className="location-details-side-card location-details-author">
                    <h3>Dodao/la</h3>
                    <div>
                      <span aria-hidden="true">
                        {selectedLocation.author.charAt(0).toUpperCase()}
                      </span>
                      {selectedLocation.authorId ? (
                        <Link
                          component={RouterLink}
                          to={authorPath(selectedLocation.authorId)}
                          color="primary.dark"
                        >
                          {selectedLocation.author}
                        </Link>
                      ) : (
                        <strong>{selectedLocation.author}</strong>
                      )}
                    </div>
                  </div>
                </aside>
              </Grid>
            </Grid>
            {forecastContent}
            {catchesContent}
          </DialogContent>
        </>
      )}
    </Dialog>
  );
}
