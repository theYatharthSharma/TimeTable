import asyncio
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from ortools.sat.python import cp_model
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic import Section
from app.models.availability import TeacherAvailability
from app.models.subject import Subject, SubjectStandard
from app.models.teacher import (
    Teacher,
    TeacherSection,
    TeacherStandard,
    TeacherSubject,
)
from app.models.swap import SwapRequest, TimetableOverride
from app.models.timetable import DayOfWeek, TimetableEntry
from app.schemas.timetable import GenerationConfig


class TimetableGenerationError(Exception):
    """Raised when a valid timetable cannot be generated."""


@dataclass(frozen=True)
class LessonTask:
    section_id: uuid.UUID
    standard_id: uuid.UUID
    subject_id: uuid.UUID


@dataclass(frozen=True)
class Slot:
    day: DayOfWeek
    period: int


def _working_days_from_school(school) -> list[DayOfWeek]:
    """
    Convert school working days into DayOfWeek values.

    Example:
        ["Monday", "Tuesday", "Wednesday"]
    """

    result: list[DayOfWeek] = []

    for value in school.working_days or []:
        try:
            result.append(DayOfWeek(value))
        except ValueError:
            continue

    return result


async def generate_timetable(
    db: AsyncSession,
    school,
    config: GenerationConfig,
) -> list[TimetableEntry]:
    """
    Generate a valid timetable using hard constraints.

    Hard constraints:

    1. One subject per section/day/period.
    2. A teacher cannot teach two sections at the same time.
    3. Teacher must be assigned to the subject.
    4. Teacher must be assigned to the section.
    5. Teacher must be assigned to the section's standard.
    6. Teacher must be available during the slot.
    7. Teacher daily maximum cannot be exceeded.
    8. Subject weekly_periods must be respected.
    9. Locked timetable entries are preserved.
    10. Sections outside the requested generation scope are preserved.

    Supported scopes:

    - entire_school
    - standard
    - section
    """

    # ========================================================
    # 1. LOAD SECTIONS
    # ========================================================

    sections_result = await db.execute(
        select(Section).where(
            Section.school_id == school.id
        )
    )

    all_sections = list(
        sections_result.scalars().all()
    )

    if not all_sections:
        raise TimetableGenerationError(
            "No sections exist for this school."
        )

    section_map = {
        section.id: section
        for section in all_sections
    }

    # ========================================================
    # 2. DETERMINE TARGET SECTIONS
    # ========================================================

    if config.scope == "entire_school":

        target_sections = all_sections

    elif config.scope == "standard":

        if config.target_standard_id is None:
            raise TimetableGenerationError(
                "target_standard_id is required "
                "when scope is 'standard'."
            )

        target_sections = [
            section
            for section in all_sections
            if section.standard_id
            == config.target_standard_id
        ]

    elif config.scope == "section":

        if config.target_section_id is None:
            raise TimetableGenerationError(
                "target_section_id is required "
                "when scope is 'section'."
            )

        target_section = section_map.get(
            config.target_section_id
        )

        if target_section is None:
            raise TimetableGenerationError(
                "Target section was not found in this school."
            )

        target_sections = [target_section]

    else:

        raise TimetableGenerationError(
            f"Unsupported generation scope: {config.scope}"
        )

    if not target_sections:
        raise TimetableGenerationError(
            "No sections matched the requested generation scope."
        )

    target_section_ids = {
        section.id
        for section in target_sections
    }

    # ========================================================
    # 3. LOAD TEACHERS
    # ========================================================

    teachers_result = await db.execute(
        select(Teacher).where(
            Teacher.school_id == school.id
        )
    )

    teachers = list(
        teachers_result.scalars().all()
    )

    if not teachers:
        raise TimetableGenerationError(
            "No teachers exist for this school."
        )

    # ========================================================
    # 4. TEACHER -> SUBJECT MAPPINGS
    # ========================================================

    teacher_subject_result = await db.execute(
        select(TeacherSubject).where(
            TeacherSubject.teacher_id.in_(
                [teacher.id for teacher in teachers]
            )
        )
    )

    teacher_subjects = list(
        teacher_subject_result.scalars().all()
    )

    subjects_by_teacher: dict[
        uuid.UUID,
        set[uuid.UUID],
    ] = defaultdict(set)

    for mapping in teacher_subjects:
        subjects_by_teacher[
            mapping.teacher_id
        ].add(mapping.subject_id)

    # ========================================================
    # 5. TEACHER -> SECTION MAPPINGS
    # ========================================================

    teacher_section_result = await db.execute(
        select(TeacherSection).where(
            TeacherSection.teacher_id.in_(
                [teacher.id for teacher in teachers]
            )
        )
    )

    teacher_sections = list(
        teacher_section_result.scalars().all()
    )

    sections_by_teacher: dict[
        uuid.UUID,
        set[uuid.UUID],
    ] = defaultdict(set)

    for mapping in teacher_sections:
        sections_by_teacher[
            mapping.teacher_id
        ].add(mapping.section_id)

    # ========================================================
    # 6. TEACHER -> STANDARD MAPPINGS
    # ========================================================

    teacher_standard_result = await db.execute(
        select(TeacherStandard).where(
            TeacherStandard.teacher_id.in_(
                [teacher.id for teacher in teachers]
            )
        )
    )

    teacher_standards = list(
        teacher_standard_result.scalars().all()
    )

    standards_by_teacher: dict[
        uuid.UUID,
        set[uuid.UUID],
    ] = defaultdict(set)

    for mapping in teacher_standards:
        standards_by_teacher[
            mapping.teacher_id
        ].add(mapping.standard_id)

    # ========================================================
    # 7. LOAD SUBJECTS
    # ========================================================

    subjects_result = await db.execute(
        select(Subject).where(
            Subject.school_id == school.id
        )
    )

    subjects = list(
        subjects_result.scalars().all()
    )

    if not subjects:
        raise TimetableGenerationError(
            "No subjects exist for this school."
        )

    subject_map = {
        subject.id: subject
        for subject in subjects
    }

    # ========================================================
    # 8. SUBJECT -> STANDARD MAPPINGS
    # ========================================================

    subject_standard_result = await db.execute(
        select(SubjectStandard).where(
            SubjectStandard.subject_id.in_(
                [subject.id for subject in subjects]
            )
        )
    )

    subject_standard_mappings = list(
        subject_standard_result.scalars().all()
    )

    subjects_by_standard: dict[
        uuid.UUID,
        list[Subject],
    ] = defaultdict(list)

    for mapping in subject_standard_mappings:

        subject = subject_map.get(
            mapping.subject_id
        )

        if subject is not None:
            subjects_by_standard[
                mapping.standard_id
            ].append(subject)

    # ========================================================
    # 9. LOAD TEACHER AVAILABILITY
    # ========================================================

    availability_result = await db.execute(
        select(TeacherAvailability).where(
            TeacherAvailability.teacher_id.in_(
                [teacher.id for teacher in teachers]
            )
        )
    )

    availability_records = list(
        availability_result.scalars().all()
    )

    availability_by_teacher = {
        record.teacher_id: record
        for record in availability_records
    }

    # ========================================================
    # 10. LOAD EXISTING TIMETABLE
    # ========================================================

    existing_result = await db.execute(
        select(TimetableEntry).where(
            TimetableEntry.school_id == school.id
        )
    )

    existing_entries = list(
        existing_result.scalars().all()
    )

    # Entries belonging to sections outside the generation
    # scope must remain untouched.
    outside_scope_entries = [
        entry
        for entry in existing_entries
        if entry.section_id not in target_section_ids
    ]

    # Locked entries inside the generation scope must also
    # remain untouched.
    locked_entries = [
        entry
        for entry in existing_entries
        if (
            entry.section_id in target_section_ids
            and entry.is_locked
        )
    ]

    # ========================================================
    # 11. OCCUPANCY TRACKING
    # ========================================================

    occupied_section_slots: set[
        tuple[uuid.UUID, DayOfWeek, int]
    ] = set()

    teacher_busy_slots: set[
        tuple[uuid.UUID, DayOfWeek, int]
    ] = set()

    teacher_daily_load: dict[
        tuple[uuid.UUID, DayOfWeek],
        int,
    ] = defaultdict(int)

    locked_subject_counts: dict[
        tuple[uuid.UUID, uuid.UUID],
        int,
    ] = defaultdict(int)

    # Only outside-scope entries + locked target entries
    # participate in the existing occupancy calculation.
    fixed_entries = [
        *outside_scope_entries,
        *locked_entries,
    ]

    for entry in fixed_entries:

        occupied_section_slots.add(
            (
                entry.section_id,
                entry.day,
                entry.period,
            )
        )

        teacher_busy_slots.add(
            (
                entry.teacher_id,
                entry.day,
                entry.period,
            )
        )

        teacher_daily_load[
            (
                entry.teacher_id,
                entry.day,
            )
        ] += 1

        if entry.section_id in target_section_ids:

            locked_subject_counts[
                (
                    entry.section_id,
                    entry.subject_id,
                )
            ] += 1

    # ========================================================
    # 12. SCHOOL SCHEDULE
    # ========================================================

    working_days = _working_days_from_school(
        school
    )

    if not working_days:
        raise TimetableGenerationError(
            "The school has no valid working days configured."
        )

    periods_per_day = school.periods_per_day

    if (
        periods_per_day is None
        or periods_per_day <= 0
    ):
        raise TimetableGenerationError(
            "The school has an invalid periods_per_day setting."
        )

    # ========================================================
    # 13. BUILD LESSON TASKS
    # ========================================================

    tasks: list[LessonTask] = []

    for section in target_sections:

        section_subjects = subjects_by_standard.get(
            section.standard_id,
            [],
        )

        if not section_subjects:
            raise TimetableGenerationError(
                f"No subjects are assigned to "
                f"standard {section.standard_id}."
            )

        for subject in section_subjects:

            weekly_periods = (
                subject.weekly_periods or 0
            )

            if weekly_periods <= 0:
                continue

            already_locked = locked_subject_counts[
                (
                    section.id,
                    subject.id,
                )
            ]

            remaining_periods = max(
                weekly_periods - already_locked,
                0,
            )

            for _ in range(
                remaining_periods
            ):

                tasks.append(
                    LessonTask(
                        section_id=section.id,
                        standard_id=section.standard_id,
                        subject_id=subject.id,
                    )
                )

    # Nothing needs to be generated.
    if not tasks:

        final_result = await db.execute(
            select(TimetableEntry)
            .where(
                TimetableEntry.school_id
                == school.id
            )
            .order_by(
                TimetableEntry.section_id,
                TimetableEntry.day,
                TimetableEntry.period,
            )
        )

        return list(
            final_result.scalars().all()
        )

    # ========================================================
    # 14. BUILD ALL POSSIBLE SLOTS
    # ========================================================

    all_slots = [
        Slot(
            day=day,
            period=period,
        )
        for day in working_days
        for period in range(
            1,
            periods_per_day + 1,
        )
    ]

    # ========================================================
    # 15. GENERATED ENTRIES
    # ========================================================

    generated_entries: list[
        TimetableEntry
    ] = []

    # ========================================================
    # 16. TEACHER CONSTRAINT CHECK
    # ========================================================

    def teacher_can_teach(
        teacher: Teacher,
        task: LessonTask,
        slot: Slot,
    ) -> bool:

        # ----------------------------------------------------
        # Teacher must teach the subject
        # ----------------------------------------------------

        if task.subject_id not in (
            subjects_by_teacher.get(
                teacher.id,
                set(),
            )
        ):
            return False

        # ----------------------------------------------------
        # Teacher must teach the section
        # ----------------------------------------------------

        if task.section_id not in (
            sections_by_teacher.get(
                teacher.id,
                set(),
            )
        ):
            return False

        # ----------------------------------------------------
        # Teacher must belong to the standard
        # ----------------------------------------------------

        if task.standard_id not in (
            standards_by_teacher.get(
                teacher.id,
                set(),
            )
        ):
            return False

        # ----------------------------------------------------
        # Teacher working days
        # ----------------------------------------------------

        teacher_working_days = (
            teacher.working_days or []
        )

        if teacher_working_days:

            if slot.day.value not in (
                teacher_working_days
            ):
                return False

        # ----------------------------------------------------
        # Teacher availability
        # ----------------------------------------------------

        availability = availability_by_teacher.get(
            teacher.id
        )

        if availability:

            schedule = (
                availability.schedule or {}
            )

            day_schedule = schedule.get(
                slot.day.value,
                {},
            )

            # JSONB keys are normally strings.
            if (
                day_schedule.get(
                    str(slot.period)
                )
                is False
            ):
                return False

            # Also support integer keys.
            if (
                day_schedule.get(
                    slot.period
                )
                is False
            ):
                return False

        # ----------------------------------------------------
        # Teacher double-booking
        # ----------------------------------------------------

        if (
            teacher.id,
            slot.day,
            slot.period,
        ) in teacher_busy_slots:
            return False

        # ----------------------------------------------------
        # Teacher daily maximum
        # ----------------------------------------------------

        teacher_limit = (
            teacher.max_periods_per_day
        )

        if (
            availability
            and availability.max_periods_per_day
        ):

            if teacher_limit:
                teacher_limit = min(
                    teacher_limit,
                    availability.max_periods_per_day,
                )
            else:
                teacher_limit = (
                    availability.max_periods_per_day
                )

        if teacher_limit:

            current_load = teacher_daily_load[
                (
                    teacher.id,
                    slot.day,
                )
            ]

            if current_load >= teacher_limit:
                return False

        return True

    # ========================================================
    # 17. CANDIDATE GENERATION
    # ========================================================

    # Static teacher eligibility (subject + section + standard), cached.
    _eligible_cache: dict = {}

    def eligible_teachers(task: LessonTask):
        key = (task.section_id, task.subject_id, task.standard_id)
        if key not in _eligible_cache:
            _eligible_cache[key] = [
                t for t in teachers
                if task.subject_id in subjects_by_teacher.get(t.id, set())
                and task.section_id in sections_by_teacher.get(t.id, set())
                and task.standard_id in standards_by_teacher.get(t.id, set())
            ]
        return _eligible_cache[key]

    # 19a. PRE-CHECKS (clear errors instead of a generic failure)
    section_name = {sec.id: sec.name for sec in all_sections}
    for t in tasks:
        if not eligible_teachers(t):
            raise TimetableGenerationError(
                f"No teacher is assigned to teach "
                f"{subject_map[t.subject_id].name} in section "
                f"{section_name.get(t.section_id, '?')}. Assign a teacher to "
                f"this subject, standard and section on the Teachers page."
            )
    need: dict = defaultdict(int)
    for t in tasks:
        need[t.section_id] += 1
    for sec_id, count in need.items():
        free = sum(
            1 for sl in all_slots
            if (sec_id, sl.day, sl.period) not in occupied_section_slots
        )
        if count > free:
            raise TimetableGenerationError(
                f"Section {section_name.get(sec_id, '?')} needs {count} "
                f"periods per week but only {free} slots are free. Lower "
                f"subject weekly periods or raise periods per day."
            )

    # Necessary condition: enough teacher capacity per subject.
    demand: dict = defaultdict(int)
    pool: dict = defaultdict(set)
    for t in tasks:
        demand[t.subject_id] += 1
        pool[t.subject_id].update(x.id for x in eligible_teachers(t))
    teacher_by_id = {x.id: x for x in teachers}
    for subj_id, count in demand.items():
        capacity = 0
        for tid in pool[subj_id]:
            tr = teacher_by_id[tid]
            days = [
                d for d in working_days
                if not tr.working_days or d.value in tr.working_days
            ]
            capacity += len(days) * min(
                tr.max_periods_per_day or periods_per_day, periods_per_day
            )
        if count > capacity:
            raise TimetableGenerationError(
                f"Not enough teachers for {subject_map[subj_id].name}: "
                f"{count} periods are needed per week but the assigned "
                f"teachers can cover at most {capacity}. Assign more "
                f"teachers or raise their daily limits."
            )

    # ========================================================
    # 19. SOLVE (OR-Tools CP-SAT)
    # ========================================================

    def daily_limit(teacher: Teacher) -> int:
        limit = teacher.max_periods_per_day or 0
        avail = availability_by_teacher.get(teacher.id)
        if avail and avail.max_periods_per_day:
            limit = min(limit, avail.max_periods_per_day) if limit else avail.max_periods_per_day
        return limit

    lessons: dict = defaultdict(int)  # (section, standard, subject) -> periods
    for t in tasks:
        lessons[(t.section_id, t.standard_id, t.subject_id)] += 1

    model = cp_model.CpModel()
    placed = []  # (section, standard, subject, teacher, slot, var)
    by_section_slot: dict = defaultdict(list)
    by_teacher_slot: dict = defaultdict(list)
    by_teacher_day: dict = defaultdict(list)
    by_subject_day: dict = defaultdict(list)

    for (sec_id, std_id, subj_id), count in lessons.items():
        task = LessonTask(section_id=sec_id, standard_id=std_id, subject_id=subj_id)
        lesson_vars = []
        for teacher in eligible_teachers(task):
            for slot in all_slots:
                if (sec_id, slot.day, slot.period) in occupied_section_slots:
                    continue
                if not teacher_can_teach(teacher, task, slot):
                    continue
                var = model.NewBoolVar("")
                placed.append((sec_id, std_id, subj_id, teacher, slot, var))
                lesson_vars.append(var)
                by_section_slot[(sec_id, slot.day, slot.period)].append(var)
                by_teacher_slot[(teacher.id, slot.day, slot.period)].append(var)
                by_teacher_day[(teacher.id, slot.day)].append(var)
                by_subject_day[(sec_id, subj_id, slot.day)].append(var)
        if len(lesson_vars) < count:
            raise TimetableGenerationError(
                f"Not enough free slots/teacher availability to place "
                f"{subject_map[subj_id].name} in section "
                f"{section_name.get(sec_id, '?')} ({count} periods needed). "
                f"Check teacher availability, working days and locked entries."
            )
        model.Add(sum(lesson_vars) == count)

    for group in (*by_section_slot.values(), *by_teacher_slot.values()):
        if len(group) > 1:
            model.AddAtMostOne(group)

    for (teacher_id, day), group in by_teacher_day.items():
        limit = daily_limit(teacher_by_id[teacher_id])
        if limit:
            room = max(limit - teacher_daily_load[(teacher_id, day)], 0)
            if len(group) > room:
                model.Add(sum(group) <= room)

    # Soft preference: spread a subject across the week.
    spread = []
    for group in by_subject_day.values():
        if len(group) > 1:
            extra = model.NewIntVar(0, periods_per_day, "")
            model.Add(extra >= sum(group) - 1)
            spread.append(extra)
    if spread:
        model.Minimize(sum(spread))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 20
    solver.parameters.num_workers = 4
    status = await asyncio.to_thread(solver.Solve, model)

    if status == cp_model.INFEASIBLE:
        raise TimetableGenerationError(
            "No valid timetable exists with the current assignments and "
            "limits. Common causes: too few teachers for a subject, teachers "
            "not assigned to a section, daily limits or availability too "
            "tight, or locked entries blocking slots."
        )
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise TimetableGenerationError(
            "Timed out while searching for a timetable. Add teachers or "
            "relax limits, then try again (or generate one standard at a time)."
        )

    for sec_id, std_id, subj_id, teacher, slot, var in placed:
        if solver.Value(var):
            generated_entries.append(
                TimetableEntry(
                    school_id=school.id,
                    standard_id=std_id,
                    section_id=sec_id,
                    day=slot.day,
                    period=slot.period,
                    subject_id=subj_id,
                    teacher_id=teacher.id,
                    is_locked=False,
                )
            )

    # ========================================================
    # 20. REMOVE OLD UNLOCKED TARGET ENTRIES
    # ========================================================

    await db.execute(
        delete(TimetableEntry).where(
            TimetableEntry.school_id == school.id,
            TimetableEntry.section_id.in_(
                target_section_ids
            ),
            TimetableEntry.is_locked.is_(False),
        )
    )

    # Temporary swaps point at the old lessons: drop upcoming ones, and expire
    # pending swap requests whose lessons were just deleted (FK set them NULL).
    await db.execute(
        delete(TimetableOverride).where(
            TimetableOverride.school_id == school.id,
            TimetableOverride.section_id.in_(target_section_ids),
            TimetableOverride.date >= date.today(),
        )
    )
    await db.execute(
        update(SwapRequest)
        .where(
            SwapRequest.school_id == school.id,
            SwapRequest.status == "pending",
            or_(SwapRequest.requester_entry_id.is_(None), SwapRequest.target_entry_id.is_(None)),
        )
        .values(status="expired")
    )

    # ========================================================
    # 21. INSERT NEW GENERATED ENTRIES
    # ========================================================

    db.add_all(
        generated_entries
    )

    await db.commit()

    # ========================================================
    # 22. RETURN COMPLETE CURRENT TIMETABLE
    # ========================================================

    final_result = await db.execute(
        select(TimetableEntry)
        .where(
            TimetableEntry.school_id
            == school.id
        )
        .order_by(
            TimetableEntry.section_id,
            TimetableEntry.day,
            TimetableEntry.period,
        )
    )

    return list(
        final_result.scalars().all()
    )