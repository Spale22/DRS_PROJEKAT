from datetime import datetime
from decimal import Decimal
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask
from marshmallow import ValidationError as MarshmallowValidationError
from sqlalchemy.exc import IntegrityError, OperationalError, TimeoutError

from backend.api.errors import register_error_handlers
from backend.api.locations import LocationSchema, locations_blueprint
from backend.infra.persistence.locations import (
    SqlAlchemyLocations,
    SqlAlchemyLocationsUnitOfWork,
)
from backend.infra.persistence.models import FishSpecies, Follow, Tag
from backend.services.authentication import CurrentUser
from backend.services.errors import (
    Conflict,
    Forbidden,
    NotFound,
    Unavailable,
    ValidationError,
)
from backend.domain.locations import LocationDetails, LocationDifficulty
from backend.services.locations import (
    CommentPage,
    LocationComment,
    LocationPage,
    LocationService,
    LocationSummary,
)
from backend.services.ranking_cache import Ranking, RankingChange


AUTHOR = CurrentUser("42", "author", "session", 1)
FISHER = CurrentUser("43", "fisher", "session", 1)
ADMIN = CurrentUser("44", "admin", "session", 1)


def summary(**changes):
    values = dict(
        id="100",
        author_id="42",
        author_name="Test Author",
        name="River spot",
        latitude=Decimal("44.800000"),
        longitude=Decimal("20.400000"),
        water_type="river",
        target_species=(),
        recommended_season="spring",
        recommended_time_of_day="morning",
        duration_minutes=120,
        difficulty="beginner",
        recommended_fisher_count=2,
        equipment_bait="bait",
        technique_steps="cast",
        tags=(),
        average_rating=None,
        rating_count=0,
        favorite_count=0,
        comment_count=0,
        my_rating=None,
        is_favorite=False,
        has_image=True,
        created_at=datetime(2026, 12, 20),
        updated_at=datetime(2026, 12, 20),
        can_edit=False,
        can_delete=False,
        can_rate=True,
    )
    values.update(changes)
    return LocationSummary(**values)


def wired(*, actor=AUTHOR, location=None, changed=True):
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.users.account.return_value = SimpleNamespace(id=int(actor.id), role=actor.role)
    uow.locations.get_location.return_value = location or summary()
    uow.locations.create_location.return_value = location or summary()
    uow.locations.update_location.return_value = location or summary()
    uow.locations.details_for.return_value = LocationDetails(
        name="River spot",
        latitude=Decimal("44.8"),
        longitude=Decimal("20.4"),
        water_type="river",
        target_species_ids=(1,),
        recommended_season="spring",
        recommended_time_of_day="morning",
        duration_minutes=120,
        difficulty=LocationDifficulty.BEGINNER,
        recommended_fisher_count=2,
        equipment_bait="bait",
        technique_steps="cast",
        tags=frozenset({"free"}),
    )
    uow.locations.set_rating.return_value = changed
    uow.locations.set_favorite.return_value = changed
    events = []
    processor = MagicMock(return_value=object())
    invalidate = MagicMock(side_effect=lambda change: events.append(change) or True)
    cache = MagicMock()
    cache.get_or_load.side_effect = lambda _ranking, loader: loader()
    service = LocationService(
        lambda: uow,
        process_image=processor,
        invalidate=invalidate,
        enqueue_comment_email=MagicMock(return_value="job-1"),
        ranking_cache=cache,
    )
    return service, uow, processor, invalidate, cache, events


@pytest.mark.parametrize(
    "path, model, expected",
    [
        ("/fish-species", FishSpecies, {"id": "9007199254740993", "name": "Carp"}),
        ("/tags", Tag, {"id": "9007199254740995", "name": "Free", "code": "free"}),
    ],
)
def test_catalog_route_reads_only_its_requested_model(path, model, expected):
    service, uow, *_ = wired()
    session = MagicMock()
    session.scalars.return_value = [
        SimpleNamespace(**{**expected, "id": int(expected["id"])})
    ]
    uow.locations = SqlAlchemyLocations(session)
    app = Flask(__name__)
    app.extensions["authentication"] = SimpleNamespace(
        current=lambda: SimpleNamespace(user=AUTHOR)
    )
    app.register_blueprint(locations_blueprint(service))
    response = app.test_client().get(path)
    assert response.status_code == 200
    assert response.json == {"items": [expected]}
    session.scalars.assert_called_once()
    query = session.scalars.call_args.args[0]
    assert query.get_final_froms() == [model.__table__]


