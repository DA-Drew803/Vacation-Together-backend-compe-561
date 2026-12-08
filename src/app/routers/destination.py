import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.dependencies import get_current_trip_member, get_itinerary_provider
from app.models.destination import DestinationCandidate
from app.models.member import TripMember
from app.schemas.destination import (
    CandidateResponse,
    CloseVotingRequest,
    VoteInput,
    VoteResponse,
    VotingProgress,
    VotingStateResponse,
)
from app.services import destination as destination_service
from app.services import itinerary as itinerary_service
from app.services import member as member_service
from app.services.ai_request_limit import AIRequestLimitExceeded, reserve_ai_request
from app.services.destination import (
    DestinationInvalidError,
    start_voting,
)
from app.services.openai_itinerary import OpenAIItineraryProvider
from app.services.places import fetch_photo, resolve_destination

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/trips/{trip_id}",
    tags=["destination"],
)


@router.get("/destination_candidates/{candidate_id}/photo")
def read_candidate_photo(
    trip_id: Annotated[str, Path()],
    candidate_id: Annotated[str, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> Response:
    del current_member
    try:
        trip_uuid = uuid.UUID(trip_id)
        candidate_uuid = uuid.UUID(candidate_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Candidate photo unavailable"
        ) from None
    candidate = db.scalar(
        select(DestinationCandidate)
        .where(
            DestinationCandidate.id == candidate_uuid,
            DestinationCandidate.trip_id == trip_uuid,
        )
        .options(selectinload(DestinationCandidate.destination))
    )
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Candidate photo unavailable"
        )
    place = resolve_destination(candidate.destination.name, candidate.destination.location)
    photo_name = place.get("photo_name") if place else None
    photo = fetch_photo(photo_name) if isinstance(photo_name, str) else None
    if photo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Candidate photo unavailable"
        )
    content, media_type = photo
    return Response(
        content, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"}
    )


def invalid_response(error: DestinationInvalidError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(error),
    )


def ai_limit_response(error: AIRequestLimitExceeded) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="AI request limit reached",
        headers={"Retry-After": str(error.retry_after)},
    )


@router.get(
    "/destination_candidates",
    response_model=list[CandidateResponse],
)
def read_destination_candidates(
    trip_id: Annotated[str, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> list[dict]:
    try:
        candidates = destination_service.get_frozen_candidates_for_trip(
            db,
            trip_id,
        )

        return [
            destination_service.serialize_candidate_contract(candidate) for candidate in candidates
        ]

    except DestinationInvalidError as error:
        raise invalid_response(error) from error


@router.post(
    "/destination_candidates/generate",
    response_model=list[CandidateResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_destination_candidates(
    trip_id: Annotated[uuid.UUID, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
    provider: Annotated[OpenAIItineraryProvider | None, Depends(get_itinerary_provider)],
) -> list[dict]:
    try:
        if provider is not None:
            reserve_ai_request(db, current_member.user_id)
            db.commit()
        candidates = destination_service.generate_candidates(db, trip_id, provider)
        return [
            destination_service.serialize_candidate_contract(candidate) for candidate in candidates
        ]
    except (DestinationInvalidError, member_service.MemberConflictError) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except AIRequestLimitExceeded as error:
        raise ai_limit_response(error) from error


@router.get(
    "/votes/me",
    response_model=VoteResponse,
)
def read_my_ballot(
    trip_id: Annotated[str, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> dict:
    try:
        votes = destination_service.get_votes_for_member(
            db,
            trip_id,
            current_member.id,
        )

        return destination_service.serialize_vote_contract(votes, current_member.id)

    except DestinationInvalidError as error:
        raise invalid_response(error) from error


@router.put(
    "/votes/me",
    response_model=VoteResponse,
)
def update_my_ballot(
    trip_id: Annotated[str, Path()],
    ballot: VoteInput,
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> dict:
    try:
        votes = destination_service.update_ballot(
            db,
            trip_id,
            current_member.id,
            [ballot.candidate_id],
        )

        return destination_service.serialize_vote_contract(votes, current_member.id)

    except DestinationInvalidError as error:
        raise invalid_response(error) from error


@router.get("/voting_state", response_model=VotingProgress)
def read_voting_state(
    trip_id: Annotated[uuid.UUID, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> dict:
    del current_member
    return destination_service.get_voting_progress(db, trip_id)


@router.post("/voting/start", response_model=VotingStateResponse)
def begin_voting(
    trip_id: Annotated[str, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
) -> dict:
    try:
        members = member_service.list_members(
            db,
            current_member.trip_id,
            current_member.user_id,
        )

        eligible_member_ids = [member.id for member, _user in members if member.voting_eligible]

        state = start_voting(
            db,
            trip_id,
            eligible_member_ids,
        )

        return {
            "trip_id": state.trip_id,
            "status": state.status,
            "selected_candidate_id": state.selected_candidate_id,
        }

    except DestinationInvalidError as error:
        raise invalid_response(error) from error


@router.post("/voting/close", response_model=VotingStateResponse)
def finish_voting(
    trip_id: Annotated[str, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
    provider: Annotated[OpenAIItineraryProvider | None, Depends(get_itinerary_provider)],
    request: CloseVotingRequest | None = None,
) -> dict:
    try:
        del request
        state = _close_voting_and_trigger_itinerary(
            db, trip_id, current_member.id, current_member.user_id, provider
        )
        return {
            "trip_id": state.trip_id,
            "status": state.status,
            "selected_candidate_id": state.selected_candidate_id,
        }
    except DestinationInvalidError as error:
        raise invalid_response(error) from error
    except AIRequestLimitExceeded as error:
        raise ai_limit_response(error) from error


@router.post("/votes/close", response_model=VotingProgress)
def close_votes(
    trip_id: Annotated[uuid.UUID, Path()],
    db: Annotated[Session, Depends(get_db)],
    current_member: Annotated[TripMember, Depends(get_current_trip_member)],
    provider: Annotated[OpenAIItineraryProvider | None, Depends(get_itinerary_provider)],
) -> dict:
    try:
        _close_voting_and_trigger_itinerary(
            db, trip_id, current_member.id, current_member.user_id, provider
        )
        return destination_service.get_voting_progress(db, trip_id)
    except DestinationInvalidError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except AIRequestLimitExceeded as error:
        raise ai_limit_response(error) from error


def _close_voting_and_trigger_itinerary(
    db: Session,
    trip_id: uuid.UUID,
    member_id: uuid.UUID,
    user_id: uuid.UUID,
    provider: OpenAIItineraryProvider | None,
):
    """Commit voting before best-effort initial itinerary generation."""
    state = destination_service.close_voting(
        db, trip_id, member_id, quota_user_id=user_id if provider is not None else None
    )
    if provider is None:
        return state

    try:
        context = itinerary_service.build_trip_context(db, trip_id)
        itinerary_service.generate_and_persist_initial_itinerary(db, context, provider)
    except Exception:
        db.rollback()
        logger.exception("Initial itinerary generation failed after voting closed: %s", trip_id)
    return state
