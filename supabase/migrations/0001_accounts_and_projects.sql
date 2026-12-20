-- DreamSpace AI: accounts, projects, design options, client links and private files.
-- Run once on each Supabase project (dev first, then production): SQL Editor > New query > paste > Run.
-- It runs as one unit: if anything fails, nothing is changed.
begin;

-- ── people ─────────────────────────────────────────────────────────────────
create table public.profiles (
  id            uuid primary key references auth.users on delete cascade,
  name          text not null default '' check (char_length(name) <= 120),
  project_limit integer not null default 1 check (project_limit >= 0),
  created_at    timestamptz not null default now()
);

create function public.make_profile() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (id, name)
  values (new.id, left(coalesce(new.raw_user_meta_data ->> 'name', new.raw_user_meta_data ->> 'full_name', ''), 120));
  return new;
end $$;
create trigger make_profile after insert on auth.users for each row execute function public.make_profile();

-- ── projects and their design options ──────────────────────────────────────
create table public.projects (
  id             uuid primary key default gen_random_uuid(),
  owner          uuid not null default auth.uid() references public.profiles on delete cascade,
  name           text not null check (char_length(btrim(name)) between 1 and 120),
  plan_name      text,                          -- the file name the designer uploaded
  plan_path      text,                          -- where it is kept in the private "plans" bucket
  thumbnail_path text,
  detection      jsonb,
  deleted_at     timestamptz,                   -- set = in the bin, can be brought back
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index projects_owner on public.projects (owner);

create table public.versions (
  id            uuid primary key default gen_random_uuid(),
  project_id    uuid not null references public.projects on delete cascade,
  name          text not null check (char_length(btrim(name)) between 1 and 120),
  recipe        jsonb not null,                 -- walls, openings, materials and settings that rebuild the model
  recipe_format integer not null default 1,     -- so old saves still open after the app changes
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (id, project_id)
);
create index versions_project on public.versions (project_id);

create table public.share_links (
  token      text primary key default replace(gen_random_uuid()::text, '-', ''),
  project_id uuid not null,
  version_id uuid not null,
  enabled    boolean not null default true,
  created_at timestamptz not null default now(),
  foreign key (version_id, project_id) references public.versions (id, project_id) on delete cascade
);
create index share_links_version on public.share_links (version_id, project_id);

create function public.touch() returns trigger language plpgsql set search_path = '' as $$
begin new.updated_at = now(); return new; end $$;
create trigger touch before update on public.projects for each row execute function public.touch();
create trigger touch before update on public.versions for each row execute function public.touch();

-- The limit is checked here, not in the browser. The profile row is locked so two tabs cannot slip past it together.
create function public.check_project_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare allowed integer; used integer;
begin
  if new.deleted_at is not null or (tg_op = 'UPDATE' and old.deleted_at is null) then return new; end if;
  select project_limit into allowed from public.profiles where id = new.owner for update;
  select count(*) into used from public.projects where owner = new.owner and deleted_at is null and id <> new.id;
  if used >= coalesce(allowed, 0) then raise exception 'project_limit_reached' using errcode = 'P0001'; end if;
  return new;
end $$;
create trigger check_project_limit before insert or update of deleted_at on public.projects
  for each row execute function public.check_project_limit();

-- ── who may do what ────────────────────────────────────────────────────────
alter table public.profiles    enable row level security;
alter table public.projects    enable row level security;
alter table public.versions    enable row level security;
alter table public.share_links enable row level security;

revoke all on public.profiles, public.projects, public.versions, public.share_links from anon, authenticated;
grant select, update (name) on public.profiles to authenticated;                     -- never project_limit
grant select, delete, insert (id, name, plan_name, plan_path, thumbnail_path, detection),
      update (name, plan_name, plan_path, thumbnail_path, detection, deleted_at) on public.projects to authenticated;
grant select, delete, insert (id, project_id, name, recipe, recipe_format),
      update (name, recipe, recipe_format) on public.versions to authenticated;
grant select, delete, insert (project_id, version_id), update (enabled, version_id) on public.share_links to authenticated;

create policy "own profile" on public.profiles for select to authenticated using (id = (select auth.uid()));
create policy "rename own profile" on public.profiles for update to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));
create policy "own projects" on public.projects for all to authenticated
  using (owner = (select auth.uid())) with check (owner = (select auth.uid()));
create policy "options of own projects" on public.versions for all to authenticated
  using (exists (select 1 from public.projects p where p.id = project_id and p.owner = (select auth.uid())))
  with check (exists (select 1 from public.projects p where p.id = project_id and p.owner = (select auth.uid())));
create policy "links of own projects" on public.share_links for all to authenticated
  using (exists (select 1 from public.projects p where p.id = project_id and p.owner = (select auth.uid())))
  with check (exists (select 1 from public.projects p where p.id = project_id and p.owner = (select auth.uid())));

-- A client with a working link gets this one design and nothing else: no plan file, no email, no list of projects.
create function public.open_share(link text) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('project', p.name, 'designer', o.name, 'option', v.name,
                            'detection', p.detection, 'recipe', v.recipe, 'recipe_format', v.recipe_format)
  from public.share_links s
  join public.versions v on v.id = s.version_id
  join public.projects p on p.id = s.project_id
  join public.profiles o on o.id = p.owner
  where s.token = link and s.enabled and p.deleted_at is null
$$;
revoke all on function public.open_share(text), public.make_profile(), public.check_project_limit(), public.touch() from public, anon, authenticated;
grant execute on function public.open_share(text) to anon, authenticated;

-- ── private files: every path starts with the owner's id ───────────────────
insert into storage.buckets (id, name, public, file_size_limit) values
  ('plans', 'plans', false, 52428800), ('thumbnails', 'thumbnails', false, 2097152), ('textures', 'textures', false, 10485760);
create policy "own files: read" on storage.objects for select to authenticated
  using (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "own files: add" on storage.objects for insert to authenticated
  with check (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "own files: change" on storage.objects for update to authenticated
  using (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "own files: delete" on storage.objects for delete to authenticated
  using (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text);

commit;