@pytest.mark.parametrize("catalog", ["fish_species", "tags"])
def test_catalog_rechecks_role_before_reading(catalog):
    service, uow, *_ = wired()
    uow.users.account.return_value.role = "fisher"
    with pytest.raises(Forbidden):
        getattr(service, catalog)(AUTHOR)
    uow.locations.fish_species.assert_not_called()
    uow.locations.tags.assert_not_called()


@pytest.mark.parametrize(
    "value", ["01", "0", "+1", "١", str(2**64), 2**64, -1, True, 1.0]
)
def test_location_rejects_invalid_species_ids(value):
    with pytest.raises(MarshmallowValidationError) as error:
        LocationSchema(partial=True).load({"target_species_ids": [value]})
    assert "target_species_ids" in error.value.messages


def test_location_accepts_integer_and_canonical_string_species_ids():
    data = LocationSchema(partial=True).load(
        {"target_species_ids": [1, "9007199254740993", str(2**64 - 1)]}
    )
    assert data["target_species_ids"] == [1, 9007199254740993, 2**64 - 1]


def location_input(**changes):
    values = dict(
        name="River spot",
        latitude=Decimal("44.8"),
        longitude=Decimal("20.4"),
        water_type="river",
        target_species_ids=[1],
        recommended_season="spring",
        recommended_time_of_day="morning",
        duration_minutes=120,
        difficulty="beginner",
        recommended_fisher_count=2,
        equipment_bait="bait",
        technique_steps="cast",
        tag_codes=["free"],
    )
    values.update(changes)
    return values


def test_create_requires_author_and_processes_image_before_opening_sql_uow():
    service, uow, processor, invalidate, _, events = wired()
    service.create_location(AUTHOR, location_input(), b"uploaded bytes")
    processor.assert_called_once_with(b"uploaded bytes")
    uow.users.account.assert_called_once_with(AUTHOR, lock=True)
    uow.locations.create_location.assert_called_once()
    uow.commit.assert_called_once()
    assert events == [RankingChange.LOCATION]

    fisher_service, fisher_uow, fisher_processor, _, _, _ = wired(actor=FISHER)
    with pytest.raises(Forbidden):
        fisher_service.create_location(FISHER, location_input(), b"image")
    fisher_uow.__enter__.assert_not_called()
    fisher_processor.assert_not_called()


def test_invalid_location_domain_values_are_validation_errors():
    service, uow, processor, _, _, _ = wired()
    with pytest.raises(ValidationError):
        service.create_location(
            AUTHOR,
            location_input(latitude=Decimal("91")),
            b"uploaded bytes",
        )
    processor.assert_not_called()
    uow.__enter__.assert_not_called()


def test_storage_limits_are_validation_errors_on_create_and_update():
    service, uow, processor, _, _, _ = wired()
    with pytest.raises(ValidationError) as create_error:
        service.create_location(
            AUTHOR, location_input(recommended_season="s" * 101), b"image"
        )
    assert "recommended_season" in create_error.value.fields
    processor.assert_not_called()
    uow.__enter__.assert_not_called()

    with pytest.raises(ValidationError) as update_error:
        service.update_location(AUTHOR, "100", {"duration_minutes": 2**31})
    assert "duration_minutes" in update_error.value.fields
    uow.locations.update_location.assert_not_called()
    uow.commit.assert_not_called()


def test_storage_limits_return_field_errors_over_http():
    service, uow, processor, _, _, _ = wired()
    app = Flask(__name__)
    register_error_handlers(app)
    app.extensions["authentication"] = SimpleNamespace(
        current=lambda: SimpleNamespace(user=AUTHOR)
    )
    app.register_blueprint(locations_blueprint(service))

    with app.test_client() as client:
        create = client.post(
            "/locations",
            data={
                "data": json.dumps(
                    location_input(recommended_season="s" * 101), default=str
                ),
                "image": (BytesIO(b"image"), "image.png", "image/png"),
            },
        )
        update = client.patch("/locations/100", json={"duration_minutes": 2**31})

    assert create.status_code == 422
    assert "recommended_season" in create.json["error"]["fields"]
    assert update.status_code == 422
    assert "duration_minutes" in update.json["error"]["fields"]
    processor.assert_not_called()
    uow.locations.create_location.assert_not_called()
    uow.locations.update_location.assert_not_called()
    uow.commit.assert_not_called()


