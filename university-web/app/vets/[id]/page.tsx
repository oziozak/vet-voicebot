import Link from "next/link";
import { notFound } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { slotsByVetId, vets } from "@/lib/mock-data";

export default async function VetDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const vet = vets.find((item) => item.id === id);

  if (!vet) {
    notFound();
  }

  const slots = slotsByVetId[id] ?? [];
  const availableSlots = slots.filter((slot) => slot.isAvailable);

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-4xl px-4 py-8 md:px-6">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-slate-900">{vet.name}</h1>
              <p className="text-sm text-slate-600">{vet.title}</p>
              <p className="mt-1 text-sm text-slate-500">
                {vet.hospital} - {vet.city}/{vet.district}
              </p>
            </div>
            <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
              Sonraki musaitlik: {vet.nextAvailable}
            </span>
          </div>

          <p className="mt-4 text-sm text-slate-700">{vet.bio}</p>

          <div className="mt-4 flex flex-wrap gap-2">
            {vet.specialties.map((specialty) => (
              <span key={specialty} className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-700">
                {specialty}
              </span>
            ))}
          </div>

          <div className="mt-6 rounded-xl bg-slate-50 p-4">
            <h2 className="text-sm font-semibold text-slate-900">Musait Saat Ozeti</h2>
            <p className="mt-1 text-sm text-slate-600">Toplam {availableSlots.length} aktif saat secenegi bulundu.</p>
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              href={`/book/${vet.id}`}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700"
            >
              Randevu Akisina Git
            </Link>
            <Link
              href="/vets"
              className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-emerald-200 hover:text-emerald-700"
            >
              Listeye Don
            </Link>
          </div>
        </section>
      </main>
    </>
  );
}
