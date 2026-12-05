import React, { useEffect, useState } from 'react';
import { BookOpen, GraduationCap, Layers3 } from 'lucide-react';
import { teacherService, type MyTeacherProfile } from '../services/teacherService';

/** Teacher's own assigned classes and subjects, loaded from GET /teachers/me. */
export const TeacherClassesPage: React.FC = () => {
  const [profile, setProfile] = useState<MyTeacherProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    teacherService.getMyProfile()
      .then(p => { if (!cancelled) setProfile(p); })
      .catch(e => { if (!cancelled) setError(e instanceof Error ? e.message : 'Unable to load your assignments.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  const byStandard = (profile?.sections ?? []).reduce<Record<string, string[]>>((acc, s) => {
    (acc[s.standardName] ||= []).push(s.name);
    return acc;
  }, {});

  const empty = (title: string, hint: string) => (
    <div className="mt-5 rounded-xl border border-dashed border-slate-200 px-4 py-8 text-center">
      <p className="text-sm font-medium text-slate-700">{title}</p>
      <p className="mt-1 text-xs leading-5 text-slate-500">{hint}</p>
    </div>
  );

  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><GraduationCap className="h-4 w-4" /> Teaching workspace</div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">My Classes & Subjects</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">Review the classes, sections and subjects assigned to your teacher account.</p>
      </div>

      {loading && <p className="text-sm text-slate-500">Loading your assignments…</p>}
      {error && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}

      {profile && (
        <div className="grid gap-4 sm:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-3">
              <span className="rounded-xl bg-blue-50 p-3 text-blue-600"><Layers3 className="h-5 w-5" /></span>
              <div><h2 className="font-semibold text-slate-900">Assigned classes & sections</h2><p className="text-sm text-slate-500">Your teaching assignments</p></div>
            </div>
            {profile.sections.length === 0
              ? empty('No sections assigned', 'Ask your principal or admin to assign you to a section.')
              : (
                <ul className="mt-5 space-y-3">
                  {Object.entries(byStandard).map(([standard, names]) => (
                    <li key={standard} className="flex items-center justify-between rounded-xl border border-slate-200 px-4 py-3">
                      <span className="text-sm font-medium text-slate-800">{standard}</span>
                      <span className="text-sm text-slate-600">{names.map(n => `Section ${n}`).join(', ')}</span>
                    </li>
                  ))}
                </ul>
              )}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-3">
              <span className="rounded-xl bg-violet-50 p-3 text-violet-600"><BookOpen className="h-5 w-5" /></span>
              <div><h2 className="font-semibold text-slate-900">Assigned subjects</h2><p className="text-sm text-slate-500">Subjects you teach</p></div>
            </div>
            {profile.subjects.length === 0
              ? empty('No subjects assigned', 'Ask your principal or admin to assign you a subject.')
              : (
                <ul className="mt-5 space-y-3">
                  {profile.subjects.map(s => (
                    <li key={s.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-4 py-3">
                      <span className="text-sm font-medium text-slate-800">{s.name} <span className="ml-1 text-xs text-slate-400">{s.code}</span></span>
                      <span className="text-sm text-slate-600">{s.weeklyPeriods} periods / week</span>
                    </li>
                  ))}
                </ul>
              )}
          </section>
        </div>
      )}

      {profile && (
        <p className="text-xs text-slate-500">
          Max {profile.maxPeriodsPerDay} periods per day · Working days: {profile.workingDays.length ? profile.workingDays.join(', ') : 'all school days'}
        </p>
      )}
    </div>
  );
};