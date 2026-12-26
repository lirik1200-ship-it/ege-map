-- Один запрос на весь класс. Несовпадение с подтверждённым списком откатывает удаление.
create function public.remove_class_exam(p_class uuid, p_exam_type text, p_date date, p_ids uuid[])
returns integer language plpgsql security invoker set search_path = ''
as $$
declare
  removed integer;
begin
  if auth.uid() is null or coalesce(cardinality(p_ids),0)=0 then
    raise exception 'Missing teacher or exam selection';
  end if;
  delete from public.exams e using public.students s, public.classes c
    where c.id=p_class and c.teacher_id=auth.uid() and c.exam_type=p_exam_type
      and s.class_id=c.id and s.teacher_id=auth.uid() and s.exam_type=c.exam_type
      and e.student_id=s.id and e.exam_date=p_date and e.id=any(p_ids)
      and (e.results->>'_set') is null;
  get diagnostics removed = row_count;
  if removed<>cardinality(p_ids) then
    raise exception 'Exam list changed';
  end if;
  return removed;
end;
$$;
revoke all on function public.remove_class_exam(uuid,text,date,uuid[]) from public, anon;
grant execute on function public.remove_class_exam(uuid,text,date,uuid[]) to authenticated;