@pytest.mark.parametrize(
    ("author_id", "queued", "expected"),
    [
        (None, None, False),
        (42, None, True),
        (42, "job-1", True),
    ],
)
def test_comment_response_distinguishes_orphan_from_failed_enqueue(
    author_id, queued, expected
):
    service, uow, _, _, _, _ = wired(actor=FISHER)
    comment = LocationComment(
        "1", "43", "Fisher", "Title", "Body", datetime(2026, 1, 1), False
    )
    uow.locations.create_comment.return_value = (comment, author_id)
    service._enqueue_comment_email.return_value = queued
    app = Flask(__name__)
    register_error_handlers(app)
    app.extensions["authentication"] = SimpleNamespace(
        current=lambda: SimpleNamespace(user=FISHER)
    )
    app.register_blueprint(locations_blueprint(service))

    response = app.test_client().post(
        "/locations/100/comments", json={"title": "Title", "body": "Body"}
    )

    assert response.status_code == 201
    assert response.json["email_expected"] is expected
    assert response.json["email_queued"] is (queued is not None)
    uow.commit.assert_called_once()
    if author_id is None:
        service._enqueue_comment_email.assert_not_called()
    else:
        service._enqueue_comment_email.assert_called_once_with(1)


def test_comment_is_committed_before_enqueue_callback():
    service, uow, _, _, _, _ = wired(actor=FISHER)
    uow.locations.create_comment.return_value = (
        LocationComment(
            "1", "43", "Fisher", "Title", "Body", datetime(2026, 1, 1), False
        ),
        42,
    )
    order = []
    uow.commit.side_effect = lambda: order.append("commit")
    service._enqueue_comment_email.side_effect = lambda _comment_id: (
        order.append("enqueue") or "job-1"
    )

    service.create_comment(FISHER, "100", "Title", "Body")

    assert order == ["commit", "enqueue"]


def test_comment_is_not_enqueued_when_commit_fails():
    service, uow, _, _, _, _ = wired(actor=FISHER)
    uow.locations.create_comment.return_value = (
        LocationComment(
            "1", "43", "Fisher", "Title", "Body", datetime(2026, 1, 1), False
        ),
        42,
    )
    uow.commit.side_effect = RuntimeError("commit failed")

    with pytest.raises(RuntimeError, match="commit failed"):
        service.create_comment(FISHER, "100", "Title", "Body")

    service._enqueue_comment_email.assert_not_called()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (OperationalError("COMMIT", {}, Exception("database down")), Unavailable),
        (TimeoutError("timeout"), Unavailable),
        (IntegrityError("COMMIT", {}, Exception("constraint")), Conflict),
    ],
)
def test_locations_uow_translates_commit_errors_and_closes_session(failure, expected):
    session = MagicMock()
    session.commit.side_effect = failure
    with pytest.raises(expected):
        with SqlAlchemyLocationsUnitOfWork(lambda: session) as uow:
            uow.commit()
    session.close.assert_called_once()


@pytest.mark.parametrize(
    "path",
    ["/locations", "/me/favorites", "/me/following", "/locations/100/comments"],
)
def test_pagination_rejects_out_of_range_values_and_accepts_boundaries(path):
    service, uow, _, _, _, _ = wired(actor=FISHER)
    maximum_page = (2**63 - 1) // 100 + 1
    uow.locations.list_locations.return_value = LocationPage((), maximum_page, 100, 0)
    uow.locations.favorites.return_value = LocationPage((), maximum_page, 100, 0)
    uow.locations.followed_locations.return_value = LocationPage(
        (), maximum_page, 100, 0
    )
    uow.locations.list_comments.return_value = CommentPage((), maximum_page, 100, 0)
    app = Flask(__name__)
    register_error_handlers(app)
    app.extensions["authentication"] = SimpleNamespace(
        current=lambda: SimpleNamespace(user=FISHER)
    )
    app.register_blueprint(locations_blueprint(service))

    with app.test_client() as client:
        for query in (
            "page=0",
            f"page={maximum_page + 1}",
            f"page={'9' * 5000}",
            f"page_size={'9' * 5000}",
        ):
            response = client.get(f"{path}?{query}")
            assert response.status_code == 422
            assert response.json["error"]["code"] == "validation_error"

        assert (
            client.get(f"{path}?page={maximum_page}&page_size=100").status_code == 200
        )
        assert client.get(f"{path}?page={'0' * 5000}1").status_code == 200


