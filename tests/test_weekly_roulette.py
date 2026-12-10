"""Synthetic catalogs only; this module defines no product prizes or odds."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.application.weekly_roulette import DrawRequest, PublicReward, Receipt, Ticket, WeeklyRouletteService
from app.domain.weekly_roulette import (Catalog, Reward, RewardReference, RouletteError,
    Tier, TierConfiguration, WeekPolicy, select, week_window)
from app.repositories.errors import PersistenceError
from app.repositories.supabase.weekly_roulette import SupabaseWeeklyRouletteRepository


def fixture_catalog(config_id=None):
    # Explicit fixture distribution, not proposed production percentages.
    return Catalog(config_id or str(uuid4()), tuple(TierConfiguration(tier, weight, (
        Reward('fixture.'+str(tier)+'.a', 'Synthetic '+str(tier)+' A', 1,
               RewardReference('fixture', str(tier)+'.a'), 'visuals/fixture.png'),
        Reward('fixture.'+str(tier)+'.b', 'Synthetic '+str(tier)+' B', 3,
               RewardReference('fixture', str(tier)+'.b')),
    )) for tier, weight in zip(Tier, (1000, 2000, 3000, 4000))))


class DomainTests(unittest.TestCase):
    def test_calendar_boundaries_iso_year_and_madrid(self):
        cases = (
            ('2026-03-22T23:00:00+00:00', '2026-03-22T23:00:00+00:00', 167),
            ('2026-10-19T10:00:00+00:00', '2026-10-18T22:00:00+00:00', 169),
            ('2025-12-31T12:00:00+00:00', '2025-12-28T23:00:00+00:00', 168),
            ('2026-07-05T21:59:59+00:00', '2026-06-28T22:00:00+00:00', 168),
            ('2026-07-05T22:00:00+00:00', '2026-07-05T22:00:00+00:00', 168),
        )
        for moment, start, hours in cases:
            with self.subTest(moment=moment):
                window = week_window(datetime.fromisoformat(moment))
                self.assertEqual(window.period_start, datetime.fromisoformat(start))
                self.assertEqual(window.week_ends_at-window.period_start, timedelta(hours=hours))
        with self.assertRaises(RouletteError):
            week_window(datetime(2026, 12, 1))

    def test_timezone_unavailable_fails_closed(self):
        with self.assertRaisesRegex(RouletteError, 'TIMEZONE_UNAVAILABLE'):
            WeekPolicy('Missing/Timezone')
        from zoneinfo import ZoneInfoNotFoundError
        with patch('app.domain.weekly_roulette.ZoneInfo', side_effect=ZoneInfoNotFoundError):
            with self.assertRaisesRegex(RouletteError, 'TIMEZONE_UNAVAILABLE'):
                WeekPolicy()

    def test_fully_configured_immutable_roundtrip(self):
        catalog = fixture_catalog()
        self.assertEqual(Catalog.parse(json.loads(json.dumps(catalog.payload()))), catalog)
        with self.assertRaises(FrozenInstanceError):
            catalog.id = str(uuid4())
        with self.assertRaises(FrozenInstanceError):
            catalog.tiers[0].rewards[0].weight = 50
        # Detached payload mutation cannot mutate the frozen catalog.
        payload = catalog.payload()
        payload['tiers'][0]['weight'] = 9999
        self.assertEqual(catalog.tiers[0].weight, 1000)

    def test_missing_and_invalid_configuration(self):
        good = fixture_catalog().payload()
        bad = [None, {}, [], {'id': str(uuid4())}]
        for value in (True, 1.0, -1, 10001, '1000', None):
            changed = deepcopy(good); changed['tiers'][0]['weight'] = value; bad.append(changed)
        for value in (True, 0, 1.0, 1000001, -3, '1'):
            changed = deepcopy(good); changed['tiers'][0]['rewards'][0]['weight'] = value; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['weight'] = 999; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['rewards'] = []; bad.append(changed)
        changed = deepcopy(good); changed['tiers'].pop(); bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['rewards'][0]['reference']['key'] = '__import__(os)'; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['rewards'][0]['icon'] = 'https://evil.invalid/x'; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['rewards'][0]['icon'] = 'visuals/../x'; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][1]['rewards'][0]['id'] = changed['tiers'][0]['rewards'][0]['id']; bad.append(changed)
        changed = deepcopy(good); changed['tiers'][0]['unknown'] = 'winner'; bad.append(changed)
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(RouletteError):
                Catalog.parse(raw)
        with self.assertRaises(RouletteError):
            Catalog(str(uuid4()), (None,))

    def test_exact_weighted_boundaries_and_relative_weights(self):
        catalog = fixture_catalog()
        for tier_roll, tier in ((0,Tier.COMMON),(999,Tier.COMMON),(1000,Tier.RARE),(2999,Tier.RARE),
                                (3000,Tier.EPIC),(5999,Tier.EPIC),(6000,Tier.LEGENDARY),(9999,Tier.LEGENDARY)):
            for reward_roll, suffix in ((0,'.a'),(1,'.b'),(3,'.b')):
                calls = []
                def entropy(n):
                    calls.append(n)
                    return tier_roll if len(calls)==1 else reward_roll
                selected = select(catalog,entropy)
                self.assertEqual((selected.tier,selected.reward.id[-2:]),(tier,suffix))
                self.assertEqual(calls,[10000,4])
        raw=catalog.payload(); raw['tiers'][0]['weight']=0; raw['tiers'][3]['weight']=5000
        values=iter((0,0)); self.assertEqual(select(Catalog.parse(raw),lambda _:next(values)).tier,Tier.RARE)

    def test_default_entropy_is_secrets_and_invalid_entropy_rejected(self):
        with patch('app.domain.weekly_roulette.secrets.randbelow', side_effect=(9999,3)) as csprng:
            self.assertEqual(select(fixture_catalog()).tier,Tier.LEGENDARY)
            self.assertEqual([call.args for call in csprng.call_args_list],[(10000,),(4,)])
        for value in (True, -1, 10000, 0.1, '1'):
            with self.subTest(value=value), self.assertRaisesRegex(RouletteError,'INVALID_ENTROPY'):
                select(fixture_catalog(),lambda _:value)
        values=iter((0,4))
        with self.assertRaisesRegex(RouletteError,'INVALID_ENTROPY'):
            select(fixture_catalog(),lambda _:next(values))

    def test_public_icon_contract_and_no_private_reference(self):
        public=fixture_catalog().tiers[0].rewards[0].public(Tier.COMMON)
        self.assertEqual(public['icon'],'/visuals/fixture.png')
        self.assertEqual(PublicReward.parse(public).payload(),public)
        self.assertNotIn('weight',public); self.assertNotIn('reference',public)
        for icon in ('//evil.invalid/x','https://evil.invalid/x','/../secret','visuals/x'):
            with self.assertRaises(RouletteError):
                PublicReward.parse({**public,'icon':icon})


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.actor=str(uuid4()); self.catalog=fixture_catalog(); self.request=DrawRequest(self.catalog.id,str(uuid4()))
        window=week_window(datetime(2026,12,1,tzinfo=UTC))
        self.ticket={'ticket_id':str(uuid4()),'trainer_id':self.actor,**self.request.payload(),'settings_revision':1,
            'period_start':window.period_start.isoformat(),'week_ends_at':window.week_ends_at.isoformat(),
            'server_time':'2026-12-01T10:00:00Z','catalog':self.catalog.payload()}
        self.receipt={'spin_id':str(uuid4()),'trainer_id':self.actor,'configuration_id':self.catalog.id,
            'period_start':self.ticket['period_start'],'week_ends_at':self.ticket['week_ends_at'],
            'reward':self.catalog.tiers[0].rewards[0].public(Tier.COMMON),'delivery_status':'pending'}

    def test_prepared_scope_validates_before_rng_and_commit_has_no_winner(self):
        from unittest.mock import Mock
        repository=Mock(); repository.execute.side_effect=[{'ticket':self.ticket},{'receipt':self.receipt}]
        entropy=Mock(side_effect=(0,0))
        result=WeeklyRouletteService(repository,randbelow=entropy).spin(self.actor,self.request)
        self.assertEqual(result.delivery_status,'pending')
        operation,=repository.execute.call_args.args
        submitted=repository.execute.call_args.kwargs
        self.assertEqual(operation,'commit')
        self.assertEqual(set(submitted),{'trainer_id','configuration_id','idempotency_key','ticket_id',
                                         'settings_revision','tier_roll','reward_roll'})
        self.assertEqual((submitted['tier_roll'],submitted['reward_roll']),(0,0))
        for key,value in (('trainer_id',str(uuid4())),('configuration_id',str(uuid4())),('idempotency_key',str(uuid4())),
                          ('period_start','2020-01-01T00:00:00Z')):
            repository.reset_mock(); repository.execute.side_effect=[{'ticket':{**self.ticket,key:value}}]
            entropy.reset_mock()
            with self.assertRaises(RouletteError):
                WeeklyRouletteService(repository,randbelow=entropy).spin(self.actor,self.request)
            entropy.assert_not_called(); self.assertEqual(repository.execute.call_count,1)

    def test_existing_cross_configuration_receipt_never_rerolls(self):
        from unittest.mock import Mock
        repository=Mock(); entropy=Mock(side_effect=AssertionError('must not reroll'))
        old={**self.receipt,'configuration_id':str(uuid4())}
        repository.execute.return_value={'receipt':old}
        service=WeeklyRouletteService(repository,randbelow=entropy)
        self.assertEqual(service.spin(self.actor,self.request).configuration_id,old['configuration_id'])
        self.assertEqual(service.recover(self.actor,self.request).spin_id,old['spin_id'])
        entropy.assert_not_called()
        repository.execute.return_value={'receipt':None}
        self.assertIsNone(service.recover(self.actor,self.request))

    def test_missing_timezone_dependency_is_explicit_before_entropy_or_commit(self):
        from unittest.mock import Mock
        from zoneinfo import ZoneInfoNotFoundError
        repository=Mock(); repository.execute.return_value={'ticket':self.ticket}; entropy=Mock()
        with patch('app.domain.weekly_roulette.ZoneInfo',side_effect=ZoneInfoNotFoundError):
            with self.assertRaisesRegex(RouletteError,'TIMEZONE_UNAVAILABLE'):
                WeeklyRouletteService(repository,randbelow=entropy).spin(self.actor,self.request)
        entropy.assert_not_called(); self.assertEqual(repository.execute.call_count,1)

    def test_never_invents_config_or_receipt_after_uncertain_write(self):
        from unittest.mock import Mock
        repository=Mock(); repository.execute.side_effect=RouletteError('ROULETTE_DISABLED')
        entropy=Mock()
        with self.assertRaisesRegex(RouletteError,'DISABLED'):
            WeeklyRouletteService(repository,randbelow=entropy).spin(self.actor,self.request)
        entropy.assert_not_called()
        repository.execute.side_effect=[{'ticket':self.ticket},PersistenceError('response lost')]
        with self.assertRaises(PersistenceError):
            WeeklyRouletteService(repository,randbelow=lambda _:0).spin(self.actor,self.request)
        repository.execute.side_effect=None; repository.execute.return_value={'receipt':self.receipt}
        self.assertEqual(WeeklyRouletteService(repository,randbelow=entropy).recover(self.actor,self.request).spin_id,
                         self.receipt['spin_id'])
        entropy.assert_not_called()

    def test_bad_receipts_cannot_be_confused_with_awarded_rewards(self):
        for replacement in ({'delivery_status':'awarded'},{'trainer_id':str(uuid4())},{'reward':{'id':'arbitrary'}}):
            with self.assertRaises(RouletteError):
                Receipt.parse({**self.receipt,**replacement},self.actor)

    def test_read_dates_and_receipt_dates_share_canonical_utc_contract(self):
        from unittest.mock import Mock
        repository=Mock(); repository.execute.return_value={
            'configuration':{'id':self.catalog.id,'enabled':True},'catalog':[self.receipt['reward']],
            'server_time':'2026-12-01T10:00:00+00:00',
            'period_start':self.receipt['period_start'],'week_ends_at':self.receipt['week_ends_at'],
            'available':False,'available_at':self.receipt['week_ends_at'],'last_draw':self.receipt}
        state=WeeklyRouletteService(repository).read(self.actor)
        self.assertEqual(state['period_start'],state['last_draw']['period_start'])
        self.assertEqual(state['week_ends_at'],state['last_draw']['week_ends_at'])
        self.assertEqual(state['available_at'],state['week_ends_at'])
        self.assertEqual(state['server_time'],'2026-12-01T10:00:00Z')
        self.assertEqual(state['catalog'],[self.receipt['reward']])

    def test_transport_injected_only_and_errors_sanitized(self):
        from unittest.mock import Mock
        client=Mock(); client.rpc.return_value.execute.return_value.data={'receipt':None}
        repository=SupabaseWeeklyRouletteRepository(client)
        self.assertEqual(repository.execute('recover',trainer_id=self.actor),{'receipt':None})
        client.rpc.assert_called_once_with('api_weekly_roulette',{'r':{'operation':'recover','trainer_id':self.actor}})
        client.rpc.side_effect=RuntimeError('sensitive backend details')
        with self.assertRaisesRegex(PersistenceError,'temporarily unavailable'):
            repository.execute('state',trainer_id=self.actor)

    def test_legacy_calendar_foundation_stays_unmounted(self):
        root=Path(__file__).resolve().parents[1]
        self.assertTrue((root/'supabase/v2/proposals/weekly_roulette.sql').is_file())
        # The approved 72-hour product has a separate forward migration and
        # application adapter; the earlier calendar-week proposal is not used.
        # 099 only adds the League feed (Ruleta › Historial) to that product.
        self.assertFalse(any('roulette' in p.name and not p.name.startswith(('096_', '099_'))
                             for p in (root/'supabase/v2/migrations').glob('*.sql')))
        self.assertFalse(any('week' in p.read_text('utf-8').lower() and 'roulette' in p.name
                             and p.name.startswith('099_')
                             for p in (root/'supabase/v2/migrations').glob('*.sql')))
        for file in ('app/api/main.py','app/api/dependencies.py'):
            self.assertNotIn('weekly_roulette',(root/file).read_text('utf-8'))


if __name__=='__main__':
    unittest.main()
