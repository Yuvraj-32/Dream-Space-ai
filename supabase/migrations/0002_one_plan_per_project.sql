-- One project = one floor plan, for good. Run once, after 0001. It runs as one unit: if anything fails, nothing is changed.
--  * A project's plan can never be swapped; it can only be read again ("Detect again"), which can be undone once.
--  * A project keeps its place even after it is deleted. Exception: deleted within 1 hour of being added, at most 3 times in 30 days.
begin;

alter table public.projects
  add column background_path text,              -- AutoCAD: the picture of the drawing behind the editor
  add column freed_at        timestamptz,       -- deleted as a mistake: no longer counts towards the limit
  add column previous        jsonb;             -- what "Detect again" replaced, for Undo
-- Deleted under the old rules: the place is free, and it does not count as one of the 3 mistakes.
update public.projects set freed_at = now() - interval '31 days' where deleted_at is not null;

-- ── places ─────────────────────────────────────────────────────────────────
drop trigger check_project_limit on public.projects;
drop function public.check_project_limit();

create function public.project_rules() returns trigger
language plpgsql security definer set search_path = '' as $$
declare allowed integer; used integer; mistakes integer; taking boolean := false;
begin
  select project_limit into allowed from public.profiles where id = new.owner for update;      -- one change at a time per person
  if tg_op = 'INSERT' then
    new.created_at = now(); new.deleted_at = null; new.freed_at = null; taking = true;
  else
    if old.plan_path is distinct from new.plan_path or old.plan_name is distinct from new.plan_name then
      raise exception 'plan_locked' using errcode = 'P0001';
    end if;
    if old.deleted_at is null and new.deleted_at is not null then
      new.deleted_at = now();
      select count(*) into mistakes from public.projects where owner = new.owner and freed_at > now() - interval '30 days';
      if old.created_at > now() - interval '1 hour' and mistakes < 3 then new.freed_at = now(); end if;
    elsif old.deleted_at is not null and new.deleted_at is null then
      if old.deleted_at < now() - interval '30 days' then raise exception 'too_late' using errcode = 'P0001'; end if;
      taking = old.freed_at is not null; new.freed_at = null;
    else
      new.deleted_at = old.deleted_at;
    end if;
  end if;
  if taking then
    select count(*) into used from public.projects where owner = new.owner and freed_at is null and id <> new.id;
    if used >= coalesce(allowed, 0) then raise exception 'project_limit_reached' using errcode = 'P0001'; end if;
  end if;
  return new;
end $$;
create trigger project_rules before insert or update on public.projects for each row execute function public.project_rules();

create function public.my_places() returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'limit', p.project_limit,
    'used', (select count(*) from public.projects where owner = p.id and freed_at is null),
    'mistakes_left', greatest(0, 3 - (select count(*) from public.projects where owner = p.id and freed_at > now() - interval '30 days')))
  from public.profiles p where p.id = auth.uid()
$$;

-- ── projects are made, re-read and deleted only through these rules ────────
revoke insert, update, delete on public.projects from authenticated;
grant update (name, thumbnail_path, deleted_at) on public.projects to authenticated;

-- Project and first design together. Asking twice with the same id (a lost reply) gives the same project back.
create function public.create_project(p_id uuid, p_name text, p_plan_name text, p_plan_path text, p_background_path text, p_detection jsonb, p_recipe jsonb, p_format integer)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare me uuid := auth.uid(); v public.versions;
begin
  if me is null then raise exception 'not_logged_in' using errcode = 'P0001'; end if;
  if exists (select 1 from public.projects where id = p_id) then
    select x.* into v from public.versions x join public.projects p on p.id = x.project_id where p.id = p_id and p.owner = me order by x.created_at limit 1;
    if v.id is null then raise exception 'not_found' using errcode = 'P0001'; end if;
  else
    if p_plan_path is null or split_part(p_plan_path, '/', 1) <> me::text or split_part(coalesce(p_background_path, me::text), '/', 1) <> me::text then
      raise exception 'not_your_file' using errcode = 'P0001';
    end if;
    insert into public.projects (id, owner, name, plan_name, plan_path, background_path, detection)
      values (p_id, me, p_name, p_plan_name, p_plan_path, p_background_path, p_detection);
    insert into public.versions (project_id, name, recipe, recipe_format) values (p_id, 'Option 1', p_recipe, p_format) returning * into v;
  end if;
  return jsonb_build_object('id', v.id, 'updated_at', v.updated_at);