def test_locations_uow_commit_succeeds_normally():
    session = MagicMock()
    with SqlAlchemyLocationsUnitOfWork(lambda: session) as uow:
        uow.commit()
    session.commit.assert_called_once()
    session.close.assert_called_once()


def test_follow_is_independent_from_favorites_and_requires_interaction_role():
    service, uow, _, invalidate, _, _ = wired(actor=FISHER)
    service.set_follow(FISHER, "100", True)
    uow.users.account.assert_called_with(FISHER, lock=True)
    uow.locations.set_follow.assert_called_once_with(100, 43, True)
    uow.locations.set_favorite.assert_not_called()
    uow.commit.assert_called_once()
    invalidate.assert_not_called()

    admin_service, admin_uow, _, _, _, _ = wired(actor=ADMIN)
    with pytest.raises(Forbidden):
        admin_service.set_follow(ADMIN, "100", True)
    admin_uow.__enter__.assert_not_called()


def test_follow_persistence_is_idempotent():
    session = MagicMock()
    repository = SqlAlchemyLocations(session)
    session.get.return_value = None
    assert repository.set_follow(100, 43, True) is True
    created = session.add.call_args.args[0]
    assert isinstance(created, Follow)
    assert (created.user_id, created.location_id) == (43, 100)
    session.get.return_value = created
    assert repository.set_follow(100, 43, True) is False
    assert repository.set_follow(100, 43, False) is True
    session.delete.assert_called_once_with(created)
    session.get.return_value = None
    assert repository.set_follow(100, 43, False) is False


def test_rating_and_favorite_invalidations_follow_only_real_committed_changes():
    service, uow, _, _, _, events = wired(
        actor=FISHER, location=summary(author_id="42")
    )
    service.rate_location(FISHER, "100", 4)
    assert events == [RankingChange.RATING]

    uow.locations.get_location.return_value = summary(author_id="42")
    service.set_favorite(FISHER, "100", True)
    assert events == [RankingChange.RATING, RankingChange.FAVORITE]

    no_change, no_change_uow, _, _, _, no_change_events = wired(
        actor=FISHER, location=summary(author_id="42"), changed=False
    )
    no_change.rate_location(FISHER, "100", 4)
    no_change.set_favorite(FISHER, "100", True)
    assert no_change_uow.commit.call_count == 2
    assert no_change_events == []


def test_owner_cannot_rate_own_location_and_admin_only_deletes_orphans():
    self_service, self_uow, _, _, _, self_events = wired(
        actor=AUTHOR, location=summary(author_id=AUTHOR.id)
    )
    with pytest.raises(Forbidden):
        self_service.rate_location(AUTHOR, "100", 5)
    self_uow.locations.set_rating.assert_not_called()
    assert self_events == []

    admin_service, admin_uow, _, _, _, admin_events = wired(
        actor=ADMIN, location=summary(author_id=None)
    )
    admin_service.delete_location(ADMIN, "100")
    admin_uow.locations.delete_location.assert_called_once_with(100)
    admin_uow.commit.assert_called_once()
    assert admin_events == [RankingChange.LOCATION]

    author_owned, owned_uow, _, _, _, _ = wired(
        actor=ADMIN, location=summary(author_id="42")
    )
    with pytest.raises(Forbidden):
        author_owned.delete_location(ADMIN, "100")
    owned_uow.locations.delete_location.assert_not_called()


