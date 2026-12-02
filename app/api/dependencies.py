from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.api.announcer import create_announcer
from app.api.config import APIConfig
from app.api.ports import (
    AccessTokenVerifierPort,
    SessionRefreshPort,
    TrainerPrincipalRepository,
)
from app.api.rate_limit import InMemoryWindowRateLimiter, RateLimiter
from app.auth.ports import TrainerAuthRepository
from app.auth.service import PinAuthBridge
from app.repositories.protocols import (
    NormalPurchaseRepository,
    PromotionalPurchaseRepository,
    TeamLockMutationRepository,
    RedemptionMutationRepository,
)
from app.repositories.supabase.season_admin import SeasonAdminRepository
from app.repositories.supabase.matchdays import MatchdayRepository
from app.repositories.supabase.participant_status import ParticipantStatusRepository
from app.repositories.supabase.season_lifecycle import SeasonLifecycleRepository
from app.repositories.supabase.trials import TrialRepository
from app.repositories.supabase.cups import CupRepository
from app.repositories.supabase.frontend_reads import FrontendReadRepository
from app.repositories.supabase.wipe_revivals import WipeRevivalsRepository


@dataclass(frozen=True)
class ApiContainer:
    auth_bridge: PinAuthBridge | None = None
    session_refresher: SessionRefreshPort | None = None
    token_verifier: AccessTokenVerifierPort | None = None
    trainer_repository: TrainerAuthRepository | None = None
    principal_repository: TrainerPrincipalRepository | None = None
    rate_limiter: RateLimiter | None = None
    team_lock_repository: TeamLockMutationRepository | None = None
    purchase_repository: NormalPurchaseRepository | None = None
    promotional_purchase_repository: PromotionalPurchaseRepository | None = None
    redemption_repository: RedemptionMutationRepository | None = None
    item_use_repository: object | None = None
    item_use_transport: object | None = None
    transfer_integration: object | None = None
    season_admin_repository: SeasonAdminRepository | None = None
    matchday_repository: MatchdayRepository | None = None
    participant_status_repository: ParticipantStatusRepository | None = None
    season_lifecycle_repository: SeasonLifecycleRepository | None = None
    trial_repository: TrialRepository | None = None
    cup_repository: CupRepository | None = None
    frontend_read_repository: FrontendReadRepository | None = None
    wipe_revivals_repository: WipeRevivalsRepository | None = None
    launcher_repository: object | None = None
    save_ingestion: object | None = None
    personal_saves: object | None = None
    account_service: object | None = None
    incident_repository: object | None = None
    announcer: object | None = None
    item_delivery_repository: object | None = None
    training_service: object | None = None
    item_correction_service: object | None = None
    replay_service: object | None = None
    badge_egg_service: object | None = None
    roulette_service: object | None = None
    reward_egg_service: object | None = None
    save_audit: object | None = None
    save_audit_repository: object | None = None


def get_api_container(request: Request) -> ApiContainer:
    return request.app.state.api_container


