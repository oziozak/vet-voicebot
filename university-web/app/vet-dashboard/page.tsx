"use client";

import Link from "next/link";
import { ChangeEvent, useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { VetDashboardTabs } from "@/components/VetDashboardTabs";
import { getClinicSlug, getMyVetAppointments, getMyVetProfile, getMyVetSlots, updateMyVetProfile } from "@/lib/api";
import { getSessionUser } from "@/lib/auth";
import { addDaysIsoDate, formatDateTime, getStatusLabel } from "@/lib/format";
import { uploadVetPhoto } from "@/lib/supabase";
import type { AppointmentMeItem, SlotResponse, UserRead, VetDetailResponse } from "@/lib/types";

function isVetRole(user: UserRead | null): boolean {
  return Boolean(user && ["vet", "personel", "admin", "superadmin"].includes(user.role));
}

export default function VetDashboardPage() {
  const [user, setUser] = useState<UserRead | null>(null);
  const [profile, setProfile] = useState<VetDetailResponse | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [appointments, setAppointments] = useState<AppointmentMeItem[]>([]);
  const [appointmentCount, setAppointmentCount] = useState(0);
  const [form, setForm] = useState({
    full_name: "",
    title: "",
    specialty: "",
    bio: "",
    phone: "",
    email: "",
  });
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const sessionUser = await getSessionUser();
        if (!active) {
          return;
        }
        setUser(sessionUser);

        if (!isVetRole(sessionUser)) {
          setIsLoading(false);
          return;
        }

        const clinicSlug = getClinicSlug();
        const [profileResponse, slotResponse, appointments] = await Promise.all([
          getMyVetProfile(clinicSlug),
          getMyVetSlots(clinicSlug, addDaysIsoDate(0), addDaysIsoDate(7)),
          getMyVetAppointments(clinicSlug),
        ]);

        if (!active) {
          return;
        }

        setProfile(profileResponse);
        setSlots(slotResponse.slots);
        setAppointments(appointments);
        setAppointmentCount(appointments.filter((item) => item.status === "scheduled").length);
        setForm({
          full_name: profileResponse.full_name ?? "",
          title: profileResponse.title ?? "",
          specialty: profileResponse.specialty ?? "",
          bio: profileResponse.bio ?? "",
          phone: profileResponse.phone ?? "",
          email: profileResponse.email ?? "",
        });
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Veteriner paneli yüklenemedi.");
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, []);

  async function handleSaveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSuccess("");
    setIsSaving(true);

    try {
      const updated = await updateMyVetProfile(getClinicSlug(), form);
      setProfile(updated);
      setSuccess("Profil güncellendi.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Profil kaydedilemedi.");
    } finally {
      setIsSaving(false);
    }
  }

  async function handlePhotoUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file || !profile) {
      return;
    }

    setError("");
    setSuccess("");
    setIsSaving(true);

    try {
      const photoPath = await uploadVetPhoto(file, profile.id);
      const updated = await updateMyVetProfile(getClinicSlug(), { photo_path: photoPath });
      setProfile(updated);
      setSuccess("Profil fotoğrafı güncellendi.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fotoğraf yüklenemedi.");
    } finally {
      setIsSaving(false);
    }
  }

  const upcomingScheduledAppointments = appointments
    .filter((item) => item.status === "scheduled")
    .sort((left, right) => new Date(left.start_time).getTime() - new Date(right.start_time).getTime())
    .slice(0, 5);

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-5xl px-4 py-6 sm:py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Veteriner Paneli</h1>
        <p className="mt-2 text-sm text-slate-600">Kendi profilinizi, takviminizi ve randevu yoğunluğunuzu buradan yönetin.</p>
        <VetDashboardTabs />

        {isLoading ? <p className="mt-5 text-sm text-slate-600">Panel yükleniyor...</p> : null}
        {!isLoading && !isVetRole(user) ? (
          <p className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-800">
            Bu sayfa sadece veteriner/personel rollerine açıktır.
          </p>
        ) : null}
        {error ? <p className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}
        {success ? <p className="mt-5 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-700">{success}</p> : null}

        {profile && isVetRole(user) ? (
          <>
            <section className="mt-6 grid gap-4 md:grid-cols-3">
              <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-sm text-slate-500">7 günlük slot</p>
                <p className="mt-2 text-3xl font-bold text-slate-900">{slots.length}</p>
              </article>
              <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-sm text-slate-500">Aktif randevu</p>
                <p className="mt-2 text-3xl font-bold text-slate-900">{appointmentCount}</p>
              </article>
              <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-sm text-slate-500">Klinik</p>
                <p className="mt-2 text-lg font-semibold text-slate-900">{getClinicSlug()}</p>
              </article>
            </section>

            <section className="mt-6 grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
              <form onSubmit={handleSaveProfile} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-lg font-semibold text-slate-900">Profil</h2>
                <div className="mt-4 grid gap-4 md:grid-cols-2">
                  <input
                    value={form.full_name}
                    onChange={(event) => setForm((current) => ({ ...current, full_name: event.target.value }))}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    placeholder="Ad Soyad"
                  />
                  <input
                    value={form.title}
                    onChange={(event) => setForm((current) => ({ ...current, title: event.target.value }))}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    placeholder="Unvan"
                  />
                  <input
                    value={form.specialty}
                    onChange={(event) => setForm((current) => ({ ...current, specialty: event.target.value }))}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    placeholder="Uzmanlık"
                  />
                  <input
                    value={form.phone}
                    onChange={(event) => setForm((current) => ({ ...current, phone: event.target.value }))}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    placeholder="Telefon"
                  />
                  <input
                    value={form.email}
                    onChange={(event) => setForm((current) => ({ ...current, email: event.target.value }))}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-sm md:col-span-2"
                    placeholder="E-posta"
                  />
                  <textarea
                    value={form.bio}
                    onChange={(event) => setForm((current) => ({ ...current, bio: event.target.value }))}
                    className="min-h-28 rounded-lg border border-slate-200 px-3 py-2 text-sm md:col-span-2"
                    placeholder="Kısa biyografi"
                  />
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:bg-slate-300"
                  >
                    {isSaving ? "Kaydediliyor..." : "Profili Kaydet"}
                  </button>
                  <label className="cursor-pointer rounded-xl border border-slate-200 px-4 py-3 text-sm font-semibold text-slate-700 transition hover:border-emerald-200 hover:text-emerald-700">
                    Fotoğraf Yükle
                    <input type="file" accept="image/*" onChange={handlePhotoUpload} className="hidden" />
                  </label>
                </div>
              </form>

              <aside className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-lg font-semibold text-slate-900">Yaklaşan Randevular</h2>
                <div className="mt-4 space-y-3">
                  {upcomingScheduledAppointments.map((appointment) => (
                    <article key={appointment.appointment_id} className="rounded-xl bg-slate-50 p-3">
                      <p className="text-sm font-medium text-slate-900">{formatDateTime(appointment.start_time)}</p>
                      <p className="mt-1 text-xs text-slate-500">{appointment.service_name || "Hizmet belirtilmedi"}</p>
                    </article>
                  ))}
                  {upcomingScheduledAppointments.length === 0 ? (
                    <p className="text-sm text-slate-600">Yaklaşan aktif randevu bulunmuyor.</p>
                  ) : null}
                </div>

                <h3 className="mt-5 text-sm font-semibold text-slate-900">Yaklaşan Müsaitlik</h3>
                <div className="mt-3 space-y-3">
                  {slots.slice(0, 3).map((slot) => (
                    <article key={slot.id} className="rounded-xl bg-slate-50 p-3">
                      <p className="text-sm font-medium text-slate-900">{formatDateTime(slot.start_at)}</p>
                      <p className="mt-1 text-xs text-slate-500">{getStatusLabel(slot.status)}</p>
                    </article>
                  ))}
                  {slots.length === 0 ? <p className="text-sm text-slate-600">Yaklaşan slot bulunmuyor.</p> : null}
                </div>

                <div className="mt-5 flex flex-wrap gap-2">
                  <Link href="/vet-dashboard/appointments" className="rounded-lg border border-emerald-200 px-3 py-2 text-sm font-semibold text-emerald-700">
                    Randevuları Aç
                  </Link>
                  <Link href="/vet-dashboard/slots" className="rounded-lg border border-emerald-200 px-3 py-2 text-sm font-semibold text-emerald-700">
                    Slotları Yönet
                  </Link>
                </div>
              </aside>
            </section>
          </>
        ) : null}
      </main>
    </>
  );
}
