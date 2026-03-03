import { Navbar } from "@/components/Navbar";
import { VetCard } from "@/components/VetCard";
import { vets } from "@/lib/mock-data";

export default function VetsPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-6xl px-4 py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900 md:text-3xl">Veteriner Listesi</h1>
        <p className="mt-2 text-sm text-slate-600">Konum, uzmanlik ve musaitlik bilgilerine gore secim yapin.</p>

        <section className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {vets.map((vet) => (
            <VetCard key={vet.id} vet={vet} />
          ))}
        </section>
      </main>
    </>
  );
}