def create_default_container(config: APIConfig | None = None) -> ApiContainer:
    config = config or APIConfig.from_env()
    rate_limiter = InMemoryWindowRateLimiter(
        limit=config.pin_login_limit,
        window_seconds=config.pin_login_window_seconds,
    )
    auth_client = None
    trainer_repo = None
    team_lock_repo = None
    purchase_repo = None
    redemption_repo = None
    item_delivery_repo = None
    item_use_repo = None
    item_use_transport = None
    transfer_integration = None
    season_admin_repo = None
    matchday_repo = None
    participant_status_repo = None
    season_lifecycle_repo = None
    trial_repo = None
    cup_repo = None
    read_repo = None
    wipe_repo = None
    launcher_repo = None
    save_ingestion = None
    personal_saves = None
    training_service = None
    item_correction_service = None
    replay_service = None
    badge_egg_service = None
    roulette_service = None
    reward_egg_service = None
    save_audit = None
    save_audit_repo = None
    accounts = None

    if config.supabase_url and config.supabase_anon_key:
        from app.auth.supabase_adapter import SupabaseAuthClient

        auth_client = SupabaseAuthClient.from_url_key(
            config.supabase_url, config.supabase_anon_key
        )

    if config.supabase_url and config.supabase_service_role_key:
        from app.api.supabase_repository import SupabaseTrainerAuthRepository

        trainer_repo = SupabaseTrainerAuthRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.http import create_client
        from app.auth.accounts import AccountService
        from app.auth.supabase_adapter import SupabaseAuthClient
        from app.repositories.supabase.accounts import (
            SupabaseAccountRepository,
            SupabaseAccountAuth,
        )

        # Session guards depend on persisted account state, not on the presence
        # of a PIN derivation key. A missing/retired pepper must never remove them.
        account_client = create_client(
            config.supabase_url, config.supabase_service_role_key
        )
        if config.roulette_enabled:
            from app.application.roulette import RouletteService
            from app.repositories.supabase.roulette import SupabaseRouletteRepository

            roulette_service = RouletteService(SupabaseRouletteRepository(account_client))
        accounts = AccountService(
            SupabaseAccountRepository(account_client),
            SupabaseAccountAuth(
                account_client.auth.admin,
                lambda: SupabaseAuthClient.from_url_key(
                    config.supabase_url, config.supabase_anon_key
                ),
            ),
            pepper=config.auth_pin_pepper,
            enabled=False,
        )
        if config.credential_keyring is not None:
            from app.auth.versioned_accounts import VersionedAccountService

            accounts = VersionedAccountService(
                accounts.repository,
                accounts.auth,
                keyring=config.credential_keyring,
                enabled=config.account_management_enabled,
                access_code=config.registration_access_code,
                bootstrap_hash=config.registration_bootstrap_hash,
            )
        from app.repositories.supabase.team_locks import SupabaseTeamLockRepository

        team_lock_repo = SupabaseTeamLockRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.normal_purchases import (
            SupabaseNormalPurchaseRepository,
        )

        purchase_repo = SupabaseNormalPurchaseRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.redemptions import SupabaseRedemptionRepository

        redemption_repo = SupabaseRedemptionRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.item_delivery import SupabaseItemDeliveryRepository

        item_delivery_repo = SupabaseItemDeliveryRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.item_use import SupabaseItemUseRepository

        item_use_repo = SupabaseItemUseRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.season_admin import SupabaseSeasonAdminRepository

        season_admin_repo = SupabaseSeasonAdminRepository.from_url_key(
            config.supabase_url,
            config.supabase_service_role_key,
        )
        from app.repositories.supabase.matchdays import SupabaseMatchdayRepository

        matchday_repo = SupabaseMatchdayRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.participant_status import (
            SupabaseParticipantStatusRepository,
        )

        participant_status_repo = SupabaseParticipantStatusRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.season_lifecycle import (
            SupabaseSeasonLifecycleRepository,
        )

        season_lifecycle_repo = SupabaseSeasonLifecycleRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.trials import SupabaseTrialRepository

        trial_repo = SupabaseTrialRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.cups import SupabaseCupRepository

        cup_repo = SupabaseCupRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.frontend_reads import (
            SupabaseFrontendReadRepository,
        )

        read_repo = SupabaseFrontendReadRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.application.replays import Replays
        from app.repositories.supabase.replays import SupabaseReplayRepository

        replay_service = Replays(SupabaseReplayRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key))
        from app.repositories.supabase.wipe_revivals import (
            SupabaseWipeRevivalsRepository,
        )

        wipe_repo = SupabaseWipeRevivalsRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        from app.repositories.supabase.launcher import SupabaseLauncherRepository

        launcher_repo = SupabaseLauncherRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        import os
        from pathlib import Path
        from app.application.save_ingestion import TrustedSaveIngestion
        from app.repositories.supabase.save_ingestion import (
            SupabaseSaveIngestionRepository,
        )
        from app.save_parser.adapter import PkhexProcessParser

        from app.repositories.supabase.save_audit import SupabaseSaveAuditRepository

        save_audit_repo = SupabaseSaveAuditRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )
        parser_path = os.environ.get("POKEAPP_SERVER_PARSER")
        if parser_path:
            from app.application.save_audit import SaveAudit
            from app.save_parser.writer import PkhexProcessWriter

            # Read-only native inspection; its own worker, never in a sync's path.
            save_audit = SaveAudit(save_audit_repo, PkhexProcessWriter(Path(parser_path)))
            save_ingestion = TrustedSaveIngestion(
                SupabaseSaveIngestionRepository.from_url_key(
                    config.supabase_url, config.supabase_service_role_key
                ),
                PkhexProcessParser(Path(parser_path)),
                after_registration=save_audit.enqueue,
            )
            from app.application.personal_saves import PersonalSaves
            from app.repositories.supabase.personal_saves import (
                SupabasePersonalSaveRepository,
            )

            personal_saves = PersonalSaves(
                SupabasePersonalSaveRepository.from_url_key(
                    config.supabase_url, config.supabase_service_role_key
                ),
                save_ingestion.parser,
            )
            from app.application.training import VirtualTraining
            from app.repositories.supabase.training import SupabaseTrainingRepository
            from app.save_parser.writer import PkhexProcessWriter

            training_service = VirtualTraining(
                SupabaseTrainingRepository(create_client(config.supabase_url, config.supabase_service_role_key)),
                save_ingestion.parser, PkhexProcessWriter(Path(parser_path)),
            )
            from app.application.item_corrections import ItemCorrections
            from app.repositories.supabase.item_corrections import SupabaseItemCorrectionRepository

            item_correction_service = ItemCorrections(
                SupabaseItemCorrectionRepository(create_client(config.supabase_url, config.supabase_service_role_key)),
                save_ingestion, PkhexProcessWriter(Path(parser_path)),
            )
            if config.badge_eggs_enabled:
                from app.application.badge_eggs import BadgeEggRewards
                from app.repositories.supabase.badge_eggs import SupabaseBadgeEggRepository
                from app.repositories.supabase.reward_eggs import SupabaseRewardEggRepository

                badge_egg_service = BadgeEggRewards(
                    SupabaseBadgeEggRepository(create_client(config.supabase_url, config.supabase_service_role_key)),
                    save_ingestion.parser, PkhexProcessWriter(Path(parser_path)),
                    after_registration=save_audit.enqueue,
                )
                # Launcher 0.26.24+ delivers badge AND roulette eggs through this
                # one queue, so it follows the egg switch, not the roulette's.
                reward_egg_service = BadgeEggRewards(
                    SupabaseRewardEggRepository(create_client(config.supabase_url, config.supabase_service_role_key)),
                    save_ingestion.parser, PkhexProcessWriter(Path(parser_path)),
                    after_registration=save_audit.enqueue,
                )
                reward_egg_service.slots = badge_egg_service.slots  # one native-work budget

    if (
        config.item_verification_transport_enabled
        and config.supabase_url
        and config.supabase_service_role_key
    ):
        from app.repositories.supabase.http import create_client
        from app.application.item_use_transport import ItemUseTransport
        from app.repositories.supabase.item_use_transport import (
            SupabaseItemUseTransport,
            PrivateItemUseBlobs,
        )

        client = create_client(config.supabase_url, config.supabase_service_role_key)
        item_use_transport = ItemUseTransport(
            SupabaseItemUseTransport(client),
            PrivateItemUseBlobs(client),
            allowed_trainers=config.item_verification_trainers,
        )

    if (
        config.transfer_engineering_enabled
        and config.supabase_url
        and config.supabase_service_role_key
    ):
        from app.application.transfer_integration import TransferIntegration
        from app.application.transfer_transport import TransferTransport
        from app.repositories.supabase.item_use_transport import PrivateItemUseBlobs
        from app.repositories.supabase.transfer import TransferRepository
        from app.repositories.supabase.http import create_client

        client = create_client(config.supabase_url, config.supabase_service_role_key)
        repository = TransferRepository(client)
        transfer_integration = TransferIntegration(
            repository,
            TransferTransport(repository, PrivateItemUseBlobs(client)),
            allowed_trainers=config.transfer_engineering_trainers,
        )

    incident_repo = None
    if (
        config.admin_incidents_enabled
        and config.supabase_url
        and config.supabase_service_role_key
    ):
        from app.repositories.supabase.incidents import SupabaseIncidentRepository

        incident_repo = SupabaseIncidentRepository.from_url_key(
            config.supabase_url, config.supabase_service_role_key
        )

    auth_bridge = None
    if (
        auth_client is not None
        and trainer_repo is not None
        and config.credential_keyring is not None
    ):
        auth_bridge = PinAuthBridge(
            trainers=trainer_repo,
            auth=auth_client,
            pepper="",
            credential_provider=accounts.credential,
        )

    return ApiContainer(
        auth_bridge=auth_bridge,
        session_refresher=auth_client,
        token_verifier=auth_client,
        trainer_repository=trainer_repo,
        principal_repository=trainer_repo,
        rate_limiter=rate_limiter,
        team_lock_repository=team_lock_repo,
        purchase_repository=purchase_repo,
        promotional_purchase_repository=purchase_repo,
        redemption_repository=redemption_repo,
        item_use_repository=item_use_repo,
        item_use_transport=item_use_transport,
        transfer_integration=transfer_integration,
        incident_repository=incident_repo,
        season_admin_repository=season_admin_repo,
        matchday_repository=matchday_repo,
        participant_status_repository=participant_status_repo,
        season_lifecycle_repository=season_lifecycle_repo,
        trial_repository=trial_repo,
        cup_repository=cup_repo,
        frontend_read_repository=read_repo,
        wipe_revivals_repository=wipe_repo,
        launcher_repository=launcher_repo,
        save_ingestion=save_ingestion,
        personal_saves=personal_saves,
        account_service=accounts,
        announcer=create_announcer(config),
        item_delivery_repository=item_delivery_repo,
        training_service=training_service,
        item_correction_service=item_correction_service,
        replay_service=replay_service,
        badge_egg_service=badge_egg_service,
        roulette_service=roulette_service,
        reward_egg_service=reward_egg_service,
        save_audit=save_audit,
        save_audit_repository=save_audit_repo,
    )
