import Link from "next/link";
import type { VetProfile } from "@/lib/types";

interface VetCardProps {
  vet: VetProfile;
}

export function VetCard({ vet }: VetCardProps) {
  return (
    <article className="rounded-2xl border border-emerald-100 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md md:p-5">
      <div className="flex items-start gap-3">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-sm font-bold text-emerald-700">
          {vet.image}
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="text-base font-semibold text-slate-900 md:text-lg">{vet.name}</h3>
          <p className="text-sm text-slate-600">{vet.title}</p>
          <p className="mt-1 text-xs text-slate-500">
            {vet.city} / {vet.district}
          </p>
        </div>
      </div>

      <p className="mt-3 line-clamp-2 text-sm text-slate-700">{vet.bio}</p>

      <div className="mt-3 flex flex-wrap gap-2">
        {vet.specialties.map((item) => (
          <span key={item} className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
            {item}
          </span>
        ))}
      </div>

      <div className="mt-4 flex items-center justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-900">{vet.rating.toFixed(1)} / 5.0</p>
          <p className="text-xs text-slate-500">{vet.reviewCount} degerlendirme</p>
        </div>
        <div className="flex gap-2">
          <Link
            href={`/vets/${vet.id}`}
            className="rounded-lg border border-emerald-200 px-3 py-2 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-50"
          >
            Detay
          </Link>
          <Link
            href={`/book/${vet.id}`}
            className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700"
          >
            Randevu Al
          </Link>
        </div>
      </div>
    </article>
  );
}
