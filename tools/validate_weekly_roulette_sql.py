"""Exercise the UNAPPLIED roulette proposal on disposable loopback PostgreSQL.

No remote client, environment credentials, production rows or prize consumer.
Uses synthetic catalog references and actual durable SQL transactions, including
concurrent devices and recovery after a committed response was lost.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from app.application.weekly_roulette import DrawRequest, WeeklyRouletteService
from app.domain.weekly_roulette import Catalog, Reward, RewardReference, RouletteError, Tier, TierConfiguration, WeekPolicy, week_window
from app.repositories.errors import PersistenceError


def connect(pg):
    return psycopg.connect(host='127.0.0.1',port=pg.port,user='supabase_admin',dbname=pg.database)


def scalar(conn,statement,args=()):
    return conn.execute(statement,args).fetchone()[0]


def rpc(pg,operation,**values):
    with connect(pg) as conn:
        conn.execute('set local role service_role')
        return scalar(conn,'select public.api_weekly_roulette(%s)',(Jsonb({'operation':operation,**values}),))


class DurableRepository:
    def __init__(self,pg,*,lose_commit_response=False):
        self.pg,self.lose_commit_response=pg,lose_commit_response

    def execute(self,operation,**values):
        try:
            result=rpc(self.pg,operation,**values)
        except psycopg.Error as error:
            if error.sqlstate in ('PT403','PT409','PT422'):
                raise RouletteError(error.diag.message_primary.upper()) from None
            raise
        if operation=='commit' and self.lose_commit_response:
            self.lose_commit_response=False
            raise PersistenceError('Simulated transport loss AFTER database commit')
        return result


def refused(pg,operation,expected,**values):
    try:
        rpc(pg,operation,**values)
    except psycopg.Error as error:
        assert error.diag.message_primary==expected,(error.sqlstate,error.diag.message_primary,expected)
        return
    raise AssertionError('Expected '+expected)


def catalog(configuration_id=None):
    # Explicit fixture numbers, not proposed production percentages or prizes.
    return Catalog(configuration_id or str(uuid4()),tuple(TierConfiguration(tier,weight,(
        Reward('fixture.'+str(tier)+'.a','Synthetic '+str(tier)+' A',1,RewardReference('fixture',str(tier)+'.a'),'visuals/fixture.png'),
        Reward('fixture.'+str(tier)+'.b','Synthetic '+str(tier)+' B',3,RewardReference('fixture',str(tier)+'.b')),
    )) for tier,weight in zip(Tier,(1000,2000,3000,4000))))


def seed(pg):
    actors={name:str(uuid4()) for name in ('admin','concurrent','lost','cas','invalid','expired','foreign','inactive','prior')}
    actors['season']=str(uuid4())
    with connect(pg) as conn:
        for name,tid in actors.items():
            if name=='season': continue
            conn.execute('insert into public.trainers(id,display_name,slug,is_admin) values(%s,%s,%s,%s)',
                         (tid,'Roulette fixture '+name,'roulette-fixture-'+tid,name=='admin'))
        conn.execute("insert into public.seasons(id,name,status,started_at) values(%s,'Roulette fixture','active',now())",
                     (actors['season'],))
        for name,tid in actors.items():
            if name in ('season','inactive'): continue
            conn.execute('insert into public.season_players(season_id,trainer_id) values(%s,%s)',(actors['season'],tid))
    return actors


def facts(pg):
    with connect(pg) as conn:
        names=[row[0] for row in conn.execute("select tablename from pg_tables where schemaname='public' "
            "and tablename not like 'weekly_roulette_%' order by tablename")]
        return {name:scalar(conn,sql.SQL("select md5(coalesce(string_agg(to_jsonb(t)::text,'|' order by to_jsonb(t)::text),'')) "
              "from public.{} t").format(sql.Identifier(name))) for name in names}


def counts(pg):
    with connect(pg) as conn:
        return {name:scalar(conn,sql.SQL('select count(*) from public.{}').format(sql.Identifier('weekly_roulette_'+name)))
                for name in ('configurations','tickets','draws','reward_outbox')}


def request(trainer_id,configuration_id):
    return {'trainer_id':trainer_id,'configuration_id':configuration_id,'idempotency_key':str(uuid4())}


def prepare_commit(pg,scope,*,tier_roll=0,reward_roll=0):
    prepared=rpc(pg,'prepare',**scope)
    if 'receipt' in prepared:return prepared['receipt']
    ticket=prepared['ticket']
    return rpc(pg,'commit',**scope,ticket_id=ticket['ticket_id'],settings_revision=ticket['settings_revision'],
               tier_roll=tier_roll,reward_roll=reward_roll)['receipt']


def validate(pg):
    v=seed(pg); initial_facts=facts(pg); first=catalog(); second=catalog()
    scope=request(v['concurrent'],first.id)
    state=WeeklyRouletteService(DurableRepository(pg)).read(v['concurrent'])
    assert state['configuration']=={'id':None,'enabled':False} and not state['available']
    assert state['period_start'] is None and state['last_draw'] is None and state['catalog']==[]
    before=counts(pg)
    refused(pg,'prepare','roulette_disabled',**scope)
    assert counts(pg)==before=={'configurations':0,'tickets':0,'draws':0,'reward_outbox':0}
    refused(pg,'configure','roulette_admin_required',trainer_id=v['concurrent'],expected_revision=0,enabled=True,catalog=first.payload())
    refused(pg,'configure','roulette_unconfigured',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=None)
    for malformed in ({},None,{'id':str(uuid4())}):
        if malformed is None:continue
        refused(pg,'configure','roulette_invalid_configuration',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=malformed)
    changed=deepcopy(first.payload()); changed['tiers'][0]['weight']=True
    refused(pg,'configure','roulette_invalid_configuration',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=changed)
    changed=deepcopy(first.payload()); changed['tiers'][0]['tier']=None
    refused(pg,'configure','roulette_invalid_configuration',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=changed)
    for location in ('id','namespace','key'):
        changed=deepcopy(first.payload()); reward=changed['tiers'][0]['rewards'][0]
        if location=='id':reward['id']=123
        else:reward['reference'][location]=123
        refused(pg,'configure','roulette_invalid_configuration',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=changed)
    assert counts(pg)==before
    configured=rpc(pg,'configure',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=first.payload())
    assert configured['revision']==1
    configured_read=WeeklyRouletteService(DurableRepository(pg)).read(v['concurrent'])
    assert configured_read['catalog']==[reward.public(tier.tier) for tier in first.tiers for reward in tier.rewards]
    assert configured_read['available'] and configured_read['period_start'].endswith('Z')
    refused(pg,'configure','roulette_configuration_changed',trainer_id=v['admin'],expected_revision=0,enabled=True,catalog=first.payload())
    changed=deepcopy(first.payload()); changed['tiers'][0]['rewards'][0]['name']='Changed immutable version'
    refused(pg,'configure','roulette_immutable_configuration',trainer_id=v['admin'],expected_revision=1,enabled=True,catalog=changed)
    refused(pg,'prepare','roulette_not_eligible',**request(v['inactive'],first.id))
    assert counts(pg)['tickets']==0

    # Actual Python coordinator and durable SQL: both devices prepare before
    # either commits, then SQL chooses one immutable receipt for the global week.
    gate=Barrier(2)
    requests=[DrawRequest(first.id,str(uuid4())) for _ in range(2)]
    def concurrent_draw(index):
        call_count=0
        def entropy(n):
            nonlocal call_count
            call_count+=1
            if call_count==1:
                gate.wait(timeout=15)
                return 0 if index==0 else n-1
            return 0 if index==0 else n-1
        return WeeklyRouletteService(DurableRepository(pg),randbelow=entropy).spin(v['concurrent'],requests[index])
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(concurrent_draw,index) for index in range(2)]
        results=[f.result(timeout=25) for f in futures]
    assert results[0]==results[1]
    assert counts(pg)['draws']==counts(pg)['reward_outbox']==1
    for req in requests:
        recovered=WeeklyRouletteService(DurableRepository(pg)).recover(v['concurrent'],req)
        assert recovered==results[0] and recovered.delivery_status=='pending'
    assert rpc(pg,'recover',trainer_id=v['foreign'],**requests[0].payload())=={'receipt':None}

    # A committed response lost in transit is recovered from a NEW repository;
    # even a retry via spin must not call entropy or create a second outbox row.
    lost_request=DrawRequest(first.id,str(uuid4()))
    try:
        WeeklyRouletteService(DurableRepository(pg,lose_commit_response=True),randbelow=lambda _:0).spin(v['lost'],lost_request)
    except PersistenceError:pass
    else:raise AssertionError('Lost response was not simulated')
    def forbidden_rng(_):raise AssertionError('Known result was rerolled')
    fresh=WeeklyRouletteService(DurableRepository(pg),randbelow=forbidden_rng)
    lost=fresh.recover(v['lost'],lost_request)
    assert lost is not None and fresh.spin(v['lost'],lost_request)==lost

    # SQL itself resolves supplied positions; no winner, client clock, weights,
    # arbitrary payload, foreign trainer ticket or out-of-range position accepted.
    invalid_scope=request(v['invalid'],first.id)
    ticket=rpc(pg,'prepare',**invalid_scope)['ticket']
    commit={**invalid_scope,'ticket_id':ticket['ticket_id'],'settings_revision':ticket['settings_revision'],'tier_roll':9999,'reward_roll':3}
    for extra in ({'winner':'fixture.common.a'},{'now':'2030-01-01T00:00:00Z'},{'weights':[10000,0,0,0]},
                  {'reward_reference':{'namespace':'coins','key':'999'}}):
        refused(pg,'commit','roulette_invalid_request',**{**commit,**extra})
    for altered in ({'tier_roll':10000},{'tier_roll':-1},{'tier_roll':True},{'reward_roll':4},{'reward_roll':-1},{'reward_roll':1.5}):
        refused(pg,'commit','roulette_invalid_entropy',**{**commit,**altered})
    refused(pg,'commit','roulette_ticket_scope_mismatch',**{**commit,'trainer_id':v['foreign']})
    exact=rpc(pg,'commit',**commit)['receipt']
    assert exact['reward']==first.tiers[3].rewards[1].public(Tier.LEGENDARY)
    # Replay of a settled request ignores newly supplied entropy, not the result.
    assert rpc(pg,'commit',**{**commit,'tier_roll':0,'reward_roll':0})['receipt']==exact

    # A prior week's receipt does not consume this week. Seed historical data
    # only in this disposable database; public service has no clock override.
    current=week_window(datetime.now(UTC)); prior_id=str(uuid4())
    with connect(pg) as conn:
        conn.execute("insert into public.weekly_roulette_draws(id,trainer_id,configuration_id,period_start,week_ends_at,reward) "
            "values(%s,%s,%s,%s,%s,%s)",(prior_id,v['prior'],first.id,current.period_start-timedelta(days=7),current.period_start,
            Jsonb(first.tiers[0].rewards[0].public(Tier.COMMON))))
        conn.execute('insert into public.weekly_roulette_reward_outbox(draw_id,reward_reference) values(%s,%s)',
                     (prior_id,Jsonb({'namespace':'fixture','key':'prior'})))
    assert WeeklyRouletteService(DurableRepository(pg)).read(v['prior'])['available']
    assert prepare_commit(pg,request(v['prior'],first.id))['spin_id']!=prior_id

    # A ticket made before a configuration CAS cannot consume the week later.
    cas_scope=request(v['cas'],first.id); cas_ticket=rpc(pg,'prepare',**cas_scope)['ticket']
    rpc(pg,'configure',trainer_id=v['admin'],expected_revision=1,enabled=True,catalog=second.payload())
    refused(pg,'commit','roulette_configuration_changed',**cas_scope,ticket_id=cas_ticket['ticket_id'],settings_revision=1,tier_roll=0,reward_roll=0)
    cas=prepare_commit(pg,request(v['cas'],second.id))
    assert cas['configuration_id']==second.id
    # A new current-config key replays the old-config receipt already occupying
    # this week and permanently aliases recovery to it.
    alias=DrawRequest(second.id,str(uuid4()))
    cross=fresh.spin(v['concurrent'],alias)
    assert cross==results[0] and cross.configuration_id!=alias.configuration_id
    refused(pg,'recover','roulette_idempotency_conflict',trainer_id=v['concurrent'],configuration_id=first.id,idempotency_key=alias.idempotency_key)
    rpc(pg,'configure',trainer_id=v['admin'],expected_revision=2,enabled=False,catalog=None)
    assert fresh.recover(v['concurrent'],alias)==cross
    assert fresh.spin(v['concurrent'],alias)==cross
    assert fresh.recover(v['lost'],lost_request)==lost
    assert not fresh.read(v['concurrent'])['available']
    rpc(pg,'configure',trainer_id=v['admin'],expected_revision=3,enabled=True,catalog=second.payload())
    # Exercise the actual default secrets.randbelow path once as well; only
    # admissible selection is asserted, never a distribution or real reward.
    secure=WeeklyRouletteService(DurableRepository(pg)).spin(v['admin'],DrawRequest(second.id,str(uuid4())))
    assert secure.reward.payload() in [reward.public(tier.tier) for tier in second.tiers for reward in tier.rewards]
    assert secure.delivery_status=='pending'

    # Ticket expiry rechecks database time; tampering here is test-owner-only.
    expired_scope=request(v['expired'],second.id); expired_ticket=rpc(pg,'prepare',**expired_scope)['ticket']
    with connect(pg) as conn:
        conn.execute('update public.weekly_roulette_tickets set period_start=period_start-interval \'7 days\','
                     'week_ends_at=week_ends_at-interval \'7 days\' where id=%s',(expired_ticket['ticket_id'],))
    refused(pg,'commit','roulette_ticket_expired',**expired_scope,ticket_id=expired_ticket['ticket_id'],settings_revision=4,tier_roll=0,reward_roll=0)
    assert facts(pg)==initial_facts,'Roulette altered a pre-existing public table'

    # Versioned timezone policy changes cannot create an overlapping extra week.
    # The global trainer lock serializes this check with all competing commits.
    shifted=Catalog(str(uuid4()),second.tiers,WeekPolicy('UTC'))
    rpc(pg,'configure',trainer_id=v['admin'],expected_revision=4,enabled=True,catalog=shifted.payload())
    before_policy_counts=counts(pg)
    shifted_scope=DrawRequest(shifted.id,str(uuid4()))
    assert fresh.spin(v['concurrent'],shifted_scope)==cross
    assert counts(pg)['draws']==before_policy_counts['draws']
    assert counts(pg)['reward_outbox']==before_policy_counts['reward_outbox']

    # No season-scoped loophole. Change the active season explicitly as fixture
    # setup; the global trainer result survives and no new outbox row appears.
    before_counts=counts(pg); new_season=str(uuid4())
    with connect(pg) as conn:
        conn.execute("update public.seasons set status='finished',finished_at=now() where id=%s",(v['season'],))
        conn.execute("insert into public.seasons(id,name,status,started_at) values(%s,'Other roulette fixture','active',now())",(new_season,))
        conn.execute('insert into public.season_players(season_id,trainer_id) values(%s,%s)',(new_season,v['concurrent']))
    after_switch_facts=facts(pg)
    assert fresh.spin(v['concurrent'],DrawRequest(shifted.id,str(uuid4())))==cross
    assert counts(pg)['draws']==before_counts['draws'] and counts(pg)['reward_outbox']==before_counts['reward_outbox']
    assert facts(pg)==after_switch_facts

    with connect(pg) as conn:
        for moment in ('2026-03-22T23:00:00+00:00','2026-10-19T10:00:00+00:00','2025-12-31T12:00:00+00:00',
                       '2026-07-05T21:59:59+00:00','2026-07-05T22:00:00+00:00'):
            expected=week_window(datetime.fromisoformat(moment))
            actual=conn.execute('select * from public.roulette_week_window(%s,%s)',(moment,'Europe/Madrid')).fetchone()
            assert actual==(expected.period_start,expected.week_ends_at)
        tables=[r[0] for r in conn.execute("select relname from pg_class c join pg_namespace n on n.oid=c.relnamespace "
            "where n.nspname='public' and relname like 'weekly_roulette_%' and relkind='r'")]
        for table in tables:
            assert scalar(conn,'select relrowsecurity and relforcerowsecurity from pg_class where oid=%s::regclass',('public.'+table,))
            for role in ('anon','authenticated','service_role'):
                assert not scalar(conn,'select has_table_privilege(%s,%s,%s)',(role,'public.'+table,'SELECT,INSERT,UPDATE,DELETE'))
        for role in ('anon','authenticated'):
            assert not scalar(conn,"select has_function_privilege(%s,'public.api_weekly_roulette(jsonb)','EXECUTE')",(role,))
        assert scalar(conn,"select has_function_privilege('service_role','public.api_weekly_roulette(jsonb)','EXECUTE')")
        assert not scalar(conn,"select has_function_privilege('service_role','public.roulette_week_window(timestamptz,text)','EXECUTE')")
        for table in ('weekly_roulette_configurations','weekly_roulette_draws','weekly_roulette_reward_outbox'):
            try:
                with conn.transaction():
                    conn.execute(sql.SQL('delete from public.{}').format(sql.Identifier(table)))
            except psycopg.Error as error:
                assert error.diag.message_primary=='roulette_immutable_history'
            else:raise AssertionError('History could be deleted')
        assert scalar(conn,"select count(*) from public.weekly_roulette_reward_outbox where delivery_status<>'pending'")==0
    return {'status':'PASS','proposal_applied_only_to_disposable_loopback':True,
      'checks':['disabled and incomplete configuration consumes no ticket/week',
      'immutable configuration versions and revision CAS','strict SQL scope and integer entropy validation',
      'real Python CSPRNG coordinator against durable SQL','two concurrent devices/keys get identical immutable receipt',
      'lost committed response recovers in new repository without entropy',
      'configuration switch returns and aliases existing weekly receipt',
      'versioned timezone change cannot create an overlapping extra weekly draw',
      'disabled after commit still recovers known result','expired ticket cannot consume current week',
      'global trainer week survives season switch','Madrid DST, ISO year and exact Monday boundary match Python',
      'forced RLS and no browser/table/helper grants','immutable receipt plus pending-only outbox',
      'all pre-existing public table contents unchanged by roulette operations'],
      'synthetic_counts':counts(pg),'production_writes':0,'reward_grants':0}


def main():
    from tools.phase30_release_audit import MIGRATIONS,SupabaseLikePG
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--pg-bin',type=Path,default=Path(os.environ['LOCALAPPDATA'])/'PokeAppDev/pg17/pgsql/bin')
    cli.add_argument('--port',type=int,default=55043)
    cli.add_argument('--output',type=Path)
    args=cli.parse_args(); pg=SupabaseLikePG(args.pg_bin,args.port)
    try:
        pg.start()
        for path in MIGRATIONS:pg.sql(path.read_text('utf-8'))
        pg.sql((Path(__file__).resolve().parents[1]/'supabase/v2/proposals/weekly_roulette.sql').read_text('utf-8'))
        report=validate(pg)
    finally:
        target=pg.root.resolve()
        assert target.parent==Path(tempfile.gettempdir()).resolve() and target.name.startswith('pokeapp-phase30-pg-')
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
