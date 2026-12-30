"""SQLAlchemy persistence for location and interaction use cases."""

from contextlib import contextmanager
from typing import Optional

from sqlalchemy import case, exists, func, or_, select, true
from sqlalchemy.exc import DBAPIError, IntegrityError, TimeoutError
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.domain.locations import LocationDetails, LocationDifficulty
from backend.domain.users import UserRole
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.persistence.models import (
    Comment,
    CommentImage,
    Favorite,
    Follow,
    FishSpecies,
    Location,
    LocationImage,
    LocationTargetSpecies,
    Rating,
    Tag,
    User,
)
from backend.infra.persistence.profile import SqlAlchemyProfileUsers
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.services.errors import Conflict, NotFound, Unavailable, ValidationError
from backend.services.locations import (
    CatalogItem,
    CommentPage,
    LocationComment,
    LocationPage,
    LocationSummary,
)


@contextmanager
def location_persistence_errors():
    try:
        yield
    except IntegrityError as error:
        raise Conflict("Podaci lokacije su u međuvremenu promenjeni.") from error
    except (DBAPIError, TimeoutError):
        raise Unavailable("Podaci lokacija trenutno nisu dostupni.") from None


class SqlAlchemyLocations:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._images = ImageStorage(session)

    @staticmethod
    def _catalog_item(row, *, has_code: bool = False) -> CatalogItem:
        return CatalogItem(
            id=str(row.id),
            name=row.name,
            code=row.code if has_code else None,
        )

    def fish_species(self) -> list[CatalogItem]:
        with location_persistence_errors():
            rows = self._session.scalars(
                select(FishSpecies).order_by(FishSpecies.name, FishSpecies.id)
            )
            return [self._catalog_item(row) for row in rows]

    def tags(self) -> list[CatalogItem]:
        with location_persistence_errors():
            rows = self._session.scalars(select(Tag).order_by(Tag.code, Tag.id))
            return [self._catalog_item(row, has_code=True) for row in rows]

    @staticmethod
    def _ranking_aggregates():
        ratings = (
            select(
                Rating.location_id.label("location_id"),
                func.avg(Rating.value).label("average_rating"),
                func.count(Rating.user_id).label("rating_count"),
            )
            .group_by(Rating.location_id)
            .subquery()
        )
        favorites = (
            select(
                Favorite.location_id.label("location_id"),
                func.count(Favorite.user_id).label("favorite_count"),
            )
            .group_by(Favorite.location_id)
            .subquery()
        )
        return ratings, favorites

    @staticmethod
    def _aggregates():
        ratings, favorites = SqlAlchemyLocations._ranking_aggregates()
        comments = (
            select(
                Comment.location_id.label("location_id"),
                func.count(Comment.id).label("comment_count"),
            )
            .group_by(Comment.location_id)
            .subquery()
        )
        return ratings, favorites, comments

    def _summary_query(self, user_id: int, *, source=None):
        ratings, favorites, comments = self._aggregates()
        # Paginated results must include their collections in the same snapshot.
        load_relationship = joinedload if source is not None else selectinload
        viewer_rating = (
            select(Rating.value)
            .where(Rating.location_id == Location.id, Rating.user_id == user_id)
            .scalar_subquery()
        )
        viewer_favorite = exists(
            select(1).where(
                Favorite.location_id == Location.id,
                Favorite.user_id == user_id,
            )
        )
        viewer_follow = exists(
            select(1).where(
                Follow.location_id == Location.id,
                Follow.user_id == user_id,
            )
        )
        image_exists = exists(select(1).where(LocationImage.owner_id == Location.id))
        return (
            select(
                Location,
                User.first_name,
                User.last_name,
                ratings.c.average_rating,
                func.coalesce(ratings.c.rating_count, 0),
                func.coalesce(favorites.c.favorite_count, 0),
                func.coalesce(comments.c.comment_count, 0),
                viewer_rating,
                viewer_favorite,
                image_exists,
                viewer_follow,
            )
            .select_from(Location if source is None else source)
            .outerjoin(
                User,
                (User.id == Location.author_id) & (User.role == UserRole.AUTHOR.value),
            )
            .outerjoin(ratings, ratings.c.location_id == Location.id)
            .outerjoin(favorites, favorites.c.location_id == Location.id)
            .outerjoin(comments, comments.c.location_id == Location.id)
            .options(
                load_relationship(Location.target_species),
                load_relationship(Location.tags),
            )
        )

    @staticmethod
    def _summary(row) -> LocationSummary:
        location = row[0]
        species = tuple(
            CatalogItem(id=str(item.id), name=item.name)
            for item in sorted(
                location.target_species, key=lambda value: (value.name, value.id)
            )
        )
        tags = tuple(
            CatalogItem(id=str(item.id), name=item.name, code=item.code)
            for item in sorted(location.tags, key=lambda value: value.code)
        )
        author_name = "Obrisani korisnik" if location.author_id is None else None
        if row[1] is not None and row[2] is not None:
            author_name = f"{row[1]} {row[2]}"
        return LocationSummary(
            id=str(location.id),
            author_id=str(location.author_id)
            if location.author_id is not None
            else None,
            author_name=author_name,
            name=location.name,
            latitude=location.latitude,
            longitude=location.longitude,
            water_type=location.water_type,
            target_species=species,
            recommended_season=location.recommended_season,
            recommended_time_of_day=location.recommended_time_of_day,
            duration_minutes=location.duration_minutes,
            difficulty=location.difficulty,
            recommended_fisher_count=location.recommended_fisher_count,
            equipment_bait=location.equipment_bait,
            technique_steps=location.technique_steps,
            tags=tags,
            average_rating=float(row[3]) if row[3] is not None else None,
            rating_count=int(row[4]),
            favorite_count=int(row[5]),
            comment_count=int(row[6]),
            my_rating=int(row[7]) if row[7] is not None else None,
            is_favorite=bool(row[8]),
            has_image=bool(row[9]),
            created_at=location.created_at,
            updated_at=location.updated_at,
            can_edit=False,
            can_delete=False,
            can_rate=False,
            is_following=bool(row[10]),
        )

    @staticmethod
    def _filters(statement, *, search: Optional[str], water_type: Optional[str]):
        if search:
            pattern = f"%{search}%"
            statement = statement.where(
                or_(
                    Location.name.ilike(pattern),
                    Location.water_type.ilike(pattern),
                    Location.id.in_(
                        select(LocationTargetSpecies.location_id)
                        .join(
                            FishSpecies,
                            FishSpecies.id == LocationTargetSpecies.species_id,
                        )
                        .where(FishSpecies.name.ilike(pattern))
                    ),
                )
            )
        if water_type:
            statement = statement.where(Location.water_type == water_type)
        return statement

    def list_locations(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage:
        base = self._filters(select(Location.id), search=search, water_type=water_type)
        return self._location_page(base, user_id, page, page_size)

    def _location_page(self, matching_ids, user_id, page, page_size) -> LocationPage:
        total_rows = select(func.count().label("total")).select_from(
            matching_ids.subquery()
        ).subquery()
        page_rows = (
            matching_ids.order_by(Location.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        source = total_rows.outerjoin(page_rows, true()).outerjoin(
            Location, Location.id == page_rows.c.id
        )
        statement = (
            self._summary_query(user_id, source=source)
            .add_columns(total_rows.c.total)
            .order_by(page_rows.c.id.desc())
        )
        with location_persistence_errors():
            rows = self._session.execute(statement).unique().all()
            return LocationPage(
                tuple(self._summary(row) for row in rows if row[0] is not None),
                page,
                page_size,
                int(rows[0][-1]),
            )

    def popular_location_ids(self) -> list[str]:
        ratings, favorites = self._ranking_aggregates()
        order = (
            case((ratings.c.rating_count > 0, 0), else_=1),
            ratings.c.average_rating.desc(),
            func.coalesce(favorites.c.favorite_count, 0).desc(),
            Location.id.asc(),
        )
        with location_persistence_errors():
            rows = self._session.scalars(
                select(Location.id)
                .outerjoin(ratings, ratings.c.location_id == Location.id)
                .outerjoin(favorites, favorites.c.location_id == Location.id)
                .order_by(*order)
                .limit(20)
            ).all()
        return [str(value) for value in rows]

    def locations_by_ids(
        self, user_id: int, location_ids: tuple[int, ...]
    ) -> list[LocationSummary]:
        if not location_ids:
            return []
        with location_persistence_errors():
            rows = self._session.execute(
                self._summary_query(user_id).where(Location.id.in_(location_ids))
            ).all()
        locations = {row[0].id: self._summary(row) for row in rows}
        return [locations[value] for value in location_ids if value in locations]

    def favorites(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage:
        return self._saved_locations(
            Favorite,
            user_id,
            page=page,
            page_size=page_size,
            search=search,
            water_type=water_type,
        )

    def followed_locations(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage:
        return self._saved_locations(
            Follow,
            user_id,
            page=page,
            page_size=page_size,
            search=search,
            water_type=water_type,
        )

    def _saved_locations(
        self,
        model: type[Favorite] | type[Follow],
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage:
        saved_ids = select(model.location_id).where(model.user_id == user_id).subquery()
        matching_ids = self._filters(
            select(Location.id).join(saved_ids, saved_ids.c.location_id == Location.id),
            search=search,
            water_type=water_type,
        )
        return self._location_page(matching_ids, user_id, page, page_size)

    def get_location(
        self, location_id: int, user_id: int, *, lock: bool = False
    ) -> LocationSummary:
        statement = self._summary_query(user_id).where(Location.id == location_id)
        if lock:
            statement = statement.with_for_update()
        with location_persistence_errors():
            row = self._session.execute(statement).one_or_none()
        if row is None:
            raise NotFound("Lokacija nije pronađena.")
        return self._summary(row)

    @staticmethod
    def details_for(location: LocationSummary) -> LocationDetails:
        return LocationDetails(
            name=location.name,
            latitude=location.latitude,
            longitude=location.longitude,
            water_type=location.water_type,
            target_species_ids=tuple(int(item.id) for item in location.target_species),
            recommended_season=location.recommended_season,
            recommended_time_of_day=location.recommended_time_of_day,
            duration_minutes=location.duration_minutes,
            difficulty=LocationDifficulty(location.difficulty),
            recommended_fisher_count=location.recommended_fisher_count,
            equipment_bait=location.equipment_bait,
            technique_steps=location.technique_steps,
            tags=frozenset(
                item.code for item in location.tags if item.code is not None
            ),
        )

    def _catalog_relationships(self, details: LocationDetails):
        with location_persistence_errors():
            species = self._session.scalars(
                select(FishSpecies).where(
                    FishSpecies.id.in_(details.target_species_ids)
                )
            ).all()
            tags = self._session.scalars(
                select(Tag).where(Tag.code.in_(details.tags))
            ).all()
        if len(species) != len(details.target_species_ids):
            raise ValidationError(
                "Podaci lokacije nisu ispravni.",
                {"target_species_ids": "Izaberite postojeće ciljne vrste."},
            )
        if len(tags) != len(details.tags):
            raise ValidationError(
                "Podaci lokacije nisu ispravni.",
                {"tag_codes": "Izaberite postojeće oznake."},
            )
        return species, tags

    @staticmethod
    def _assign_details(
        location: Location, details: LocationDetails, species, tags
    ) -> None:
        location.name = details.name.strip()
        location.latitude = details.latitude
        location.longitude = details.longitude
        location.water_type = details.water_type.strip()
        location.recommended_season = details.recommended_season.strip()
        location.recommended_time_of_day = details.recommended_time_of_day.strip()
        location.duration_minutes = details.duration_minutes
        location.difficulty = details.difficulty.value
        location.recommended_fisher_count = details.recommended_fisher_count
        location.equipment_bait = details.equipment_bait.strip()
        location.technique_steps = details.technique_steps.strip()
        location.target_species = species
        location.tags = tags

    def create_location(
        self, author_id: int, details: LocationDetails, image
    ) -> LocationSummary:
        species, tags = self._catalog_relationships(details)
        location = Location(author_id=author_id)
        self._assign_details(location, details, species, tags)
        with location_persistence_errors():
            self._session.add(location)
            self._session.flush()
            self._images.store(LocationImage, location.id, image)
            row = self._session.execute(
                self._summary_query(author_id).where(Location.id == location.id)
            ).one()
        return self._summary(row)

    def update_location(
        self,
        location_id: int,
        details: LocationDetails,
        image,
    ) -> LocationSummary:
        species, tags = self._catalog_relationships(details)
        with location_persistence_errors():
            location = self._session.get(Location, location_id)
            if location is None:
                raise NotFound("Lokacija nije pronađena.")
            if (
                location.latitude != details.latitude
                or location.longitude != details.longitude
            ):
                location.weather_revision += 1
            self._assign_details(location, details, species, tags)
            if image is not None:
                self._images.store(LocationImage, location_id, image)
            self._session.flush()
            row = self._session.execute(
                self._summary_query(location.author_id or 0).where(
                    Location.id == location_id
                )
            ).one()
        return self._summary(row)

    def delete_location(self, location_id: int) -> None:
        with location_persistence_errors():
            location = self._session.get(Location, location_id)
            if location is None:
                raise NotFound("Lokacija nije pronađena.")
            self._session.delete(location)

    def set_rating(self, location_id: int, user_id: int, score: int) -> bool:
        with location_persistence_errors():
            rating = self._session.get(Rating, (location_id, user_id))
            if rating is not None:
                if rating.value == score:
                    return False
                rating.value = score
                return True
            self._session.add(
                Rating(location_id=location_id, user_id=user_id, value=score)
            )
            self._session.flush()
        return True

    def set_favorite(self, location_id: int, user_id: int, favorite: bool) -> bool:
        with location_persistence_errors():
            row = self._session.get(Favorite, (user_id, location_id))
            if favorite and row is None:
                self._session.add(Favorite(user_id=user_id, location_id=location_id))
                self._session.flush()
                return True
            if not favorite and row is not None:
                self._session.delete(row)
                self._session.flush()
                return True
        return False

    def set_follow(self, location_id: int, user_id: int, following: bool) -> bool:
        with location_persistence_errors():
            row = self._session.get(Follow, (user_id, location_id))
            if following and row is None:
                self._session.add(Follow(user_id=user_id, location_id=location_id))
                self._session.flush()
                return True
            if not following and row is not None:
                self._session.delete(row)
                self._session.flush()
                return True
        return False

    def list_comments(
        self, location_id: int, *, page: int, page_size: int
    ) -> CommentPage:
        total_rows = (
            select(func.count().label("total"))
            .select_from(Comment)
            .where(Comment.location_id == location_id)
            .subquery()
        )
        page_rows = (
            select(Comment.id, Comment.created_at)
            .where(Comment.location_id == location_id)
            .order_by(Comment.created_at.desc(), Comment.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .subquery()
        )
        source = total_rows.outerjoin(page_rows, true()).outerjoin(
            Comment, Comment.id == page_rows.c.id
        )
        with location_persistence_errors():
            rows = self._session.execute(
                select(
                    Comment,
                    User.id,
                    User.first_name,
                    User.last_name,
                    exists(select(1).where(CommentImage.owner_id == Comment.id)),
                    total_rows.c.total,
                )
                .select_from(source)
                .outerjoin(User, User.id == Comment.user_id)
                .order_by(page_rows.c.created_at.desc(), page_rows.c.id.desc())
            ).all()
        items = tuple(
            LocationComment(
                id=str(row[0].id),
                user_id=str(row[1]) if row[1] is not None else None,
                author_name=(
                    f"{row[2]} {row[3]}" if row[2] is not None else "Obrisan korisnik"
                ),
                title=row[0].title,
                body=row[0].body,
                created_at=row[0].created_at,
                has_image=bool(row[4]),
            )
            for row in rows
            if row[0] is not None
        )
        return CommentPage(items, page, page_size, int(rows[0][-1]))

    def create_comment(
        self,
        location_id: int,
        user_id: int,
        title: str,
        body: str,
        image,
    ) -> tuple[LocationComment, Optional[int]]:
        with location_persistence_errors():
            location = self._session.get(Location, location_id)
            if location is None:
                raise NotFound("Lokacija nije pronađena.")
            comment = Comment(
                location_id=location_id,
                user_id=user_id,
                title=title,
                body=body,
            )
            self._session.add(comment)
            self._session.flush()
            if image is not None:
                self._images.store(CommentImage, comment.id, image)
            commenter = self._session.get(User, user_id)
        if commenter is None:
            raise NotFound("Korisnik nije pronađen.")
        return (
            LocationComment(
                id=str(comment.id),
                user_id=str(commenter.id),
                author_name=f"{commenter.first_name} {commenter.last_name}",
                title=comment.title,
                body=comment.body,
                created_at=comment.created_at,
                has_image=image is not None,
            ),
            location.author_id,
        )

    def read_location_image(self, location_id: int):
        with location_persistence_errors():
            return self._images.read(LocationImage, location_id)

    def read_comment_image(self, comment_id: int):
        with location_persistence_errors():
            comment = self._session.get(Comment, comment_id)
            if comment is None:
                return None
            return self._images.read(CommentImage, comment_id)


class SqlAlchemyLocationsUnitOfWork(SqlAlchemyUnitOfWork):
    def __init__(self, sessions) -> None:
        super().__init__(sessions)

    @property
    def session(self) -> Session:
        return super().session

    @property
    def users(self) -> SqlAlchemyProfileUsers:
        return SqlAlchemyProfileUsers(self.session)

    @property
    def locations(self) -> SqlAlchemyLocations:
        return SqlAlchemyLocations(self.session)

    def commit(self) -> None:
        with location_persistence_errors():
            super().commit()