end $$;

-- The same plan read again. Refuses another drawing from the same AutoCAD file, or a picture of another size.
create function public.redetect(p_project uuid, p_version uuid, p_seen timestamptz, p_detection jsonb, p_background_path text, p_recipe jsonb)
returns timestamptz language plpgsql security definer set search_path = '' as $$
declare p public.projects; v public.versions; at timestamptz;
begin
  select * into p from public.projects where id = p_project and owner = auth.uid() and deleted_at is null for update;
  if p.id is null then raise exception 'not_found' using errcode = 'P0001'; end if;
  select * into v from public.versions where id = p_version and project_id = p.id for update;
  if v.id is null then raise exception 'not_found' using errcode = 'P0001'; end if;
  if v.updated_at <> p_seen then raise exception 'overtaken' using errcode = 'P0001'; end if;
  if p.detection #>> '{stats,cluster_id}' is distinct from p_detection #>> '{stats,cluster_id}'
     or (p.detection #>> '{stats,cluster_id}' is null and p.detection -> 'image_size' is distinct from p_detection -> 'image_size') then
    raise exception 'plan_locked' using errcode = 'P0001';
  end if;
  if split_part(coalesce(p_background_path, p.owner::text), '/', 1) <> p.owner::text then raise exception 'not_your_file' using errcode = 'P0001'; end if;
  update public.projects set detection = p_detection, background_path = coalesce(p_background_path, p.background_path),
    previous = jsonb_build_object('at', now(), 'detection', p.detection, 'background_path', p.background_path, 'version', v.id, 'recipe', v.recipe)
    where id = p.id;
  update public.versions set recipe = p_recipe where id = v.id returning updated_at into at;
  return at;
end $$;

create function public.undo_redetect(p_project uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare p public.projects;
begin
  select * into p from public.projects where id = p_project and owner = auth.uid() and deleted_at is null for update;
  if p.previous is null then raise exception 'nothing_to_undo' using errcode = 'P0001'; end if;
  update public.versions set recipe = p.previous -> 'recipe' where id = (p.previous ->> 'version')::uuid and project_id = p.id;
  update public.projects set detection = p.previous -> 'detection', background_path = p.previous ->> 'background_path', previous = null where id = p.id;
end $$;

-- ── plan files: added once, never overwritten, never removed while a project uses them ──
create function public.file_in_use(file text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.projects p where p.owner = auth.uid()
    and (file in (p.plan_path, p.background_path, p.previous ->> 'background_path') or file = p.owner || '/' || p.id || '/background.png'))
$$;
alter policy "own files: change" on storage.objects
  using (bucket_id in ('thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id in ('thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text);
alter policy "own files: delete" on storage.objects
  using (bucket_id in ('plans', 'thumbnails', 'textures') and (storage.foldername(name))[1] = (select auth.uid())::text
         and (bucket_id <> 'plans' or not public.file_in_use(name)));

revoke all on function public.project_rules(), public.my_places(), public.create_project(uuid, text, text, text, text, jsonb, jsonb, integer),
  public.redetect(uuid, uuid, timestamptz, jsonb, text, jsonb), public.undo_redetect(uuid), public.file_in_use(text) from public, anon, authenticated;
grant execute on function public.my_places(), public.create_project(uuid, text, text, text, text, jsonb, jsonb, integer),
  public.redetect(uuid, uuid, timestamptz, jsonb, text, jsonb), public.undo_redetect(uuid), public.file_in_use(text) to authenticated;

commit;
