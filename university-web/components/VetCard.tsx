import Image from "next/image";
import Link from "next/link";
import type { VetResponse } from "@/lib/types";

interface VetCardProps {
  vet: VetResponse;
}

function initials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export function VetCard({ vet }: VetCardProps) {
  return (
    <article className="rounded-2xl border border-emerald-100 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md md:p-5">
      <div className="flex items-start gap-3">
        {vet.photo_url ? (
          <Image src={vet.photo_url} alt={vet.full_name} width={48} height={48} className="h-12 w-12 rounded-full object-cover" />
        ) : (
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-sm font-bold text-emerald-700">
            {initials(vet.full_name)}
          </div>
        )}
        <div className="min-w-0 flex-1">
          <h3 className="text-base font-semibold text-slate-900 md:text-lg">{vet.full_name}</h3>
          <p className="text-sm text-slate-600">{vet.title || "Veteriner"}</p>
        </div>
      </div>

      <p className="mt-3 line-clamp-3 text-sm text-slate-700">{vet.bio || "Biyografi bilgisi yakinda eklenecek."}</p>

      {vet.specialty ? (
        <div className="mt-3">
          <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">{vet.specialty}</span>
        </div>
      ) : null}

      <div className="mt-4 flex items-center justify-end gap-2">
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
    </article>
  );
}