def test_popular_cache_keeps_only_ordered_ids_and_reloads_viewer_flags():
    service, uow, _, _, cache, _ = wired(
        actor=FISHER, location=summary(author_id="42", is_favorite=True)
    )
    uow.locations.popular_location_ids.return_value = ["100"]
    uow.locations.locations_by_ids.return_value = [
        summary(author_id="42", is_favorite=True)
    ]

    locations = service.popular_locations(FISHER)

    cache.get_or_load.assert_called_once()
    assert cache.get_or_load.call_args.args[0] is Ranking.LOCATIONS
    uow.locations.locations_by_ids.assert_called_once_with(43, (100,))
    assert locations[0].is_favorite is True
    assert locations[0].can_edit is False
    assert locations[0].can_rate is True


@pytest.mark.parametrize("value", ["0", "01", "+1", "-1", "1.0", "１２", str(2**64)])
def test_invalid_location_ids_keep_route_and_cache_errors_separate(value):
    service, uow, _, _, _, _ = wired(actor=FISHER)
    with pytest.raises(NotFound):
        service.get_location(FISHER, value)
    uow.locations.get_location.assert_not_called()

    uow.locations.popular_location_ids.return_value = [value]
    with pytest.raises(RuntimeError, match="malformed"):
        service.popular_locations(FISHER)
    uow.locations.locations_by_ids.assert_not_called()


def test_update_invalidates_only_after_successful_commit():
    service, uow, _, _, _, events = wired()
    uow.locations.update_location.return_value = summary(name="Changed")
    service.update_location(AUTHOR, "100", {"name": "Changed"})
    assert uow.commit.call_count == 1
    assert events == [RankingChange.LOCATION]

    failed, failed_uow, _, _, _, failed_events = wired()
    failed_uow.commit.side_effect = RuntimeError("commit failed")
    with pytest.raises(RuntimeError):
        failed.update_location(AUTHOR, "100", {"name": "Changed"})
    assert failed_events == []


@pytest.mark.parametrize(
    ("method", "args", "event"),
    [
        ("rate_location", (4,), RankingChange.RATING),
        ("set_favorite", (True,), RankingChange.FAVORITE),
        ("set_follow", (True,), None),
    ],
)
def test_interaction_response_is_read_before_commit(method, args, event):
    service, uow, _, _, _, events = wired(actor=FISHER)
    uow.locations.get_location.side_effect = [summary(), RuntimeError("read failed")]
    with pytest.raises(RuntimeError, match="read failed"):
        getattr(service, method)(FISHER, "100", *args)
    uow.commit.assert_not_called()
    assert events == []


@pytest.mark.parametrize(
    ("method", "args", "event"),
    [
        ("rate_location", (4,), RankingChange.RATING),
        ("set_favorite", (True,), RankingChange.FAVORITE),
        ("set_follow", (True,), None),
    ],
)
def test_interaction_response_is_prepared_and_change_invalidated_after_commit(
    method, args, event
):
    service, uow, _, _, _, events = wired(actor=FISHER)
    result = summary(is_favorite=True, is_following=True, my_rating=4)
    uow.locations.get_location.side_effect = [summary(), result]
    order = []
    uow.commit.side_effect = lambda: order.append("commit")
    invalidate = service._invalidate
    service._invalidate = lambda change: (
        order.append("invalidate") or invalidate(change)
    )

    response = getattr(service, method)(FISHER, "100", *args)

    assert response.is_favorite is True
    assert response.is_following is True
    assert response.my_rating == 4
    assert uow.locations.get_location.call_count == 2
    assert uow.commit.call_count == 1
    assert order == (["commit", "invalidate"] if event is not None else ["commit"])
    assert events == ([] if event is None else [event])


def test_update_rejects_unauthorized_image_before_processing():
    service, uow, processor, _, _, _ = wired(actor=FISHER)

    with pytest.raises(Forbidden):
        service.update_location(FISHER, "100", {"name": "Changed"}, b"image")

    processor.assert_not_called()
    uow.locations.update_location.assert_not_called()
    uow.commit.assert_not_called()


def test_update_rechecks_image_permission_under_lock_after_processing():
    service, uow, processor, _, _, _ = wired(actor=AUTHOR)
    uow.locations.get_location.side_effect = [
        summary(author_id=AUTHOR.id),
        summary(author_id="another-author"),
    ]

    with pytest.raises(Forbidden):
        service.update_location(AUTHOR, "100", {"name": "Changed"}, b"image")

    processor.assert_called_once_with(b"image")
    uow.locations.update_location.assert_not_called()
    uow.commit.assert_not_called()
