"""The complete Box 6 egg queue (badge and roulette eggs) for Launcher 0.26.24+."""

from app.repositories.supabase.badge_eggs import SupabaseBadgeEggRepository


class SupabaseRewardEggRepository(SupabaseBadgeEggRepository):
    rpc_name = "api_reward_egg_operation"
