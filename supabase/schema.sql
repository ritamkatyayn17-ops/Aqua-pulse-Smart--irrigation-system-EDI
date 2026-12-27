-- AquaPulse database (Supabase free tier).
-- How to use: Supabase dashboard -> SQL Editor -> New query -> paste ALL of this -> Run.
-- Safe to run more than once.
--
-- Security: Row Level Security is ON for every table and there are NO policies,
-- so the public (anon / publishable) key can read or write NOTHING. Only our
-- server, using the SECRET key (which bypasses RLS), can use these tables.
-- Never put the secret key in the website or the ESP32.

create table if not exists public.readings (
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  temperature real,
  humidity    real,
  test_mode   boolean not null default false,
  payload     jsonb not null,          -- the full ESP32 reading (soil %, raw values, ...)
  weather     jsonb                    -- forecast used for the decision
);

create table if not exists public.decisions (
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  reading_id  bigint not null references public.readings(id) on delete cascade,
  zone        smallint not null check (zone between 1 and 3),
  soil        real,
  raw         integer,
  status      text not null,           -- ok | water | check_sensor
  rule        text not null,           -- R1..R7 (see backend/decide.py)
  water       boolean not null,
  seconds     smallint not null default 0 check (seconds between 0 and 20),
  need        text,                    -- AI need: Low | Medium | High
  reason      text
);

create table if not exists public.waterings (   -- what the ESP32 actually did
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  zone        smallint not null check (zone between 1 and 3),
  seconds     smallint not null check (seconds between 0 and 60),
  source      text not null default 'auto',     -- auto | offline | manual
  test_mode   boolean not null default false
);

create table if not exists public.commands (    -- "Water now" requests from the dashboard
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  zone        smallint not null check (zone between 1 and 3),
  seconds     smallint not null check (seconds between 1 and 20),
  status      text not null default 'pending',  -- pending | sent | expired
  expires_at  timestamptz not null,
  sent_at     timestamptz
);

create table if not exists public.attempts (    -- rate limiting (PIN tries, chat messages)
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  kind        text not null,                    -- pin | chat
  key         text not null,                    -- salted hash of the visitor IP, never the raw IP
  ok          boolean not null default true
);

create index if not exists readings_created_idx  on public.readings  (created_at desc);
create index if not exists decisions_reading_idx on public.decisions (reading_id);
create index if not exists decisions_water_idx   on public.decisions (zone, created_at desc) where water;
create index if not exists waterings_zone_idx    on public.waterings (zone, created_at desc);
create index if not exists commands_pending_idx  on public.commands  (status) where status = 'pending';
create index if not exists attempts_lookup_idx   on public.attempts  (kind, key, created_at desc);

alter table public.readings  enable row level security;
alter table public.decisions enable row level security;
alter table public.waterings enable row level security;
alter table public.commands  enable row level security;
alter table public.attempts  enable row level security;

-- Belt and braces: remove any table rights from the public roles.
revoke all on public.readings, public.decisions, public.waterings, public.commands, public.attempts
  from anon, authenticated;

-- Optional cleanup you can run now and then to stay well inside the free tier:
-- delete from public.readings where created_at < now() - interval '30 days';
-- delete from public.attempts where created_at < now() - interval '2 days';
