"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { cancelAppointment, getClinicSlug, getMyAppointments } from "@/lib/api";
import { getSessionUser } from "@/lib/auth";
import { formatDateTime, getStatusLabel } from "@/lib/format";
import type { AppointmentMeItem } from "@/lib/types";

const statusClass: Record<string, string> = {
  scheduled: "bg-emerald-100 text-emerald-700",
  cancelled_by_patient: "bg-rose-100 text-rose-700",
  cancelled_by_vet: "bg-amber-100 text-amber-700",
  completed: "bg-sky-100 text-sky-700",
};

export default function AppointmentsPage() {
  const [appointments, setAppointments] = useState<AppointmentMeItem[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isAuthed, setIsAuthed] = useState(false);

  async function loadAppointments() {
    setIsLoading(true);
    setError("");

    try {
      const user = await getSessionUser();
      if (!user) {
        setIsAuthed(false);
        setAppointments([]);
        return;
      }

      setIsAuthed(true);
      const items = await getMyAppointments(getClinicSlug());
      setAppointments(items);
    } catch (err) {
      setAppointments([]);
      setIsAuthed(false);
      setError(err instanceof Error ? err.message : "Randevular yuklenemedi.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    void loadAppointments();
  }, []);

  async function handleCancel(appointmentId: number) {
    if (!window.confirm("Bu randevuyu iptal etmek istediginize emin misiniz?")) return;

    try {
      await cancelAppointment(getClinicSlug(), appointmentId);
      await loadAppointments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Randevu iptal edilemedi.");
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-5xl px-4 py-6 sm:py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Randevularim</h1>
        <p className="mt-2 text-sm text-slate-600">JWT ile giris yapan kullanicinin university randevu kayitlari.</p>

        {!isAuthed && !isLoading ? (
          <p className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-800">
            Bu sayfa icin once <Link href="/login" className="font-semibold underline">giris</Link> yapin.
          </p>
        ) : null}

        {isLoading ? <p className="mt-5 text-sm text-slate-600">Randevular yukleniyor...</p> : null}
        {error ? <p className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {isAuthed ? (
          <section className="mt-5 space-y-3">
            {appointments.map((item) => (
              <article key={item.appointment_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900 md:text-base">{item.vet_name || "Veteriner"}</h2>
                  <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusClass[item.status || "scheduled"] || "bg-slate-100 text-slate-700"}`}>
                    {getStatusLabel(item.status)}
                  </span>
                </div>
                <p className="mt-2 text-sm text-slate-700">{formatDateTime(item.start_time)}</p>
                <p className="mt-1 text-sm text-slate-600">{item.service_name || "Hizmet belirtilmedi"}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {item.status === "scheduled" ? (
                    <button
                      type="button"
                      onClick={() => void handleCancel(item.appointment_id)}
                      className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:border-rose-200 hover:text-rose-700"
                    >
                      Iptal Et
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
            {!isLoading && appointments.length === 0 ? <p className="text-sm text-slate-600">Henuz randevu bulunmuyor.</p> : null}
          </section>
        ) : null}
      </main>
    </>
  );
}
