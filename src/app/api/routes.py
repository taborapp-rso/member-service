"""HTTP routes of the Member Service."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    ExpectedMemberCreate,
    ExpectedMemberOut,
    ExpectedMemberPage,
    ImportResult,
    MemberCreate,
    MemberOut,
    MemberPage,
    MemberReview,
    MemberStatusOut,
    MemberUpdate,
)
from app.application.members import MemberService, ProfileInput
from app.core.errors import ApiError, error_responses
from app.core.features import FeatureFlags
from app.core.security import CurrentUser, get_current_user, require_role
from app.domain.models import MemberStatus
from app.infrastructure.db import get_session
from app.infrastructure.keycloak_admin import KeycloakAdminClient, get_identity_provider
from app.infrastructure.repositories import SqlExpectedMemberRepository, SqlMemberRepository

FEATURE_DEFAULTS = {"profile_registration_enabled": True}
flags = FeatureFlags("", FEATURE_DEFAULTS)  # replaced in main.create_app()


def get_flags() -> FeatureFlags:
    return flags


def get_member_service(
    session: AsyncSession = Depends(get_session),
    identity: KeycloakAdminClient = Depends(get_identity_provider),
) -> MemberService:
    return MemberService(SqlMemberRepository(session), SqlExpectedMemberRepository(session), identity)


Service = Annotated[MemberService, Depends(get_member_service)]
User = Annotated[CurrentUser, Depends(get_current_user)]
Admin = Annotated[CurrentUser, Depends(require_role("admin"))]
Limit = Annotated[int, Query(ge=1, le=200, description="Največje število zapisov")]
Offset = Annotated[int, Query(ge=0, description="Odmik od začetka seznama")]

members = APIRouter(prefix="/api/members", tags=["members"])
expected = APIRouter(prefix="/api/expected-members", tags=["expected-members"])
internal = APIRouter(prefix="/internal", tags=["internal"])


# --- own profile ---------------------------------------------------------------------------


@members.post(
    "/me",
    response_model=MemberOut,
    status_code=201,
    summary="Ustvari profil prijavljenega uporabnika",
    description=(
        "Ustvari profil s statusom `PENDING` za uporabnika iz žetona. Ime in priimek se primerjata s "
        "seznamom pričakovanih članov (neobčutljivo na velike črke in šumnike); če ujemanja ni, se "
        "nastavi `needs_review=true`."
    ),
    responses=error_responses(401, 409, 422, 503, e409="Profil za tega uporabnika že obstaja.",
                              e503="Registracija profilov je začasno izklopljena."),
)
async def create_my_profile(
    body: MemberCreate, user: User, service: Service, feature_flags: FeatureFlags = Depends(get_flags)
) -> MemberOut:
    if not feature_flags.is_enabled("profile_registration_enabled"):
        raise ApiError(503, "registration_disabled", "Registracija profilov je začasno izklopljena.")
    member = await service.create_profile(
        sub=user.sub,
        token_first_name=user.first_name,
        token_last_name=user.last_name,
        token_email=user.email,
        data=ProfileInput(**body.model_dump()),
    )
    return MemberOut.model_validate(member)


@members.get(
    "/me",
    response_model=MemberOut,
    summary="Moj profil",
    description="Vrne profil prijavljenega uporabnika. 404, če profil še ni ustvarjen.",
    responses=error_responses(401, 404, e404="Profil še ne obstaja."),
)
async def get_my_profile(user: User, service: Service) -> MemberOut:
    return MemberOut.model_validate(await service.get_by_sub(user.sub))


@members.patch(
    "/me",
    response_model=MemberOut,
    summary="Uredi moj profil",
    description="Posodobi samo poslana polja lastnega profila.",
    responses=error_responses(401, 404, 422, e404="Profil še ne obstaja."),
)
async def update_my_profile(body: MemberUpdate, user: User, service: Service) -> MemberOut:
    member = await service.update_profile(user.sub, body.model_dump(exclude_unset=True))
    return MemberOut.model_validate(member)


# --- administration ------------------------------------------------------------------------


@members.get(
    "/export.csv",
    summary="Izvoz članov v CSV",
    description="Vrne vse člane kot datoteko CSV (ločilo `;`, UTF-8 z BOM).",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"example": "ime;priimek;e-posta;...\nŽiga;Čuš;..."}}},
               **error_responses(401, 403)},
)
async def export_members(_: Admin, service: Service) -> Response:
    content = await service.export_csv()
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="clani.csv"'},
    )


@members.get(
    "",
    response_model=MemberPage,
    summary="Seznam članov",
    description="Seznam registriranih članov s filtri in paginacijo. Samo za administratorje.",
    responses=error_responses(401, 403, 422),
)
async def list_members(
    _: Admin,
    service: Service,
    status: Annotated[MemberStatus | None, Query(description="Filter po statusu")] = None,
    needs_review: Annotated[bool | None, Query(description="Samo označeni za pregled")] = None,
    q: Annotated[str | None, Query(description="Iskanje po imenu, priimku ali e-pošti")] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> MemberPage:
    items, total = await service.list_members(
        status=status, needs_review=needs_review, q=q, limit=limit, offset=offset
    )
    return MemberPage(items=[MemberOut.model_validate(m) for m in items], total=total,
                      limit=limit, offset=offset)


@members.post(
    "/{member_id}/approve",
    response_model=MemberOut,
    summary="Potrdi člana",
    description=(
        "Nastavi status `ACTIVE` in članu prek Keycloak Admin API dodeli vlogo `clan`. Če Keycloak ni "
        "dosegljiv (po ponovnih poskusih), vrne 503 in status ostane nespremenjen."
    ),
    responses=error_responses(401, 403, 404, 409, 503, e409="Član je že potrjen.",
                              e503="Keycloak trenutno ni dosegljiv."),
)
async def approve_member(member_id: UUID, _: Admin, service: Service) -> MemberOut:
    return MemberOut.model_validate(await service.approve(member_id))


@members.post(
    "/{member_id}/reject",
    response_model=MemberOut,
    summary="Zavrni registracijo",
    description="Nastavi status `REJECTED`.",
    responses=error_responses(401, 403, 404, 409),
)
async def reject_member(member_id: UUID, _: Admin, service: Service) -> MemberOut:
    return MemberOut.model_validate(await service.reject(member_id))


@members.patch(
    "/{member_id}/review",
    response_model=MemberOut,
    summary="Označi pregled registracije",
    description="Nastavi zastavico `needs_review` in opombo pregleda.",
    responses=error_responses(401, 403, 404, 422),
)
async def review_member(member_id: UUID, body: MemberReview, _: Admin, service: Service) -> MemberOut:
    return MemberOut.model_validate(await service.review(member_id, body.model_dump(exclude_unset=True)))


# --- expected members ----------------------------------------------------------------------


@expected.get(
    "",
    response_model=ExpectedMemberPage,
    summary="Seznam pričakovanih članov",
    description="Seznam oseb, ki jih rod pričakuje med registracijami.",
    responses=error_responses(401, 403),
)
async def list_expected(
    _: Admin, service: Service, limit: Limit = 50, offset: Offset = 0
) -> ExpectedMemberPage:
    items, total = await service.list_expected(limit=limit, offset=offset)
    return ExpectedMemberPage(items=[ExpectedMemberOut.model_validate(e) for e in items], total=total,
                              limit=limit, offset=offset)


@expected.post(
    "",
    response_model=ExpectedMemberOut,
    status_code=201,
    summary="Dodaj pričakovanega člana",
    description="Doda osebo na seznam pričakovanih članov.",
    responses=error_responses(401, 403, 422),
)
async def add_expected(body: ExpectedMemberCreate, _: Admin, service: Service) -> ExpectedMemberOut:
    item = await service.add_expected(body.first_name, body.last_name, body.note)
    return ExpectedMemberOut.model_validate(item)


@expected.post(
    "/import",
    response_model=ImportResult,
    summary="Uvozi pričakovane člane iz CSV",
    description=(
        "Datoteka CSV (ločilo `,` ali `;`) z glavo `first_name,last_name,note` oziroma "
        "`ime;priimek;opomba`. Osebe, ki so že na seznamu, se preskočijo."
    ),
    responses=error_responses(400, 401, 403, e400="CSV nima zahtevanih stolpcev."),
)
async def import_expected(
    _: Admin, service: Service, file: UploadFile = File(description="Datoteka CSV")
) -> ImportResult:
    raw = await file.read()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1250", errors="replace")
    imported, skipped = await service.import_expected(content)
    return ImportResult(imported=imported, skipped=skipped)


@expected.delete(
    "/{expected_id}",
    status_code=204,
    summary="Odstrani pričakovanega člana",
    description="Izbriše zapis s seznama pričakovanih članov.",
    responses=error_responses(401, 403, 404),
)
async def delete_expected(expected_id: UUID, _: Admin, service: Service) -> Response:
    await service.delete_expected(expected_id)
    return Response(status_code=204)


# --- internal (cluster-only, not routed through the gateway) --------------------------------


@internal.get(
    "/members/{sub}/status",
    response_model=MemberStatusOut,
    summary="Status člana (interno)",
    description=(
        "Kliče ga Event Service pred prijavo na dogodek. Pot ni izpostavljena prek prehoda; kljub temu "
        "zahteva veljaven JWT: žeton samega člana, administratorja ali storitvenega računa (vloga "
        "`service`)."
    ),
    responses=error_responses(401, 403, 404, e404="Profil za ta `sub` ne obstaja."),
)
async def member_status(sub: str, user: User, service: Service) -> MemberStatusOut:
    if user.sub != sub and not (user.has_role("admin") or user.has_role("service")):
        raise ApiError(403, "forbidden", "Nimate pravic za to dejanje.")
    member = await service.get_by_sub(sub)
    return MemberStatusOut(sub=member.keycloak_sub, status=member.status,
                           first_name=member.first_name, last_name=member.last_name)
