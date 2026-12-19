-- lockedin application data in Supabase Postgres.
-- The backend accesses this table only with the service-role/secret key.
-- RLS is enabled and no anon/authenticated policies are created.

create table if not exists public.lockedin_documents (
  path text primary key,
  collection_path text not null,
  doc_id text not null,
  data jsonb not null default '{}'::jsonb,
  version bigint not null default 1,
  updated_at timestamptz not null default now()
);

create index if not exists lockedin_documents_collection_idx
  on public.lockedin_documents (collection_path, doc_id);
create index if not exists lockedin_documents_data_gin_idx
  on public.lockedin_documents using gin (data);

alter table public.lockedin_documents enable row level security;
revoke all on table public.lockedin_documents from public, anon, authenticated;

create or replace function public.lockedin_apply_transform(current_data jsonb, patch jsonb)
returns jsonb
language plpgsql
as $$
declare
  result jsonb := coalesce(current_data, '{}'::jsonb);
  item record;
  transform_name text;
  existing jsonb;
  merged jsonb;
  value_item jsonb;
begin
  for item in select * from jsonb_each(coalesce(patch, '{}'::jsonb)) loop
    if jsonb_typeof(item.value) = 'object' and item.value ? '__lockedin_transform__' then
      transform_name := item.value ->> '__lockedin_transform__';
      if transform_name = 'delete_field' then
        result := result - item.key;
      elsif transform_name = 'array_union' then
        existing := coalesce(result -> item.key, '[]'::jsonb);
        if jsonb_typeof(existing) <> 'array' then existing := '[]'::jsonb; end if;
        merged := existing;
        for value_item in select value from jsonb_array_elements(coalesce(item.value -> 'values', '[]'::jsonb)) loop
          if not (merged @> jsonb_build_array(value_item)) then
            merged := merged || jsonb_build_array(value_item);
          end if;
        end loop;
        result := jsonb_set(result, array[item.key], merged, true);
      elsif transform_name = 'array_remove' then
        existing := coalesce(result -> item.key, '[]'::jsonb);
        if jsonb_typeof(existing) <> 'array' then existing := '[]'::jsonb; end if;
        select coalesce(jsonb_agg(elem), '[]'::jsonb) into merged
        from jsonb_array_elements(existing) elem
        where not ((item.value -> 'values') @> jsonb_build_array(elem));
        result := jsonb_set(result, array[item.key], merged, true);
      elsif transform_name = 'increment' then
        result := jsonb_set(
          result,
          array[item.key],
          to_jsonb(coalesce((result ->> item.key)::numeric, 0) + coalesce((item.value ->> 'value')::numeric, 0)),
          true
        );
      elsif transform_name = 'server_timestamp' then
        result := jsonb_set(result, array[item.key], to_jsonb(now() at time zone 'utc'), true);
      else
        result := jsonb_set(result, array[item.key], item.value, true);
      end if;
    else
      result := jsonb_set(result, array[item.key], item.value, true);
    end if;
  end loop;
  return result;
end;
$$;

create or replace function public.lockedin_apply_ops(ops jsonb, expected jsonb default '{}'::jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  op jsonb;
  existing public.lockedin_documents%rowtype;
  expected_version bigint;
  new_data jsonb;
begin
  -- Lock expected rows first in deterministic order.
  perform 1
  from public.lockedin_documents
  where path in (select key from jsonb_each(coalesce(expected, '{}'::jsonb)))
  order by path
  for update;

  perform 1
  from public.lockedin_documents
  where path in (
    select value ->> 'path' from jsonb_array_elements(coalesce(ops, '[]'::jsonb))
  )
  order by path
  for update;

  if expected is not null then
    for op in select jsonb_build_object('path', key, 'version', value)
              from jsonb_each(expected) loop
      select * into existing from public.lockedin_documents where path = op ->> 'path';
      if (op -> 'version') = 'null'::jsonb then
        if found then
          return jsonb_build_object('ok', false, 'error', 'conflict', 'path', op ->> 'path');
        end if;
      else
        expected_version := (op ->> 'version')::bigint;
        if not found or existing.version <> expected_version then
          return jsonb_build_object('ok', false, 'error', 'conflict', 'path', op ->> 'path');
        end if;
      end if;
    end loop;
  end if;

  for op in select value from jsonb_array_elements(coalesce(ops, '[]'::jsonb)) loop
    select * into existing from public.lockedin_documents where path = op ->> 'path';
    if op ->> 'kind' = 'delete' then
      delete from public.lockedin_documents where path = op ->> 'path';
    elsif op ->> 'kind' = 'set' then
      if coalesce((op ->> 'merge')::boolean, false) and found then
        new_data := public.lockedin_apply_transform(existing.data, op -> 'data');
      else
        new_data := public.lockedin_apply_transform('{}'::jsonb, op -> 'data');
      end if;
      insert into public.lockedin_documents(path, collection_path, doc_id, data, version, updated_at)
      values (op ->> 'path', op ->> 'collection_path', op ->> 'doc_id', new_data, 1, now())
      on conflict (path) do update set
        collection_path = excluded.collection_path,
        doc_id = excluded.doc_id,
        data = excluded.data,
        version = public.lockedin_documents.version + 1,
        updated_at = now();
    elsif op ->> 'kind' = 'update' then
      if not found then
        raise exception 'lockedin_not_found:%', op ->> 'path';
      end if;
      new_data := public.lockedin_apply_transform(existing.data, op -> 'data');
      update public.lockedin_documents
      set data = new_data, version = version + 1, updated_at = now()
      where path = op ->> 'path';
    else
      raise exception 'lockedin_bad_op:%', op ->> 'path';
    end if;
  end loop;

  return jsonb_build_object('ok', true);
end;
$$;

revoke all on function public.lockedin_apply_transform(jsonb, jsonb) from public, anon, authenticated;
revoke all on function public.lockedin_apply_ops(jsonb, jsonb) from public, anon, authenticated;
grant execute on function public.lockedin_apply_ops(jsonb, jsonb) to service_role;
